"""Client for /control/, the HTTP interface older Neutrino versions have.

Current versions keep it for the programs written against it. It is used
here for a box that does not offer /api/v1.
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any
from urllib.parse import quote

from .link import Answer, Link
from .model import (
    MODE_RADIO,
    MODE_TV,
    NO_SUCH_CHANNEL,
    Bouquet,
    Channel,
    DeviceInfo,
    Event,
    NeutrinoAuthError,
    NeutrinoError,
    NeutrinoRefusedError,
    NeutrinoResponseError,
    State,
    as_int,
    as_list,
    as_text,
)

_VALID_JSON_ESCAPES = '"\\/bfnrtu'
_NO_MAC = "00:00:00:00:00:00"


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
    title = as_text(data.get("description"))
    if title is None:
        return None
    return Event(
        title=title,
        subtitle=as_text(data.get("info1")),
        description=as_text(data.get("info2")),
        start_clock=as_text(data.get("startTime")),
        duration_min=as_int(data.get("timeTotal")),
        elapsed_min=as_int(data.get("timeElapsed")) if current else None,
    )


class ControlClient:
    """Talks to one box over /control/."""

    # The box tells changes only when it is asked.
    pushes = False

    def __init__(
        self, link: Link, username: str | None = None, password: str | None = None
    ) -> None:
        self._link = link
        # The header that carries the login, where a user name is known.
        self._login: dict[str, str] = {}
        self._closed = False
        if username:
            credentials = f"{username}:{password or ''}".encode()
            self._login["Authorization"] = "Basic " + base64.b64encode(
                credentials
            ).decode("ascii")

    @property
    def login_needed(self) -> bool:
        """Return whether commands need a login that is not known.

        A box that wants one says so with its first answer already.
        """
        return False

    async def async_check_login(self) -> None:
        """Nothing to check: the box asks for the login where it wants it."""

    async def async_close(self) -> None:
        """Ask the box nothing from now on."""
        self._closed = True

    # -- transport -------------------------------------------------------

    async def _send(
        self, path_and_query: str, headers: dict[str, str] | None = None
    ) -> Answer:
        if self._closed:
            raise NeutrinoError(f"{self._link.base_url} is not asked any more")
        return await self._link.request("GET", path_and_query, headers=headers)

    async def _get(self, path_and_query: str) -> Answer:
        """Fetch a path from the box.

        The login goes out with a request only after the box has asked for
        it in its answer to that very request. The address may be that of
        something else from one request to the next, which is sent no
        login it did not ask for the way a box does.
        """
        base_url = self._link.base_url
        answer = await self._send(path_and_query)
        if (
            answer.status == 401
            and self._login
            and answer.headers.get("www-authenticate", "")[:5].lower() == "basic"
        ):
            answer = await self._send(path_and_query, self._login)
        if answer.status == 401:
            raise NeutrinoAuthError(f"{base_url} asks for a login")
        if answer.status >= 300:
            raise NeutrinoResponseError(
                f"{base_url}{path_and_query.split('?')[0]} answered "
                f"HTTP {answer.status}",
                answer.status,
            )
        return answer

    async def _request(self, endpoint: str, query: str = "") -> str:
        """Call /control/<endpoint> and return the answer as text."""
        path = f"/control/{endpoint}"
        if query:
            path = f"{path}?{query}"
        return (await self._get(path)).text

    def _not_a_box(
        self, error: NeutrinoResponseError | None = None
    ) -> NeutrinoResponseError:
        """Return the error for an answer no box gives where each has one.

        Something else may have the address.
        """
        if error is None:
            error = NeutrinoResponseError(
                f"{self._link.base_url} does not answer like a Neutrino box"
            )
        error.foreign = True
        return error

    async def _known(self, endpoint: str) -> str:
        """Read what every box with this interface has an answer to."""
        try:
            return (await self._request(endpoint)).strip()
        except NeutrinoResponseError as err:
            self._not_a_box(err)
            raise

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
        software = await self._known("info")
        if not software or "<" in software or "\n" in software or len(software) > 80:
            raise self._not_a_box()

        vendor = model = arch = mac = None
        if hwinfo := await self._value("info", "hwinfo"):
            lines = hwinfo.splitlines()
            if match := re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", lines[0]):
                model, arch = as_text(match.group(1)), as_text(match.group(2))
            else:
                model = as_text(lines[0])
            for line in lines[1:]:
                if line.upper().startswith("MAC:"):
                    mac = as_text(line[4:].lower())
        if mac == _NO_MAC:
            mac = None

        if boxinfo := await self._value("boxinfo"):
            values = _key_values(boxinfo)
            if values.get("boxname"):
                vendor = as_text(values.get("vendor"))
                model = as_text(values.get("boxname"))
                arch = as_text(values.get("boxarch")) or arch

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
        standby = (await self._known("standby")).lower()
        if standby not in ("on", "off"):
            raise self._not_a_box()

        recording = None
        if (text := await self._value("setmode", "status")) in ("on", "off"):
            recording = text == "on"

        if standby == "on":
            return State(standby=True, recording=recording)

        mode = await self._value("getmode")
        volume = as_int(await self._value("volume"))
        muted = None
        if (text := await self._value("volume", "status")) in ("0", "1"):
            muted = text == "1"

        channel, current, upcoming = await self._async_get_channel(
            radio=mode == MODE_RADIO
        )

        signal = snr = ber = None
        if text := await self._value("signal"):
            values = dict(re.findall(r"(SIG|SNR|BER):\s*(\d+)", text))
            signal, snr, ber = (
                as_int(values.get(key)) for key in ("SIG", "SNR", "BER")
            )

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
        items = as_list(data.get("channel"))
        item = items[0] if items else None
        if isinstance(item, dict) and as_text(item.get("id")):
            channel = Channel(
                id=str(item["id"]).strip(),
                name=as_text(item.get("name")),
                logo=as_text(item.get("logo")),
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
        for item in as_list(data.get("bouquets")):
            number = as_int(item.get("number")) if isinstance(item, dict) else None
            if number is not None:
                bouquets.append(
                    Bouquet(
                        number=number,
                        name=as_text(item.get("name")) or str(number),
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
        for item in as_list(data.get("channels")):
            if isinstance(item, dict) and as_text(item.get("id")):
                channels.append(
                    Channel(
                        id=str(item["id"]).strip(),
                        name=as_text(item.get("name")),
                        number=as_int(item.get("number")),
                        logo=as_text(item.get("logo")),
                        radio=radio,
                    )
                )
        return channels

    async def async_get_image(self, path: str) -> tuple[bytes, str] | None:
        """Fetch a picture, such as a channel logo, by its path on the box."""
        try:
            answer = await self._get(quote(path, safe="/"))
        except NeutrinoResponseError:
            return None
        if not answer.body or not answer.content_type.startswith("image/"):
            return None
        return answer.body, answer.content_type

    # -- commands --------------------------------------------------------

    async def async_set_standby(self, standby: bool) -> None:
        """Send the box to standby or wake it up."""
        await self._command("standby", "on" if standby else "off")

    async def async_set_volume(self, volume: int) -> None:
        """Set the volume on the box's scale of 0 to 100."""
        await self._command("volume", str(volume))

    async def async_set_mute(self, mute: bool) -> None:
        """Mute or unmute the sound."""
        await self._command("volume", "mute" if mute else "unmute")

    async def async_zap(self, channel_id: str, *, radio: bool | None = None) -> None:
        """Switch to a channel by its id.

        The box plays a channel from the list of the mode it is in, so with
        `radio` given it is switched to radio or TV first where needed.
        """
        if radio is not None:
            mode = await self._value("getmode")
            wanted = MODE_RADIO if radio else MODE_TV
            if mode in (MODE_TV, MODE_RADIO) and mode != wanted:
                await self.async_set_mode(wanted)
        await self._command("zapto", quote(channel_id, safe=""))

    async def async_zap_by_name(self, name: str) -> None:
        """Switch to a channel by its name, which the box looks up."""
        try:
            await self._command("zapto", f"name={quote(name, safe='')}")
        except NeutrinoRefusedError as err:
            # The box gives no reason. A name it does not know is the usual one.
            raise NeutrinoRefusedError(str(err), err.status, NO_SUCH_CHANNEL) from err

    async def async_set_mode(self, mode: str) -> None:
        """Switch between TV and radio."""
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
        """Show a text on the TV for `timeout` seconds, or until it is closed."""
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
