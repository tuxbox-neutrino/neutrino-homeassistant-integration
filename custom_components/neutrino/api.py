"""Client for the HTTP control interface (/control/) of a Neutrino box.

Every Neutrino flavour serves this interface from its built-in web server.
The module needs aiohttp only, so it can be used and tested without Home
Assistant.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

DEFAULT_PORT = 80
REQUEST_TIMEOUT = 10
# No box sends answers of this size; something else on the port might.
MAX_ANSWER_BYTES = 8 * 1024 * 1024

MODE_TV = "tv"
MODE_RADIO = "radio"

_VALID_JSON_ESCAPES = '"\\/bfnrtu'
_NO_MAC = "00:00:00:00:00:00"


class NeutrinoError(Exception):
    """Base class of everything the client raises."""


class NeutrinoConnectionError(NeutrinoError):
    """The box did not answer."""


class NeutrinoAuthError(NeutrinoError):
    """The box asks for a user name and password, or refused the ones sent."""


class NeutrinoResponseError(NeutrinoError):
    """The box answered, but not with what the request needs."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class NeutrinoRefusedError(NeutrinoResponseError):
    """The box understood a command and answered that it will not do it."""


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """What a box tells about itself."""

    vendor: str | None
    model: str | None
    arch: str | None
    mac: str | None
    software: str | None
    image: str | None

    @property
    def name(self) -> str:
        """Return a name for the box, such as "AX HD60"."""
        return " ".join(part for part in (self.vendor, self.model) if part) or (
            "Neutrino"
        )


@dataclass(frozen=True, slots=True)
class Bouquet:
    """A channel group. The number is the one the box lists it under."""

    number: int
    name: str
    radio: bool = False


@dataclass(frozen=True, slots=True)
class Channel:
    """A TV or radio channel."""

    id: str
    name: str | None
    number: int | None = None
    logo: str | None = None
    radio: bool = False


@dataclass(frozen=True, slots=True)
class Event:
    """A programme guide entry of the running channel.

    The box reports times as a clock string and whole minutes; it does not
    give a date.
    """

    title: str
    subtitle: str | None = None
    description: str | None = None
    start_clock: str | None = None
    duration_min: int | None = None
    elapsed_min: int | None = None


@dataclass(frozen=True, slots=True)
class State:
    """A snapshot of what the box is doing.

    In standby only `standby` and `recording` are read; the rest is None.
    """

    standby: bool
    recording: bool | None = None
    mode: str | None = None
    volume: int | None = None
    muted: bool | None = None
    channel: Channel | None = None
    current: Event | None = None
    next: Event | None = None
    signal: int | None = None
    snr: int | None = None
    ber: int | None = None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _key_values(text: str) -> dict[str, str]:
    """Parse lines of the form key=value."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values[key.strip()] = value.strip()
    return values


def _repair_json(text: str) -> str:
    r"""Undo what older boxes get wrong in their JSON.

    They escape apostrophes (\') and leave a comma after the last item of a
    list.
    """

    def replace(match: re.Match[str]) -> str:
        char = match.group(1)
        return match.group(0) if char in _VALID_JSON_ESCAPES else char

    text = re.sub(r"\\(.)", replace, text, flags=re.DOTALL)
    return re.sub(r",(\s*[\]}])", r"\1", text)


def _load_json(text: str) -> Any:
    """Parse JSON as boxes write it, which is not always valid JSON."""
    try:
        return json.loads(text, strict=False)
    except ValueError:
        return json.loads(_repair_json(text), strict=False)


def _event(data: Any, *, current: bool) -> Event | None:
    if not isinstance(data, dict):
        return None
    title = _text(data.get("description"))
    if title is None:
        return None
    return Event(
        title=title,
        subtitle=_text(data.get("info1")),
        description=_text(data.get("info2")),
        start_clock=_text(data.get("startTime")),
        duration_min=_int(data.get("timeTotal")),
        elapsed_min=_int(data.get("timeElapsed")) if current else None,
    )


async def _read(response: aiohttp.ClientResponse) -> bytes:
    """Read an answer, giving up on one that is too large to be from a box."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.content.iter_chunked(64 * 1024):
        size += len(chunk)
        if size > MAX_ANSWER_BYTES:
            raise NeutrinoResponseError("The answer is too large to be from a box")
        chunks.append(chunk)
    return b"".join(chunks)


def _items(value: Any) -> list[Any]:
    """Return a list from a JSON answer, empty if it is not a list."""
    return value if isinstance(value, list) else []


class NeutrinoClient:
    """Talks to one box."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int = DEFAULT_PORT,
        *,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        self._session = session
        self.host = host
        self.port = port
        self._headers: dict[str, str] = {}
        if username:
            credentials = f"{username}:{password or ''}".encode()
            self._headers["Authorization"] = "Basic " + base64.b64encode(
                credentials
            ).decode("ascii")
        address = f"[{host}]" if ":" in host and not host.startswith("[") else host
        self.base_url = f"http://{address}:{port}"

    # -- transport -------------------------------------------------------

    async def _get(self, path_and_query: str) -> tuple[bytes, str]:
        """Fetch a path from the box and return the body and content type."""
        try:
            url = URL(f"{self.base_url}{path_and_query}", encoded=True)
            async with self._session.get(
                url,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                allow_redirects=False,
            ) as response:
                body = await _read(response)
                status = response.status
                content_type = response.content_type
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as err:
            raise NeutrinoConnectionError(
                f"No answer from {self.base_url}: {err or type(err).__name__}"
            ) from err
        if status == 401:
            raise NeutrinoAuthError(f"{self.base_url} asks for a login")
        if status >= 300:
            raise NeutrinoResponseError(
                f"{self.base_url}{path_and_query.split('?')[0]} answered HTTP {status}",
                status,
            )
        return body, content_type

    async def _request(self, endpoint: str, query: str = "") -> str:
        """Call /control/<endpoint> and return the answer as text."""
        path = f"/control/{endpoint}"
        if query:
            path = f"{path}?{query}"
        body, _content_type = await self._get(path)
        return body.decode("utf-8", errors="replace")

    async def _value(self, endpoint: str, query: str = "") -> str | None:
        """Read a value the box may not offer; None if it does not."""
        try:
            text = (await self._request(endpoint, query)).strip()
        except NeutrinoResponseError:
            return None
        if not text or text == "error" or text.startswith("<"):
            return None
        return text

    async def _command(self, endpoint: str, query: str = "") -> None:
        """Run a command; the box answers "ok" or "error"."""
        text = (await self._request(endpoint, query)).strip()
        if text == "error" or text.startswith("<"):
            raise NeutrinoRefusedError(
                f"The box refused /control/{endpoint}?{query.split('=')[0]}"
            )

    async def _json(self, endpoint: str, query: str) -> dict[str, Any]:
        """Read the data part of a JSON answer."""
        text = await self._request(endpoint, query)
        try:
            answer = _load_json(text)
        except ValueError as err:
            raise NeutrinoResponseError(
                f"/control/{endpoint} did not answer with JSON"
            ) from err
        data = answer.get("data") if isinstance(answer, dict) else None
        if not isinstance(data, dict):
            raise NeutrinoResponseError(f"/control/{endpoint} answered without data")
        return data

    # -- reading ---------------------------------------------------------

    async def async_get_device_info(self) -> DeviceInfo:
        """Read vendor, model, MAC address and software of the box."""
        software = (await self._request("info")).strip()
        if not software or "<" in software or "\n" in software or len(software) > 80:
            raise NeutrinoResponseError(
                f"{self.base_url} does not answer like a Neutrino box"
            )

        vendor = model = arch = mac = None
        if hwinfo := await self._value("info", "hwinfo"):
            lines = hwinfo.splitlines()
            if match := re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", lines[0]):
                model, arch = _text(match.group(1)), _text(match.group(2))
            else:
                model = _text(lines[0])
            for line in lines[1:]:
                if line.upper().startswith("MAC:"):
                    mac = _text(line[4:].lower())
        if mac == _NO_MAC:
            mac = None

        if boxinfo := await self._value("boxinfo"):
            values = _key_values(boxinfo)
            if values.get("boxname"):
                vendor = _text(values.get("vendor"))
                model = _text(values.get("boxname"))
                arch = _text(values.get("boxarch")) or arch

        image = None
        if version := await self._value("info", "version"):
            values = _key_values(version)
            image_name = values.get("distro_name") or values.get("imagename")
            image_version = values.get("image_version") or values.get("imageversion")
            image = " ".join(part for part in (image_name, image_version) if part)

        return DeviceInfo(
            vendor=vendor,
            model=model,
            arch=arch,
            mac=mac,
            software=software,
            image=image or None,
        )

    async def async_get_state(self) -> State:
        """Read what the box is doing right now."""
        standby = (await self._request("standby")).strip().lower()
        if standby not in ("on", "off"):
            raise NeutrinoResponseError(
                f"{self.base_url} does not answer like a Neutrino box"
            )

        recording = None
        if (text := await self._value("setmode", "status")) in ("on", "off"):
            recording = text == "on"

        if standby == "on":
            return State(standby=True, recording=recording)

        mode = await self._value("getmode")
        volume = _int(await self._value("volume"))
        muted = None
        if (text := await self._value("volume", "status")) in ("0", "1"):
            muted = text == "1"

        channel, current, upcoming = await self._async_get_channel(
            radio=mode == MODE_RADIO
        )

        signal = snr = ber = None
        if text := await self._value("signal"):
            values = dict(re.findall(r"(SIG|SNR|BER):\s*(\d+)", text))
            signal, snr, ber = (_int(values.get(key)) for key in ("SIG", "SNR", "BER"))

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

    async def _async_get_channel(
        self, *, radio: bool
    ) -> tuple[Channel | None, Event | None, Event | None]:
        """Read the running channel with its current and next event."""
        try:
            data = await self._json("getchannel", "format=json&epg=true")
        except NeutrinoResponseError:
            data = {}
        items = _items(data.get("channel"))
        item = items[0] if items else None
        if isinstance(item, dict) and _text(item.get("id")):
            channel = Channel(
                id=str(item["id"]).strip(),
                name=_text(item.get("name")),
                logo=_text(item.get("logo")),
                radio=radio,
            )
            current = _event(item.get("firstEPG"), current=True)
            upcoming = _event(item.get("secondEPG"), current=False)
            return channel, current, upcoming if current else None

        # No usable JSON: the id alone still tells which channel is running.
        channel_id = await self._value("zapto")
        if channel_id and re.fullmatch(r"[0-9a-fA-F]+", channel_id):
            return Channel(id=channel_id, name=None, radio=radio), None, None
        return None, None, None

    async def async_get_bouquets(
        self, *, radio: bool = False, user_only: bool = False
    ) -> list[Bouquet]:
        """List the bouquets that hold TV (or radio) channels."""
        query = f"format=json&mode={'RADIO' if radio else 'TV'}"
        if user_only:
            query += "&fav=true"
        data = await self._json("getbouquets", query)
        bouquets = []
        for item in _items(data.get("bouquets")):
            number = _int(item.get("number")) if isinstance(item, dict) else None
            if number is not None:
                bouquets.append(
                    Bouquet(
                        number=number,
                        name=_text(item.get("name")) or str(number),
                        radio=radio,
                    )
                )
        return bouquets

    async def async_get_channels(
        self, bouquet: int, *, radio: bool = False
    ) -> list[Channel]:
        """List the TV (or radio) channels of one bouquet."""
        data = await self._json(
            "getbouquet",
            f"bouquet={int(bouquet)}&mode={'RADIO' if radio else 'TV'}&format=json",
        )
        channels = []
        for item in _items(data.get("channels")):
            if isinstance(item, dict) and _text(item.get("id")):
                channels.append(
                    Channel(
                        id=str(item["id"]).strip(),
                        name=_text(item.get("name")),
                        number=_int(item.get("number")),
                        logo=_text(item.get("logo")),
                        radio=radio,
                    )
                )
        return channels

    async def async_get_image(self, path: str | None) -> tuple[bytes, str] | None:
        """Fetch a picture, such as a channel logo, by its path on the box."""
        if not path or not path.startswith("/") or path.startswith("//"):
            return None
        try:
            body, content_type = await self._get(quote(path, safe="/"))
        except NeutrinoResponseError:
            return None
        if not body or not content_type.startswith("image/"):
            return None
        return body, content_type

    # -- commands --------------------------------------------------------

    async def async_set_standby(self, standby: bool) -> None:
        """Send the box to standby or wake it up."""
        await self._command("standby", "on" if standby else "off")

    async def async_set_volume(self, volume: int) -> None:
        """Set the volume on the box's scale of 0 to 100."""
        await self._command("volume", str(max(0, min(100, int(volume)))))

    async def async_set_mute(self, mute: bool) -> None:
        """Mute or unmute the sound."""
        await self._command("volume", "mute" if mute else "unmute")

    async def async_zap(self, channel_id: str) -> None:
        """Switch to a channel by its id."""
        await self._command("zapto", quote(channel_id, safe=""))

    async def async_zap_by_name(self, name: str) -> None:
        """Switch to a channel by its name, which the box looks up."""
        await self._command("zapto", f"name={quote(name, safe='')}")

    async def async_set_mode(self, mode: str) -> None:
        """Switch between TV and radio."""
        if mode not in (MODE_TV, MODE_RADIO):
            raise ValueError(f"Unknown mode: {mode}")
        await self._command("setmode", mode)

    async def async_send_key(self, key: str) -> None:
        """Press a key of the remote control, such as KEY_OK."""
        await self._command("rcem", quote(key, safe=""))

    async def async_send_message(
        self,
        message: str,
        *,
        timeout: int | None = None,  # noqa: ASYNC109
        confirm: bool = False,
    ) -> None:
        """Show a text on the TV.

        A popup disappears by itself; with `confirm` the message stays until
        somebody presses OK on the remote control. `timeout` is the number
        of seconds the box shows the text, not a time limit for this call.
        """
        query = f"{'nmsg' if confirm else 'popup'}={quote(message, safe='')}"
        if timeout is not None:
            query += f"&timeout={int(timeout)}"
        await self._command("message", query)

    async def async_reboot(self) -> None:
        """Restart the box."""
        await self._command("reboot")

    async def async_shutdown(self) -> None:
        """Switch the box off."""
        await self._command("shutdown")
