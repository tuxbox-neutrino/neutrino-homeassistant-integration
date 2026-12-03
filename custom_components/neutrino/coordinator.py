"""Keeps the state of one box up to date and sends it commands."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_MAC,
    CONF_MODEL,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    EVENT_HOMEASSISTANT_CLOSE,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.core import Event as HassEvent
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import (
    MODE_RADIO,
    MODE_TV,
    NO_SUCH_CHANNEL,
    Channel,
    DeviceInfo,
    Event,
    NeutrinoAuthError,
    NeutrinoClient,
    NeutrinoError,
    NeutrinoRefusedError,
    NeutrinoResponseError,
    State,
    announces_channel,
)
from .const import (
    CLOCK_TOLERANCE,
    CONF_ARCH,
    CONF_BOUQUETS,
    CONF_SOFTWARE,
    CONF_VENDOR,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EVENTS_RETRY_DELAY,
    REFRESH_DELAY,
    SLOW_REFRESH_INTERVAL,
    SLOW_RETRY_INTERVAL,
    STANDBY_POLL_ATTEMPTS,
    STANDBY_POLL_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type NeutrinoConfigEntry = ConfigEntry[NeutrinoCoordinator]


_SESSION: HassKey[aiohttp.ClientSession] = HassKey(f"{DOMAIN}_session")

# What a box announces on its event stream that changes what is shown of it.
_STATE_EVENTS = frozenset(
    {"zap", "mode", "standby", "record-start", "record-stop", "playback"}
)


@callback
def _async_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """Return the HTTP session all boxes are asked over.

    It keeps no cookies: the client of a box sends the cookie of its session
    with each request, so boxes at one address cannot get each other's.
    """
    if (session := hass.data.get(_SESSION)) is None:
        session = hass.data[_SESSION] = async_create_clientsession(
            hass, auto_cleanup=False, cookie_jar=aiohttp.DummyCookieJar()
        )

        @callback
        def detach(_event: HassEvent) -> None:
            hass.data.pop(_SESSION, None)
            session.detach()

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_CLOSE, detach)
    return session


def create_client(hass: HomeAssistant, data: Mapping[str, Any]) -> NeutrinoClient:
    """Create the client for a box from the data of its config entry."""
    return NeutrinoClient(
        _async_session(hass),
        data[CONF_HOST],
        data.get(CONF_PORT, DEFAULT_PORT),
        username=data.get(CONF_USERNAME),
        password=data.get(CONF_PASSWORD),
    )


def device_data(info: DeviceInfo) -> dict[str, str | None]:
    """Return what is kept about a box in its config entry."""
    return {
        CONF_MAC: dr.format_mac(info.mac) if info.mac else None,
        CONF_VENDOR: info.vendor,
        CONF_MODEL: info.model,
        CONF_ARCH: info.arch,
        CONF_SOFTWARE: info.software,
    }


@dataclass(frozen=True, slots=True)
class NeutrinoData:
    """The state of a box and the times derived from it."""

    state: State
    current_start: datetime | None = None
    current_end: datetime | None = None
    next_start: datetime | None = None
    next_end: datetime | None = None


def _clock_minutes(clock: str | None) -> int | None:
    """Return the minutes since midnight of a clock string such as "21:45"."""
    hours, separator, minutes = (clock or "").partition(":")
    if not separator or not (hours.isascii() and hours.isdigit()):
        return None
    if not (minutes.isascii() and minutes.isdigit()):
        return None
    if int(hours) > 23 or int(minutes) > 59:
        return None
    return int(hours) * 60 + int(minutes)


def _moments(day: date, clock: int) -> set[datetime]:
    """Return the moments at which the local clock shows a time on a day.

    That is one as a rule, and two in the hour that comes a second time
    when summer time ends.
    """
    zone = dt_util.get_default_time_zone()
    naive = datetime.combine(day, time(clock // 60, clock % 60))
    return {dt_util.as_utc(naive.replace(tzinfo=zone, fold=fold)) for fold in (0, 1)}


def _clock_distance(start: datetime, current_clock: int, next_clock: int) -> timedelta:
    """Return how long after `current_clock` the clock shows `next_clock`.

    Both are clock times without a date, as the box names them for the
    programme that started at `start` and for the one after it. They are
    read in the time zone of Home Assistant, which makes the hour that is
    skipped or repeated when summer time starts or ends come out right.
    Only their distance is used, so a box in another time zone is fine.
    """
    today = dt_util.as_local(start).date()
    days = [today + timedelta(days=offset) for offset in (-1, 0, 1, 2)]
    # The moment the clock showed the first time, as close to `start` as any.
    anchor = min(
        (moment for day in days[:3] for moment in _moments(day, current_clock)),
        key=lambda moment: abs(moment - start),
    )
    # The first moment from then on at which it shows the second time.
    following = min(
        moment
        for day in days
        for moment in _moments(day, next_clock)
        if moment >= anchor
    )
    return following - anchor


def _program_start(
    now: datetime, elapsed_min: int, start_clock: str | None
) -> datetime:
    """Return when the running programme started.

    The box reports "started at 21:45, 10 minutes passed": a clock time
    without date or time zone, and whole minutes. Counting back from now
    lands within a minute of the start. The minute of the hour the box
    names then settles which minute it was, so the result does not flip
    while the two clocks differ by some seconds. If the named minute does
    not fit at all, as for a box in a time zone half an hour off, the
    counted minute is used.
    """
    guess = now - timedelta(minutes=elapsed_min, seconds=30)
    counted = (guess + timedelta(seconds=30)).replace(second=0, microsecond=0)
    clock = _clock_minutes(start_clock)
    if clock is None:
        return counted
    whole = guess.replace(second=0, microsecond=0)
    shift = (clock - dt_util.as_local(whole).minute + 30) % 60 - 30
    named = whole + timedelta(minutes=shift)
    return named if abs(named - guess) <= CLOCK_TOLERANCE else counted


def _build_data(state: State) -> NeutrinoData:
    """Attach absolute times to a state."""
    current: Event | None = state.current
    upcoming: Event | None = state.next
    if current is not None and current.start is not None:
        # The box named the moments itself.
        return NeutrinoData(
            state=state,
            current_start=current.start,
            current_end=current.end,
            next_start=upcoming.start if upcoming else None,
            next_end=upcoming.end if upcoming else None,
        )

    now = dt_util.utcnow()
    start = end = next_start = next_end = None
    if current is not None and current.elapsed_min is not None:
        start = _program_start(now, current.elapsed_min, current.start_clock)
        if current.duration_min:
            end = start + timedelta(minutes=current.duration_min)
        next_start = end
        current_clock = _clock_minutes(current.start_clock)
        next_clock = _clock_minutes(upcoming.start_clock if upcoming else None)
        if current_clock is not None and next_clock is not None:
            next_start = start + _clock_distance(start, current_clock, next_clock)
    if upcoming is None:
        next_start = None
    elif next_start is not None and upcoming.duration_min:
        next_end = next_start + timedelta(minutes=upcoming.duration_min)
    return NeutrinoData(
        state=state,
        current_start=start,
        current_end=end,
        next_start=next_start,
        next_end=next_end,
    )


class NeutrinoCoordinator(DataUpdateCoordinator[NeutrinoData]):
    """Polls one box and sends it commands."""

    config_entry: NeutrinoConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: NeutrinoConfigEntry, client: NeutrinoClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=REFRESH_DELAY, immediate=False
            ),
        )
        self.client = client
        self.unique_id: str = entry.unique_id or entry.entry_id
        # The channels of the source list by name, in the order of the box.
        self.channels: dict[str, Channel] = {}
        self._slow_refresh_due: datetime | None = None
        self._slow_refresh_failed = False
        # The box has new channel lists, or may have: it was not listened to.
        self._lists_changed = False
        # While the box is read, what it announces is newer than what is
        # read: the values it names, and whether there is more to ask for.
        self._reading = False
        self._told: dict[str, Any] = {}
        self._look_again = False
        self._listener: asyncio.Task[None] | None = None
        # Whether the event stream of the box is open, and whether it was
        # asked for before: what the box did since then went unheard.
        self.listening = False
        self._asked_to_listen = False
        self._left = False
        self._unsub_stop: CALLBACK_TYPE | None = None
        self._unsub_retry: CALLBACK_TYPE | None = None

    @property
    def device_info(self) -> dr.DeviceInfo:
        """Describe the box for the device registry."""
        data = self.config_entry.data
        mac = data.get(CONF_MAC)
        return dr.DeviceInfo(
            identifiers={(DOMAIN, self.unique_id)},
            connections={(dr.CONNECTION_NETWORK_MAC, mac)} if mac else set(),
            name=self.config_entry.title,
            manufacturer=data.get(CONF_VENDOR),
            model=data.get(CONF_MODEL),
            hw_version=data.get(CONF_ARCH),
            sw_version=data.get(CONF_SOFTWARE),
            configuration_url=self.client.base_url,
        )

    # -- polling ---------------------------------------------------------

    async def _async_update_data(self) -> NeutrinoData:
        self._reading = True
        self._told = {}
        try:
            state = await self.client.async_get_state()
            now = dt_util.utcnow()
            due = self._slow_refresh_due
            if self._lists_changed or due is None or now >= due:
                self._lists_changed = False
                complete = await self._async_refresh_slow_data()
                self._slow_refresh_due = now + (
                    SLOW_REFRESH_INTERVAL if complete else SLOW_RETRY_INTERVAL
                )
        except NeutrinoAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NeutrinoError as err:
            if self._left and self.data is not None:
                # The box was let go of while it was read.
                return self.data
            raise UpdateFailed(str(err)) from err
        finally:
            self._reading = False
        if self.client.login_needed and not self._left:
            # The box shows what it does, but takes no command without one.
            self.config_entry.async_start_reauth(self.hass)
        if self._told and not state.standby:
            state = replace(state, **self._told)
        return _build_data(state)

    @callback
    def _async_refresh_finished(self) -> None:
        """Look again where the look that ended missed a change, or the box."""
        if self._left:
            return
        if self._look_again:
            self._look_again = False
            self.config_entry.async_create_background_task(
                self.hass, self._async_look_again(), f"{self.name} look again"
            )
        elif self.listening and self._lost() and self._unsub_retry is None:
            # The stream is open, so its end will not make the listener
            # look for the box, and polling may be switched off.
            self._unsub_retry = async_call_later(
                self.hass, EVENTS_RETRY_DELAY, self._async_look_for_box
            )

    async def _async_look_again(self) -> None:
        """Ask for another look once the one that ended has let go.

        Only then is it settled when the next one may start, which this
        one joins.
        """
        async with self._debounced_refresh.async_lock():
            pass
        await super().async_request_refresh()

    @callback
    def _async_look_for_box(self, _now: datetime) -> None:
        self._unsub_retry = None
        if self.listening and self._lost():
            self._debounced_refresh.async_schedule_call()

    async def async_request_refresh(self) -> None:
        """Look at the box a moment from now.

        A look that is under way may have read what changed before it did,
        so another one follows it, which is asked for once that one has
        ended.
        """
        if self._reading:
            self._look_again = True
            return
        await super().async_request_refresh()

    async def _async_refresh_slow_data(self) -> bool:
        """Read what rarely changes: the channel lists and the software.

        Returns False if a part could not be read. The box has just told
        its state, so that is no reason to call it unavailable: what is
        known stays, and the rest is asked for again a little later.
        """
        complete = True
        for refresh in (
            self.client.async_check_login,
            self._async_load_channels,
            self._async_check_device_info,
        ):
            try:
                await refresh()
            except NeutrinoAuthError:
                raise
            except NeutrinoError as err:
                complete = False
                if not self._slow_refresh_failed:
                    _LOGGER.warning(
                        "%s did not hand out its channel list or device data, "
                        "asking again in %d minutes: %s",
                        self.config_entry.title,
                        SLOW_RETRY_INTERVAL.total_seconds() // 60,
                        err,
                    )
        self._slow_refresh_failed = not complete
        return complete

    async def _async_load_channels(self) -> None:
        """Read the channels of the bouquets that fill the source list."""
        wanted = self.config_entry.options.get(CONF_BOUQUETS) or []
        bouquets = []
        if wanted:
            bouquets = [
                bouquet
                for bouquet in await self.client.async_get_bouquets()
                if bouquet.name in wanted
            ]
        if not bouquets:
            bouquets = (
                await self.client.async_get_bouquets(user_only=True)
                or await self.client.async_get_bouquets()
            )[:1]

        channels: dict[str, Channel] = {}
        for bouquet in bouquets:
            for channel in await self.client.async_get_channels(bouquet.number):
                if channel.name and channel.name not in channels:
                    channels[channel.name] = channel
        self.channels = channels

    async def _async_check_device_info(self) -> None:
        """Follow changes of the box itself, such as a software update."""
        entry = self.config_entry
        current = device_data(await self.client.async_get_device_info())
        del current[CONF_MAC]
        if all(entry.data.get(key) == value for key, value in current.items()):
            return
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, **current}
        )
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            if (DOMAIN, self.unique_id) not in device.identifiers:
                continue
            registry.async_update_device(
                device.id,
                manufacturer=current[CONF_VENDOR],
                model=current[CONF_MODEL],
                hw_version=current[CONF_ARCH],
                sw_version=current[CONF_SOFTWARE],
            )

    # -- what the box tells by itself ------------------------------------

    @callback
    def async_start_listening(self) -> None:
        """Follow the event stream of the box for as long as it is set up."""
        if self._listener is not None:
            return
        # Not a task of Home Assistant: those are waited for where it waits
        # for its work to be done, and this one ends with the box only.
        self._listener = self.hass.loop.create_task(
            self._async_listen(), name=f"{DOMAIN} events {self.config_entry.title}"
        )
        self._unsub_stop = self.hass.bus.async_listen(
            EVENT_HOMEASSISTANT_STOP, self._async_on_stop
        )

    async def _async_on_stop(self, _event: HassEvent) -> None:
        await self.async_shutdown()

    async def _async_leave(self) -> None:
        """Stop listening and sign out."""
        self._left = True
        listener, self._listener = self._listener, None
        if listener is not None:
            listener.cancel()
            await asyncio.wait({listener})
        await self.client.async_close()

    async def async_shutdown(self) -> None:
        """Stop polling, listening and taking new commands, and sign out."""
        if self._unsub_stop is not None:
            self._unsub_stop()
            self._unsub_stop = None
        if self._unsub_retry is not None:
            self._unsub_retry()
            self._unsub_retry = None
        # First, so that no look at the box starts while it is signed out of.
        await super().async_shutdown()
        await self._async_leave()

    def _lost(self) -> bool:
        """Return whether to look for the box, apart from polling it.

        A box that tells what changes may be polled rarely, or not at all,
        and it cannot tell that it is back. One that waits for a new login
        is left alone until it got one.
        """
        return (
            not self.last_update_success
            and self.client.may_push
            and not isinstance(self.last_exception, ConfigEntryAuthFailed)
        )

    async def _async_listen(self) -> None:
        """Follow the event stream, and open it again after it ended."""
        while True:
            if self._lost():
                await self.async_refresh()
            if self.last_update_success and self.client.pushes:
                try:
                    await self.client.async_listen(
                        self._async_on_event, self._async_on_stream_open
                    )
                except NeutrinoError as err:
                    _LOGGER.debug(
                        "Event stream of %s: %s", self.config_entry.title, err
                    )
                except Exception:
                    _LOGGER.exception(
                        "Unexpected error on the event stream of %s",
                        self.config_entry.title,
                    )
                finally:
                    self.listening = False
                    self._asked_to_listen = True
                await self._async_look_after_stream_end()
            await asyncio.sleep(EVENTS_RETRY_DELAY)

    async def _async_on_stream_open(self) -> None:
        """Catch up on what the box did while it was not listened to."""
        if self._asked_to_listen:
            # The stream was down for a while, or the box had no place for
            # it. The channel lists may have changed as well, which is
            # asked for rarely otherwise.
            self._lists_changed = True
        self.listening = True
        await self.async_request_refresh()

    async def _async_look_after_stream_end(self) -> None:
        """Find out what the end of the event stream means.

        The box may have gone, which the next look at it shows. Or it ended
        the session, as it does when its password changes: reading goes on
        without one, so the login is tried here.
        """
        try:
            await self.client.async_check_login()
        except NeutrinoError as err:
            _LOGGER.debug("Login at %s: %s", self.config_entry.title, err)
        await self.async_request_refresh()

    async def _async_on_event(self, name: str, data: dict[str, Any]) -> None:
        """Take in a change the box announced."""
        state = self.data.state if self.data is not None else None
        value = data.get("value")
        if name in ("volume", "mute"):
            if type(value) is not int:
                return
            # The announcement carries the new value, so the box is not
            # asked. A look that is planned or under way is left alone; one
            # that is under way may have read the value before it changed,
            # also where it finds the box awake that was in standby.
            change = {"volume": value} if name == "volume" else {"muted": bool(value)}
            self._told.update(change)
            if state is None or state.standby:
                return
            self.data = replace(self.data, state=replace(state, **change))
            self.async_update_listeners()
            return
        if name == "bouquets-changed":
            self._lists_changed = True
        elif name == "epg-updated":
            # Guide data keeps arriving. It matters where the programme of
            # the running channel is still missing.
            if state is None or state.channel is None or state.current is not None:
                return
            if not announces_channel(data, state.channel.id):
                return
        elif name not in _STATE_EVENTS:
            return
        await self.async_request_refresh()

    # -- commands --------------------------------------------------------

    def command_error(self, cause: NeutrinoError | None = None) -> HomeAssistantError:
        """Return the error to raise when the box did not take a command.

        A box that refused the login is asked for a new one.
        """
        key = "command_failed"
        placeholders = {"name": self.config_entry.title}
        if isinstance(cause, NeutrinoAuthError):
            key = "login_needed"
            self.config_entry.async_start_reauth(self.hass)
        elif isinstance(cause, NeutrinoRefusedError) and cause.code:
            key = "command_refused"
            placeholders["reason"] = cause.code
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        )

    async def _async_guard[T](self, command: Awaitable[T]) -> T:
        """Run a command and turn its failure into a Home Assistant error."""
        try:
            return await command
        except NeutrinoError as err:
            raise self.command_error(err) from err

    async def async_send(self, command: Awaitable[None], **changes: Any) -> None:
        """Send a command to the box.

        `changes` names what the command changes in the state. It is shown
        at once; the box is asked again shortly after.
        """
        await self._async_guard(command)
        if changes and self.data is not None:
            self.async_set_updated_data(
                replace(self.data, state=replace(self.data.state, **changes))
            )
        await self.async_request_refresh()

    async def _async_switch_standby(self, standby: bool) -> State | None:
        """Send the box to standby or wake it, and wait until it has done so.

        Returns the state the box reports then, or None if it took too long.
        """
        await self.client.async_set_standby(standby)
        for attempt in range(STANDBY_POLL_ATTEMPTS):
            if attempt:
                await asyncio.sleep(STANDBY_POLL_INTERVAL)
            state = await self.client.async_get_state()
            if state.standby == standby:
                return state
        return None

    async def async_set_standby(self, standby: bool) -> None:
        """Send the box to standby or wake it."""
        try:
            state = await self._async_guard(self._async_switch_standby(standby))
        except HomeAssistantError:
            # The box may have taken the command all the same.
            await self.async_request_refresh()
            raise
        if state is not None:
            self.async_set_updated_data(_build_data(state))
        # A box that just woke up fills in channel and programme a moment
        # later, so look again in any case.
        await self.async_request_refresh()

    async def _async_awake_state(self) -> State:
        """Return the state of the box, waking it first if it is in standby."""
        state = self.data.state if self.data is not None else None
        if state is None or state.standby:
            state = await self._async_switch_standby(False)
        if state is None:
            raise NeutrinoResponseError("The box did not leave standby")
        return state

    async def _async_zap(self, channel: Channel) -> State:
        state = await self._async_awake_state()
        await self.client.async_zap(channel.id, radio=channel.radio)
        mode = state.mode
        if mode in (MODE_TV, MODE_RADIO):
            mode = MODE_RADIO if channel.radio else MODE_TV
        return replace(state, mode=mode, channel=channel, current=None, next=None)

    async def async_zap(self, channel: Channel) -> None:
        """Switch to a channel, waking the box and changing to radio if needed."""
        try:
            state = await self._async_guard(self._async_zap(channel))
        except HomeAssistantError:
            # Part of it may have worked, such as the change to radio.
            await self.async_request_refresh()
            raise
        self.async_set_updated_data(_build_data(state))
        await self.async_request_refresh()

    async def async_zap_by_name(self, name: str) -> bool:
        """Switch to a channel the box finds by its name, waking it if needed.

        Returns False if the box knows no channel of that name.
        """
        try:
            await self._async_guard(self._async_awake_state())
            try:
                await self.client.async_zap_by_name(name)
            except NeutrinoError as err:
                if (
                    isinstance(err, NeutrinoRefusedError)
                    and err.code == NO_SUCH_CHANNEL
                ):
                    return False
                raise self.command_error(err) from err
            # Show the new channel at once.
            await self.async_refresh()
            return True
        finally:
            # Its programme follows a moment later. And if the channel was
            # not switched, the box may still have been woken up.
            await self.async_request_refresh()
