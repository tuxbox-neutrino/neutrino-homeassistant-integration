"""Client for /api/v1, the HTTP interface of current Neutrino versions.

The box lets its home network read without a sign-in. Whatever changes
something needs a session, opened with the user name and the password of
the box's web interface.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

import aiohttp

from .link import REQUEST_TIMEOUT, Answer, Link
from .model import (
    MODE_RADIO,
    MODE_TV,
    NO_SUCH_CHANNEL,
    Bouquet,
    Channel,
    DeviceInfo,
    Event,
    NeutrinoAuthError,
    NeutrinoBusyError,
    NeutrinoConnectionError,
    NeutrinoError,
    NeutrinoHostError,
    NeutrinoPasswordChangeError,
    NeutrinoRefusedError,
    NeutrinoResponseError,
    State,
    as_list,
    as_text,
)

API = "/api/v1"
SESSION_COOKIE = "nhttpd-session"
CSRF_HEADER = "X-CSRF-Token"

# How many channels to ask for at a time, which is the most the box hands out.
PAGE_SIZE = 500
MAX_PAGES = 40
# The longest text the box puts on the screen, in bytes.
MESSAGE_BYTES = 4096
# How far ahead to look in the guide for the programme after the running one.
GUIDE_WINDOW = 12 * 60 * 60
# The box looks through its picture folders for the list of channel logos,
# so it is asked for rarely.
LOGO_LIST_AGE = 60 * 60
LOGO_LIST_RETRY = 5 * 60
# The event stream carries a sign of life every 20 seconds.
EVENTS_SILENCE = 90
# How long to leave a box alone that puts sign-ins off without saying how long.
BUSY_WAIT = 15
# What the box says to a command it took.
_TAKEN = (202, 204)

_MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
_NO_MAC = "00:00:00:00:00:00"
_RADIO_KINDS = ("radio", "webradio")

type EventHandler = Callable[[str, dict[str, Any]], Awaitable[None]]


def _json(answer: Answer) -> Any:
    try:
        return json.loads(answer.body)
    except ValueError:
        return None


def _code(answer: Answer) -> str | None:
    """Return the name the box gives a refusal, such as "box-in-standby"."""
    data = _json(answer) if "json" in answer.content_type else None
    kind = data.get("type") if isinstance(data, dict) else None
    return kind.rsplit("/", 1)[-1] if isinstance(kind, str) and kind else None


def _interfaces(items: list[Any]) -> list[tuple[int, str]]:
    """Return kind and hardware address of the interfaces, the best first.

    The best is the one that has an address, wired before wireless. The
    kind is 0 for a wired network card, 1 for a wireless one and 2 for
    whatever else the box lists, such as a bridge.
    """
    found: list[tuple[tuple[bool, int, int], str]] = []
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        mac = str(item.get("mac") or "").strip().lower()
        if not _MAC.fullmatch(mac) or mac == _NO_MAC:
            continue
        name = str(item.get("name") or "")
        kind = (
            0 if name.startswith(("eth", "en")) else 1 if name.startswith("wl") else 2
        )
        found.append(((not item.get("ipv4"), kind, position), mac))
    return [(rank[1], mac) for rank, mac in sorted(found)]


def announces_channel(data: dict[str, Any], channel_id: str | None) -> bool:
    """Return whether an event of the stream is about a channel.

    Events about guide data name the channel by the lower 48 bits of its id.
    """
    announced = data.get("channel_id")
    if not channel_id or not isinstance(announced, str):
        return False
    try:
        return (int(channel_id, 16) ^ int(announced, 16)) & 0xFFFFFFFFFFFF == 0
    except ValueError:
        return False


def _moment(value: Any) -> datetime | None:
    if type(value) is not int or value <= 0:
        return None
    return datetime.fromtimestamp(value, UTC)


class CoreApiClient:
    """Talks to one box over /api/v1."""

    # The box tells what changes on its event stream.
    pushes = True

    def __init__(
        self, link: Link, username: str | None = None, password: str | None = None
    ) -> None:
        self._link = link
        self._username = username or None
        self._password = password or ""
        self._cookie: str | None = None
        self._csrf = ""
        self._csrf_header = CSRF_HEADER
        self._login_lock = asyncio.Lock()
        # A sign-in the box refused is not tried again: wrong ones make the
        # box slow down the sign-ins of everybody.
        self._refused: NeutrinoAuthError | None = None
        self._no_login_before = 0.0
        self._sign_ins: set[asyncio.Future[None]] = set()
        self._closed = False
        # Ids of the channels with a picture, for TV and for radio.
        self._logos: dict[bool, tuple[float, frozenset[str]]] = {}
        # Long texts of the programmes last shown, by event id and start.
        self._long_texts: dict[tuple[str, int], str | None] = {}

    @property
    def login_needed(self) -> bool:
        """Return whether commands need a login that is not known."""
        return self._username is None

    def _signed_out(self) -> NeutrinoError:
        """Return the error for asking after async_close."""
        return NeutrinoError(f"Signed out of {self._link.base_url}")

    async def async_probe(self) -> bool:
        """Return whether the box offers this interface."""
        if self._closed:
            raise self._signed_out()
        answer = await self._link.request("GET", f"{API}/session")
        if answer.status == 400 and _code(answer) == "no-authority":
            raise self._refusal(answer, "/session")
        data = _json(answer) if answer.status == 200 else None
        return isinstance(data, dict) and "level" in data

    # -- transport -------------------------------------------------------

    def _refusal(self, answer: Answer, path: str) -> NeutrinoError:
        """Return the error for an answer that is a refusal."""
        status, code = answer.status, _code(answer)
        message = (
            f"{self._link.base_url}{API}{path.split('?')[0]} answered HTTP {status}"
        )
        if code:
            message = f"{message} ({code})"
        error: NeutrinoError
        if status == 400 and code == "no-authority":
            error = NeutrinoHostError(message, status, code)
        elif status == 403 and code == "password-change-required":
            error = NeutrinoPasswordChangeError(message)
        elif status in (401, 403):
            error = NeutrinoAuthError(message)
        elif status == 429:
            error = NeutrinoBusyError(message, status, code)
        elif 400 <= status < 500:
            error = NeutrinoRefusedError(message, status, code)
        else:
            error = NeutrinoResponseError(message, status, code)
        # This interface names each of its refusals, and it sends nobody on
        # to another address.
        error.foreign = code is None and (status < 500 or status == 501)
        return error

    def _stranger(self, message: str) -> NeutrinoResponseError:
        """Return the error for an answer this interface does not give."""
        error = NeutrinoResponseError(message)
        error.foreign = True
        return error

    async def _async_login(self, stale: str | None) -> None:
        """Open a session, unless another request has opened one meanwhile.

        `stale` is the session the box did not take any more. The sign-in
        goes on where the request that asked for it is given up: the box
        may have opened the session by then, and nobody would close it.
        """
        sign_in = asyncio.ensure_future(self._async_sign_in(stale))
        self._sign_ins.add(sign_in)
        sign_in.add_done_callback(self._sign_in_done)
        await asyncio.shield(sign_in)

    def _sign_in_done(self, sign_in: asyncio.Future[None]) -> None:
        self._sign_ins.discard(sign_in)
        if not sign_in.cancelled():
            # Who asked for it may be gone, and takes no error then.
            sign_in.exception()

    async def _async_sign_in(self, stale: str | None) -> None:
        async with self._login_lock:
            if self._cookie is not None and self._cookie != stale:
                return
            self._cookie = None
            if self._closed:
                raise self._signed_out()
            if self._refused is not None:
                raise type(self._refused)(str(self._refused))
            if time.monotonic() < self._no_login_before:
                raise NeutrinoBusyError(
                    f"{self._link.base_url} takes no sign-in for the moment", 429
                )
            answer = await self._link.request(
                "POST",
                f"{API}/login",
                json={"user": self._username, "password": self._password},
            )
            if answer.status == 429:
                wait = answer.headers.get("retry-after", "")
                self._no_login_before = time.monotonic() + (
                    int(wait) if wait.isascii() and wait.isdigit() else BUSY_WAIT
                )
            if answer.status == 401:
                self._refused = NeutrinoAuthError(
                    f"{self._link.base_url} refused the user name or the password"
                )
                raise type(self._refused)(str(self._refused))
            if answer.status != 200:
                raise self._refusal(answer, "/login")
            state = _json(answer)
            cookie = answer.cookies.get(SESSION_COOKIE)
            if not isinstance(state, dict) or not cookie:
                raise NeutrinoResponseError(
                    f"{self._link.base_url} signed in without opening a session"
                )
            self._csrf = str(state.get("csrf") or "")
            self._csrf_header = str(state.get("csrf_header") or CSRF_HEADER)
            self._cookie = cookie
            if self._closed:
                # Signed out while the box was answering: nobody uses the
                # session it has opened.
                await self._async_sign_out()
                raise self._signed_out()

    async def async_check_login(self) -> None:
        """Sign in again if the box has ended the session.

        The home network may read without one, so a session that is gone
        would show with the next command only.
        """
        if self._username is None or self._cookie is None:
            return
        used = self._cookie
        answer = await self._link.request(
            "GET", f"{API}/session", headers=self._headers("GET")
        )
        if answer.status != 200:
            raise self._refusal(answer, "/session")
        state = _json(answer)
        if not isinstance(state, dict) or not isinstance(
            state.get("authenticated"), bool
        ):
            # A box tells the state of a session also when it has ended it.
            raise self._stranger(
                f"{self._link.base_url}{API}/session does not answer like a "
                "Neutrino box"
            )
        if state["authenticated"]:
            return
        await self._async_login(used)

    async def async_close(self) -> None:
        """Sign out for good, so the box keeps no session nobody uses.

        A request that is still under way then does not sign in again, and
        a sign-in the box is answering is waited for and undone.
        """
        self._closed = True
        if self._sign_ins:
            await asyncio.wait(self._sign_ins)
        await self._async_sign_out()

    async def _async_sign_out(self) -> None:
        if self._cookie is None:
            return
        headers = self._headers("POST")
        self._cookie = None
        with suppress(NeutrinoError):
            await self._link.request("POST", f"{API}/logout", headers=headers)

    def _headers(self, method: str) -> dict[str, str]:
        if self._cookie is None:
            return {}
        headers = {"Cookie": f"{SESSION_COOKIE}={self._cookie}"}
        if method != "GET":
            headers[self._csrf_header] = self._csrf
        return headers

    async def _answer(self, method: str, path: str, body: Any = None) -> Answer:
        """Send a request, signing in first, or again once the session ran out.

        `path` is a path on the box with its query, already encoded.
        """
        if self._closed:
            raise self._signed_out()
        if self._username is not None and self._cookie is None:
            await self._async_login(None)
        used = self._cookie
        answer = await self._link.request(
            method, path, headers=self._headers(method), json=body
        )
        if (
            self._username is not None
            and answer.status == 403
            and _code(answer) == "not-permitted"
        ):
            await self._async_login(used)
            answer = await self._link.request(
                method, path, headers=self._headers(method), json=body
            )
        return answer

    async def _get(self, path: str, **query: Any) -> Any:
        """Read a route and return its JSON answer."""
        full = f"{API}{path}"
        if query:
            full = f"{full}?{urlencode(query)}"
        answer = await self._answer("GET", full)
        if answer.status != 200:
            raise self._refusal(answer, path)
        data = _json(answer)
        if data is None:
            raise self._stranger(f"{API}{path} did not answer with JSON")
        return data

    async def _optional(self, path: str, **query: Any) -> dict[str, Any] | None:
        """Read what a box may have nothing to tell about; None if so."""
        try:
            data = await self._get(path, **query)
        except (NeutrinoBusyError, NeutrinoHostError):
            raise
        except NeutrinoResponseError:
            return None
        return data if isinstance(data, dict) else None

    async def _command(self, method: str, path: str, body: Any = None) -> None:
        """Send a command, which the box takes and carries out a moment later.

        Another answer that tells of success is not one of the box. The
        command is not sent again then: the box may be behind what
        answered, and have carried it out.
        """
        answer = await self._answer(method, f"{API}{path}", body)
        if answer.status >= 300:
            raise self._refusal(answer, path)
        if answer.status not in _TAKEN or (answer.body and _json(answer) is None):
            raise NeutrinoResponseError(
                f"{self._link.base_url}{API}{path} does not answer like a Neutrino box"
            )

    # -- reading ---------------------------------------------------------

    async def async_get_device_info(self) -> DeviceInfo:
        """Read vendor, model, MAC address and software of the box."""
        info = await self._get("/system/info")
        if not isinstance(info, dict) or not isinstance(info.get("api"), dict):
            raise self._stranger(
                f"{self._link.base_url} does not answer like a Neutrino box"
            )
        interfaces = await self._optional("/network/interfaces") or {}
        image = " ".join(
            part
            for part in (as_text(info.get("os")), as_text(info.get("image_version")))
            if part
        )
        cards = _interfaces(as_list(interfaces.get("items")))
        return DeviceInfo(
            vendor=as_text(info.get("vendor")),
            model=as_text(info.get("model")),
            arch=as_text(info.get("chipset")),
            # On a box with the usual interfaces the one /control/ names,
            # so the box is the same device on either interface.
            mac=cards[0][1] if cards else None,
            software=as_text(info.get("neutrino_version")),
            image=image or None,
            macs=tuple(dict.fromkeys(mac for kind, mac in cards if kind < 2)),
        )

    async def async_get_state(self) -> State:
        """Read what the box is doing right now."""
        standby = await self._get("/system/standby")
        if not isinstance(standby, dict) or not isinstance(standby.get("on"), bool):
            raise self._stranger(
                f"{self._link.base_url} does not answer like a Neutrino box"
            )

        recording = None
        if (data := await self._optional("/recordings")) is not None:
            recording = any(
                isinstance(item, dict) and item.get("timeshift") is not True
                for item in as_list(data.get("items"))
            )

        if standby["on"]:
            return State(standby=True, recording=recording)

        volume = muted = None
        if (data := await self._optional("/osd/volume")) is not None:
            if type(data.get("percent")) is int:
                volume = data["percent"]
            if isinstance(data.get("muted"), bool):
                muted = data["muted"]

        channel = None
        current = upcoming = None
        if (data := await self._optional("/channels/current")) is not None:
            radio = data.get("kind") in _RADIO_KINDS
            channel = self._channel(data, await self._async_logo_ids(radio))
        if channel is not None:
            current, upcoming = await self._async_guide(channel.id)

        signal = snr = ber = None
        if (data := await self._optional("/tuner/signal")) is not None:
            scale = data.get("full_scale")
            if type(scale) is int and scale > 0:
                if type(data.get("strength")) is int:
                    signal = round(100 * data["strength"] / scale)
                if type(data.get("snr")) is int:
                    snr = round(100 * data["snr"] / scale)
            if type(data.get("bit_error_rate")) is int:
                ber = data["bit_error_rate"]

        mode = None
        if channel is not None:
            mode = MODE_RADIO if channel.radio else MODE_TV
        return State(
            standby=False,
            recording=recording,
            mode=mode,
            volume=volume,
            muted=muted,
            channel=channel,
            current=current,
            next=upcoming,
            signal=signal,
            snr=snr,
            ber=ber,
        )

    @staticmethod
    def _channel(item: dict[str, Any], logo_ids: frozenset[str]) -> Channel | None:
        channel_id = as_text(item.get("id"))
        if channel_id is None:
            return None
        number = item.get("number")
        return Channel(
            id=channel_id,
            name=as_text(item.get("name")),
            number=number if type(number) is int and number > 0 else None,
            logo=f"{API}/channels/{channel_id}/logo"
            if channel_id in logo_ids
            else None,
            radio=item.get("kind") in _RADIO_KINDS,
        )

    async def _async_logo_ids(self, radio: bool) -> frozenset[str]:
        """Return the ids of the TV (or radio) channels the box has a picture for."""
        now = time.monotonic()
        known = self._logos.get(radio)
        if known is not None and now < known[0]:
            return known[1]
        ids: frozenset[str] = frozenset()
        keep = LOGO_LIST_RETRY
        data = await self._optional(
            "/channels/logos", mode=MODE_RADIO if radio else MODE_TV, files="true"
        )
        if data is not None:
            keep = LOGO_LIST_AGE
            ids = frozenset(
                str(item["id"])
                for item in as_list(data.get("items"))
                if isinstance(item, dict) and item.get("id") and item.get("path")
            )
        self._logos[radio] = (now + keep, ids)
        return ids

    async def _async_guide(self, channel_id: str) -> tuple[Event | None, Event | None]:
        """Read the running programme of a channel and the one after it."""
        now = int(time.time())
        data = await self._optional(
            "/epg", channel=channel_id, **{"from": now, "to": now + GUIDE_WINDOW}
        )
        current = upcoming = None
        for item in as_list((data or {}).get("items")):
            if not isinstance(item, dict) or as_text(item.get("title")) is None:
                continue
            start, duration = item.get("start"), item.get("duration")
            if type(start) is not int or type(duration) is not int:
                continue
            if start <= now < start + duration:
                current = current or item
            elif start > now:
                upcoming = upcoming or item
        if current is None:
            return None, None

        events = []
        texts: dict[tuple[str, int], str | None] = {}
        for item in (current, upcoming):
            if item is None:
                events.append(None)
                continue
            key = (str(item.get("id") or ""), item["start"])
            if key in self._long_texts:
                texts[key] = self._long_texts[key]
            else:
                detail = await self._optional("/epg/event", id=key[0], start=key[1])
                texts[key] = as_text((detail or {}).get("long_description"))
            begin = _moment(item["start"])
            events.append(
                Event(
                    title=str(item["title"]).strip(),
                    subtitle=as_text(item.get("description")),
                    description=texts[key],
                    duration_min=item["duration"] // 60,
                    start=begin,
                    end=begin + timedelta(seconds=item["duration"]) if begin else None,
                )
            )
        self._long_texts = texts
        return events[0], events[1]

    async def async_get_bouquets(
        self, *, radio: bool = False, user_only: bool = False
    ) -> list[Bouquet]:
        """List the bouquets that hold TV (or radio) channels.

        Bouquets the box leaves out of its own lists are left out here too.
        """
        data = await self._get("/bouquets")
        count = "radio_count" if radio else "tv_count"
        bouquets = []
        for item in as_list(data.get("items") if isinstance(data, dict) else None):
            if not isinstance(item, dict) or type(item.get("id")) is not int:
                continue
            if item.get("hidden") is True or not item.get(count):
                continue
            if user_only and item.get("user_bouquet") is not True:
                continue
            bouquets.append(
                Bouquet(
                    number=item["id"],
                    name=as_text(item.get("name")) or str(item["id"]),
                    radio=radio,
                )
            )
        return bouquets

    async def _async_channel_items(self, **query: Any) -> list[dict[str, Any]]:
        """Read a channel list, which the box hands out a page at a time."""
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            page_query = {**query, "limit": PAGE_SIZE}
            if cursor:
                page_query["cursor"] = cursor
            data = await self._get("/channels", **page_query)
            page = as_list(data.get("items") if isinstance(data, dict) else None)
            items += [item for item in page if isinstance(item, dict)]
            cursor = as_text(data.get("next_cursor")) if page else None
            if not cursor:
                break
        return items

    async def async_get_channels(
        self, bouquet: int, *, radio: bool = False
    ) -> list[Channel]:
        """List the TV (or radio) channels of one bouquet."""
        logo_ids = await self._async_logo_ids(radio)
        items = await self._async_channel_items(
            bouquet=bouquet, mode=MODE_RADIO if radio else MODE_TV
        )
        channels = (self._channel(item, logo_ids) for item in items)
        return [channel for channel in channels if channel is not None]

    async def async_get_image(self, path: str) -> tuple[bytes, str] | None:
        """Fetch a picture, such as a channel logo, by its path on the box."""
        answer = await self._answer("GET", quote(path, safe="/"))
        if answer.status != 200 or not answer.body:
            return None
        if not answer.content_type.startswith("image/"):
            return None
        return answer.body, answer.content_type

    async def async_listen(
        self,
        on_event: EventHandler,
        on_open: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Follow the event stream of the box until it ends.

        `on_event` gets the name of each event and what it carries. `on_open`
        is called once the box has opened the stream: nothing it announces
        from then on is lost, so that is the moment to read what may have
        changed before.

        A stream opened with a session ends when the session does. A stream
        the box refuses says nothing about the session: the box also refuses
        when it has no place for another stream.
        """
        if self._closed:
            raise self._signed_out()
        if self._username is not None and self._cookie is None:
            await self._async_login(None)
        try:
            async with self._link.session.get(
                self._link.url(f"{API}/events"),
                headers={**self._headers("GET"), "Accept": "text/event-stream"},
                timeout=aiohttp.ClientTimeout(
                    total=None, sock_connect=REQUEST_TIMEOUT, sock_read=EVENTS_SILENCE
                ),
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise NeutrinoResponseError(
                        f"{self._link.base_url}{API}/events answered "
                        f"HTTP {response.status}",
                        response.status,
                    )
                if response.content_type != "text/event-stream":
                    raise self._stranger(
                        f"{self._link.base_url}{API}/events is no event stream"
                    )
                if on_open is not None:
                    await on_open()
                name: str | None = None
                data: list[str] = []
                async for raw in response.content:
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    if not line:
                        if name is not None:
                            await on_event(name, _event_data("\n".join(data)))
                        name, data = None, []
                    elif line.startswith("event:"):
                        name = line[6:].strip()
                    elif line.startswith("data:"):
                        data.append(line[5:].removeprefix(" "))
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as err:
            raise NeutrinoConnectionError(
                f"The event stream of {self._link.base_url} broke off: "
                f"{err or type(err).__name__}"
            ) from err

    # -- commands --------------------------------------------------------

    async def async_set_standby(self, standby: bool) -> None:
        """Send the box to standby or wake it up."""
        await self._command("POST", "/system/standby", {"on": standby})

    async def async_set_volume(self, volume: int) -> None:
        """Set the volume on the box's scale of 0 to 100."""
        await self._command("PUT", "/osd/volume", {"percent": volume})

    async def async_set_mute(self, mute: bool) -> None:
        """Mute or unmute the sound."""
        await self._command("PUT", "/osd/mute", {"on": mute})

    async def async_zap(self, channel_id: str, *, radio: bool | None = None) -> None:
        """Switch to a channel by its id.

        The box wakes up for it, changes between TV and radio by itself and
        ends a recording or file it is playing.
        """
        await self._command(
            "POST",
            "/zap",
            {"channel_id": channel_id, "wake": True, "stop_playback": True},
        )

    async def async_zap_by_name(self, name: str) -> None:
        """Switch to the first channel of that name in the box's lists."""
        wanted = name.strip().casefold()
        for mode in (MODE_TV, MODE_RADIO):
            for item in await self._async_channel_items(mode=mode):
                found = str(item.get("name") or "").strip().casefold()
                if found == wanted and as_text(item.get("id")):
                    await self.async_zap(str(item["id"]).strip())
                    return
        raise NeutrinoRefusedError(
            f"The box has no channel named {name}", 404, NO_SUCH_CHANNEL
        )

    async def async_set_mode(self, mode: str) -> None:
        """Switch between TV and radio."""
        await self._command("POST", "/mode", {"mode": mode, "wake": True})

    async def async_send_key(self, key: str) -> None:
        """Press a key of the remote control, such as KEY_OK."""
        await self._command("POST", "/osd/remote/key", {"name": key})

    async def async_send_message(
        self,
        message: str,
        *,
        timeout: int | None = None,  # noqa: ASYNC109
        confirm: bool = False,
    ) -> None:
        """Show a text on the TV, as a popup or until it is closed at the box.

        How long the box shows either is a setting of the box on this
        interface, so `timeout` has no effect.
        """
        text = message.encode()[:MESSAGE_BYTES].decode(errors="ignore")
        await self._command(
            "POST", "/osd/message", {"text": text, "kind": "box" if confirm else "hint"}
        )

    async def async_reboot(self) -> None:
        """Restart the box."""
        await self._command("POST", "/system/reboot")

    async def async_shutdown(self) -> None:
        """Switch the box off."""
        await self._command("POST", "/system/shutdown")


def _event_data(text: str) -> dict[str, Any]:
    """Return what an event of the stream carries."""
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
