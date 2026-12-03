"""Keeps the state of one box up to date and sends it commands."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_MAC,
    CONF_MODEL,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    MODE_RADIO,
    MODE_TV,
    Channel,
    DeviceInfo,
    Event,
    NeutrinoAuthError,
    NeutrinoClient,
    NeutrinoError,
    NeutrinoRefusedError,
    NeutrinoResponseError,
    State,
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
    REFRESH_DELAY,
    SLOW_REFRESH_INTERVAL,
    SLOW_RETRY_INTERVAL,
    STANDBY_POLL_ATTEMPTS,
    STANDBY_POLL_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type NeutrinoConfigEntry = ConfigEntry[NeutrinoCoordinator]


def create_client(hass: HomeAssistant, data: Mapping[str, Any]) -> NeutrinoClient:
    """Create the client for a box from the data of its config entry."""
    return NeutrinoClient(
        async_get_clientsession(hass),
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
    now = dt_util.utcnow()
    start = end = next_start = None
    current: Event | None = state.current
    if current is not None and current.elapsed_min is not None:
        start = _program_start(now, current.elapsed_min, current.start_clock)
        if current.duration_min:
            end = start + timedelta(minutes=current.duration_min)
        next_start = end
        current_clock = _clock_minutes(current.start_clock)
        next_clock = _clock_minutes(state.next.start_clock if state.next else None)
        if current_clock is not None and next_clock is not None:
            next_start = start + _clock_distance(start, current_clock, next_clock)
    return NeutrinoData(
        state=state,
        current_start=start,
        current_end=end,
        next_start=next_start if state.next else None,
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
        try:
            state = await self.client.async_get_state()
            now = dt_util.utcnow()
            if self._slow_refresh_due is None or now >= self._slow_refresh_due:
                complete = await self._async_refresh_slow_data()
                self._slow_refresh_due = now + (
                    SLOW_REFRESH_INTERVAL if complete else SLOW_RETRY_INTERVAL
                )
        except NeutrinoAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NeutrinoError as err:
            raise UpdateFailed(str(err)) from err
        return _build_data(state)

    async def _async_refresh_slow_data(self) -> bool:
        """Read what rarely changes: the channel lists and the software.

        Returns False if a part could not be read. The box has just told
        its state, so that is no reason to call it unavailable: what is
        known stays, and the rest is asked for again a little later.
        """
        complete = True
        for refresh in (self._async_load_channels, self._async_check_device_info):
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

    # -- commands --------------------------------------------------------

    def command_error(self) -> HomeAssistantError:
        """Return the error to raise when the box did not take a command."""
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_failed",
            translation_placeholders={"name": self.config_entry.title},
        )

    async def _async_guard[T](self, command: Awaitable[T]) -> T:
        """Run a command and turn its failure into a Home Assistant error."""
        try:
            return await command
        except NeutrinoError as err:
            raise self.command_error() from err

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
        mode = state.mode
        if mode in (MODE_TV, MODE_RADIO) and (mode == MODE_RADIO) != channel.radio:
            mode = MODE_RADIO if channel.radio else MODE_TV
            await self.client.async_set_mode(mode)
        await self.client.async_zap(channel.id)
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
            except NeutrinoRefusedError:
                return False
            except NeutrinoError as err:
                raise self.command_error() from err
            # Show the new channel at once.
            await self.async_refresh()
            return True
        finally:
            # Its programme follows a moment later. And if the channel was
            # not switched, the box may still have been woken up.
            await self.async_request_refresh()
