"""A stand-in for the HTTP control interface of a Neutrino box.

It answers the `/control/` requests the integration sends, in the formats a
real box uses, and keeps the state those requests change. Tests talk to it
over real HTTP on localhost. It can also be started by hand to try the
integration without a set-top box:

    python -m tests.fake_box --port 8080
"""

from __future__ import annotations

import argparse
import base64
import json
from dataclasses import dataclass, field
from urllib.parse import unquote_plus

from aiohttp import web

# A 1x1 transparent PNG, served as every channel logo.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA"
    "60e6kgAAAABJRU5ErkJggg=="
)


@dataclass
class FakeChannel:
    """One channel of the fake box."""

    id: str
    name: str
    number: int
    radio: bool = False

    @property
    def logo(self) -> str:
        return f"/share/tuxbox/neutrino/icons/logo/{self.id[-11:]}.png"


@dataclass
class FakeEvent:
    """One programme guide entry."""

    title: str
    subtitle: str = ""
    description: str = ""
    start: str = "20:15"
    duration_min: int = 90
    elapsed_min: int = 30


def default_bouquets() -> dict[int, tuple[str, list[FakeChannel]]]:
    return {
        1: (
            "Favourites",
            [
                FakeChannel("b45403fb0001283d", "Das Erste HD", 1),
                FakeChannel("b24403f300012b66", "ZDF HD", 2),
                FakeChannel("aa0004210001ef11", "VOX HD", 3),
            ],
        ),
        2: (
            "News",
            [
                FakeChannel("ad70040f00012887", "tagesschau24 HD", 4),
                FakeChannel("b24403f300012b66", "ZDF HD", 5),
            ],
        ),
        3: (
            "Radio",
            [
                FakeChannel("9d2a044d00016e3c", "Bayern 3", 1, radio=True),
                FakeChannel("9d2a044d00016e42", "BR24", 2, radio=True),
            ],
        ),
    }


@dataclass
class FakeBox:
    """State and request handling of the fake box."""

    username: str | None = None
    password: str | None = None
    # Older boxes put \' into their JSON and a comma after the last item of
    # a list, neither of which is valid JSON.
    legacy_json: bool = False
    # Boxes without /control/boxinfo answer 501 for it.
    has_boxinfo: bool = True
    # Numbers of the bouquets the box made itself (not the user's favourites).
    provider_bouquets: set[int] = field(default_factory=set)
    # A real box needs a moment to enter or leave standby: for this many
    # status requests after the command it still reports the old state.
    standby_lag: int = 0
    # Endpoints that answer with this text, or with this HTTP status,
    # instead of their usual answer.
    overrides: dict[str, str | int] = field(default_factory=dict)
    # Endpoints for which the box drops the connection without an answer.
    dropped: set[str] = field(default_factory=set)

    software: str = "Tuxbox-Neutrino 3.25.1"
    vendor: str = "AX"
    model: str = "HD60"
    arch: str = "HI3798MV200"
    mac: str = "00:11:22:33:44:55"

    standby: bool = False
    mode: str = "tv"
    volume: int = 40
    muted: bool = False
    recording: bool = False
    channel_id: str = "b24403f300012b66"
    current: FakeEvent | None = field(
        default_factory=lambda: FakeEvent(
            "heute journal",
            "Wetter",
            "Die Nachrichten des Tages.",
            start="21:45",
            duration_min=30,
            elapsed_min=10,
        )
    )
    next: FakeEvent | None = field(
        default_factory=lambda: FakeEvent(
            "Markus Lanz", "Talkshow", "", start="22:15", duration_min=75
        )
    )
    bouquets: dict[int, tuple[str, list[FakeChannel]]] = field(
        default_factory=default_bouquets
    )
    signal: tuple[int, int, int] = (61, 83, 0)

    requests: list[str] = field(default_factory=list)
    keys: list[str] = field(default_factory=list)
    messages: list[tuple[str, str, str]] = field(default_factory=list)
    rebooted: bool = False
    shut_down: bool = False
    _lag_left: int = 0

    # -- helpers ---------------------------------------------------------

    def channel(self, channel_id: str) -> FakeChannel | None:
        for _name, channels in self.bouquets.values():
            for channel in channels:
                if channel.id == channel_id:
                    return channel
        return None

    def requested(self, endpoint: str) -> list[str]:
        """Return the requests seen for one endpoint, with their query."""
        return [
            request for request in self.requests if request.split("?")[0] == endpoint
        ]

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/control/{endpoint}", self._control)
        app.router.add_get("/share/tuxbox/neutrino/icons/logo/{name}", self._logo)
        app.router.add_get("/{tail:.*}", self._not_found)
        return app

    # -- request handling ------------------------------------------------

    @staticmethod
    def _params(query: str) -> dict[str, str]:
        """Split a query the way the box does.

        A part without "=" is stored under its position, so `?on&cec=off`
        yields {"1": "on", "cec": "off"}.
        """
        params: dict[str, str] = {}
        for part in query.split("&"):
            if not part:
                continue
            if "=" in part:
                name, value = part.split("=", 1)
                params[unquote_plus(name)] = unquote_plus(value).strip()
            else:
                params[str(len(params) + 1)] = unquote_plus(part).strip()
        return params

    def _authorized(self, request: web.Request) -> bool:
        if self.username is None:
            return True
        header = request.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            user, _, password = (
                base64.b64decode(header[6:]).decode("utf-8").partition(":")
            )
        except ValueError:
            return False
        return user == self.username and password == self.password

    async def _not_found(self, _request: web.Request) -> web.Response:
        return web.Response(status=404, text="not found")

    async def _logo(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return self._unauthorized()
        return web.Response(body=PNG, content_type="image/png")

    @staticmethod
    def _unauthorized() -> web.Response:
        return web.Response(
            status=401,
            headers={"WWW-Authenticate": 'Basic realm="yhttpd"'},
            text="<!DOCTYPE html><html><title>Login</title></html>",
            content_type="text/html",
        )

    async def _control(self, request: web.Request) -> web.Response:
        endpoint = request.match_info["endpoint"].lower()
        query = request.query_string
        self.requests.append(f"{endpoint}?{query}" if query else endpoint)
        if not self._authorized(request):
            return self._unauthorized()
        if endpoint in self.dropped:
            if request.transport is not None:
                request.transport.close()
            return web.Response()
        if (override := self.overrides.get(endpoint)) is not None:
            if isinstance(override, int):
                return web.Response(status=override, text="error")
            return self._text(override)
        handler = getattr(self, f"_cgi_{endpoint}", None)
        if handler is None:
            return web.Response(status=501, text="not implemented")
        return handler(self._params(query))

    @staticmethod
    def _text(text: str) -> web.Response:
        return web.Response(text=text, content_type="text/plain")

    def _ok(self) -> web.Response:
        return self._text("ok")

    def _error(self) -> web.Response:
        return self._text("error")

    def _json(self, data: object) -> web.Response:
        text = json.dumps({"success": "true", "data": data}, ensure_ascii=False)
        if self.legacy_json:
            text = text.replace("'", "\\'").replace("}]", "},\n]")
        return web.Response(text=text, content_type="application/json")

    # -- endpoints -------------------------------------------------------

    def _cgi_info(self, params: dict[str, str]) -> web.Response:
        what = params.get("1")
        if what is None:
            return self._text(f"{self.software}\n")
        if what == "hwinfo":
            return self._text(
                f"{self.vendor} {self.model} ({self.arch})\nMAC:{self.mac}\n"
            )
        if what == "version":
            return self._text(
                "distro_name=Tuxbox-OS\nimage_version=4.0.35\n"
                "version=20260503115615\nmachine=hd60\n"
            )
        return self._error()

    def _cgi_boxinfo(self, _params: dict[str, str]) -> web.Response:
        if not self.has_boxinfo:
            return web.Response(status=501, text="not implemented")
        return self._text(
            f"vendor={self.vendor}\nboxname={self.model}\nboxarch={self.arch}\n"
        )

    def _cgi_standby(self, params: dict[str, str]) -> web.Response:
        what = params.get("1")
        if what in (None, "status"):
            reported = self.standby
            if self._lag_left > 0:
                self._lag_left -= 1
                reported = not reported
            return self._text("on\n" if reported else "off\n")
        if what in ("on", "off"):
            if self.standby != (what == "on"):
                self.standby = what == "on"
                self._lag_left = self.standby_lag
            return self._ok()
        return self._error()

    def _cgi_getmode(self, _params: dict[str, str]) -> web.Response:
        return self._text(f"{self.mode}\n")

    def _cgi_setmode(self, params: dict[str, str]) -> web.Response:
        what = params.get("1")
        if what == "status":
            return self._text("on\n" if self.recording else "off\n")
        if what in ("tv", "radio"):
            self.mode = what
            return self._ok()
        return self._error()

    def _cgi_volume(self, params: dict[str, str]) -> web.Response:
        what = params.get("1")
        if what is None:
            return self._text(str(self.volume))
        if what == "status":
            return self._text("1" if self.muted else "0")
        if what == "mute":
            self.muted = True
            return self._ok()
        if what == "unmute":
            self.muted = False
            return self._ok()
        if what.isdigit():
            self.volume = int(what)
            return self._ok()
        return self._error()

    def _cgi_zapto(self, params: dict[str, str]) -> web.Response:
        if name := params.get("name"):
            for _bouquet, channels in self.bouquets.values():
                for channel in channels:
                    if channel.name == name:
                        self.channel_id = channel.id
                        return self._ok()
            return self._error()
        what = params.get("1")
        if what is None:
            return self._text(f"{self.channel_id}\n")
        channel = self.channel(what)
        if channel is None:
            return self._ok()  # a real box answers ok for unknown ids too
        self.channel_id = channel.id
        return self._ok()

    def _event(self, event: FakeEvent, *, current: bool) -> dict[str, str]:
        data = {
            "eventid": "297519058689045233",
            "description": event.title,
            "info1": event.subtitle,
            "info2": event.description,
            "startTime": event.start,
            "timeTotal": str(event.duration_min),
        }
        if current:
            data["timeElapsed"] = str(event.elapsed_min)
            data["percentage"] = str(
                100 * event.elapsed_min // max(event.duration_min, 1)
            )
        return data

    def _channel_item(self, channel: FakeChannel) -> dict[str, object]:
        return {
            "number": str(channel.number),
            "id": channel.id,
            "short_id": channel.id[-11:],
            "epg_id": channel.id,
            "short_epg_id": channel.id[-11:],
            "name": channel.name,
            "logo": channel.logo,
        }

    def _cgi_getchannel(self, params: dict[str, str]) -> web.Response:
        channel = self.channel(self.channel_id)
        if channel is None:
            return self._text('{"success": "false"}')
        item = self._channel_item(channel)
        del item["number"]
        item["isActiveChannel"] = "true"
        if params.get("epg"):
            if self.current is not None:
                item["firstEPG"] = self._event(self.current, current=True)
            if self.current is not None and self.next is not None:
                item["secondEPG"] = self._event(self.next, current=False)
        return self._json({"channel": [item]})

    def _wants_radio(self, params: dict[str, str]) -> bool:
        mode = params.get("mode", self.mode).lower()
        return mode == "radio"

    def _cgi_getbouquets(self, params: dict[str, str]) -> web.Response:
        radio = self._wants_radio(params)
        user_only = params.get("fav") == "true"
        bouquets = [
            {"number": str(number), "name": name}
            for number, (name, channels) in self.bouquets.items()
            if any(channel.radio == radio for channel in channels)
            and not (user_only and number in self.provider_bouquets)
        ]
        return self._json({"bouquets": bouquets})

    def _cgi_getbouquet(self, params: dict[str, str]) -> web.Response:
        radio = self._wants_radio(params)
        number = int(params.get("bouquet", "0") or 0)
        channels: list[dict[str, object]] = []
        for bouquet_number, (_name, bouquet_channels) in self.bouquets.items():
            if number and bouquet_number != number:
                continue
            for channel in bouquet_channels:
                if channel.radio == radio:
                    item = self._channel_item(channel)
                    item["bouquetnr"] = str(bouquet_number - 1)
                    channels.append(item)
        return self._json({"channels": channels})

    def _cgi_signal(self, _params: dict[str, str]) -> web.Response:
        sig, snr, ber = self.signal
        return self._text(f"SIG: {sig:3d}\nSNR: {snr:3d}\nBER: {ber:3d}\n")

    def _cgi_rcem(self, params: dict[str, str]) -> web.Response:
        key = params.get("1", "")
        if not key.startswith("KEY_") or key == "KEY_UNKNOWN":
            return self._error()
        self.keys.append(key)
        return self._ok()

    def _cgi_message(self, params: dict[str, str]) -> web.Response:
        for kind in ("popup", "nmsg"):
            if params.get(kind):
                self.messages.append((kind, params[kind], params.get("timeout", "")))
                return self._ok()
        return self._error()

    def _cgi_reboot(self, _params: dict[str, str]) -> web.Response:
        self.rebooted = True
        return self._ok()

    def _cgi_shutdown(self, _params: dict[str, str]) -> web.Response:
        self.shut_down = True
        return self._ok()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--username")
    parser.add_argument("--password")
    parser.add_argument("--model", default="HD60")
    parser.add_argument("--mac", default="00:11:22:33:44:55")
    args = parser.parse_args()
    box = FakeBox(
        username=args.username,
        password=args.password,
        model=args.model,
        mac=args.mac,
    )
    web.run_app(box.app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
