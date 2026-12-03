"""A stand-in for the HTTP interface of a Neutrino box.

It answers the requests the integration sends, in the formats a real box
uses, and keeps the state those requests change: `/control/` as every box
has it, and `/api/v1` as well where `api_v1` is set, which makes it a box
with current software. Tests talk to it over real HTTP on localhost. It can
also be started by hand to try the integration without a set-top box:

    python -m tests.fake_box --port 8080 --api-v1 --username root --password ...
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote_plus

from aiohttp import web

SESSION_COOKIE = "nhttpd-session"
CSRF_HEADER = "X-CSRF-Token"
# What the box measures signal strength and noise ratio against.
FULL_SCALE = 65535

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
    overrides: dict[str, str | int | tuple[int, str]] = field(default_factory=dict)
    # Endpoints for which the box drops the connection without an answer.
    dropped: set[str] = field(default_factory=set)
    # Paths whose answers are kept back, see hold().
    held: dict[str, asyncio.Event] = field(default_factory=dict)
    held_after: dict[str, asyncio.Event] = field(default_factory=dict)
    waiting: int = 0
    # Paths of /api/v1 for which something in front of the box puts an
    # answer of its own in place of the one of the box, which has done what
    # it was asked for: HTTP status, text and content type.
    replaced: dict[str, tuple[int, str, str]] = field(default_factory=dict)
    # Something else has the address: it answers every path with this HTTP
    # status, a page for 200, a way to its sign-in page for 302.
    stranger: int | None = None

    # A box with current software: it offers /api/v1 beside /control/.
    api_v1: bool = False
    # /api/v1 lets the home network read without a sign-in.
    lan_read: bool = True
    # The box still opens to the first password it made up for itself.
    first_password: bool = False
    # How many sign-ins the box puts off with "too many attempts".
    busy_logins: int = 0
    # The box does not go by the name it is asked under.
    host_refused: bool = False
    # Ids of the channels the box has a picture for; None means all.
    logo_ids: set[str] | None = None
    # Numbers of the bouquets the box leaves out of its own lists.
    hidden_bouquets: set[int] = field(default_factory=set)
    # The box keeps a shift of what it is showing, which is no recording.
    timeshift: bool = False
    # The network interfaces the box lists, where they are not the usual two.
    interfaces: list[dict[str, object]] | None = None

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
    # Paths asked for that the box does not have.
    unknown_paths: list[str] = field(default_factory=list)
    login_attempts: int = 0
    # How often the box was handed a password, over either interface.
    passwords_seen: int = 0
    sessions: dict[str, str] = field(default_factory=dict)
    keys: list[str] = field(default_factory=list)
    messages: list[tuple[str, str, str]] = field(default_factory=list)
    rebooted: bool = False
    shut_down: bool = False
    _lag_left: int = 0
    _streams: list[asyncio.Queue[bytes | None]] = field(default_factory=list)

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

    def state_reads(self) -> int:
        """Return how often the box was asked whether it is in standby."""
        return len(self.requested("standby")) + len(
            self.requested("GET /system/standby")
        )

    def emit(self, name: str, *, channel_id: str = "0", value: int = 0) -> None:
        """Announce a change on the event streams that are open.

        The box does so by itself for what it is told over /api/v1. A test
        that changes the state of the box by hand calls this as well.
        """
        data = json.dumps({"channel_id": channel_id, "value": value, "text": ""})
        for stream in self._streams:
            stream.put_nowait(f"event: {name}\ndata: {data}\n\n".encode())

    @property
    def listeners(self) -> int:
        """Return how many event streams are open."""
        return len(self._streams)

    def hold(self, path: str, *, after: bool = False) -> asyncio.Event:
        """Keep the answers to a path back until the event is set.

        The path is one of /api/v1 without that part, or one of the older
        interface in full, such as /control/standby. With `after`, for
        /api/v1 only, the box has done what it was asked for by then, and
        only its answer is on its way. `waiting` tells how many requests
        are kept back at the moment.
        """
        gate = (self.held_after if after else self.held)[path] = asyncio.Event()
        return gate

    def close_streams(self) -> None:
        """End the event streams, as the box does when a session ends."""
        for stream in self._streams:
            stream.put_nowait(None)

    def end_sessions(self) -> None:
        """End every session, as the box does when its password changes."""
        self.sessions.clear()
        self.close_streams()

    def app(self) -> web.Application:
        @web.middleware
        async def stranger(
            request: web.Request,
            handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
        ) -> web.StreamResponse:
            if self.stranger is None:
                return await handler(request)
            self.unknown_paths.append(request.path)
            if "Authorization" in request.headers or request.path.endswith("/login"):
                self.passwords_seen += 1
            if self.stranger == 302:
                return web.Response(status=302, headers={"Location": "/sign-in"})
            return web.Response(
                status=self.stranger,
                text="<!DOCTYPE html><html><title>Router</title></html>",
                content_type="text/html",
            )

        app = web.Application(middlewares=[stranger])
        app.router.add_get("/control/{endpoint}", self._control)
        app.router.add_route("*", "/api/v1/{path:.*}", self._v1)
        app.router.add_get("/share/tuxbox/neutrino/icons/logo/{name}", self._logo)
        app.router.add_get("/{tail:.*}", self._not_found)

        async def end_streams(_app: web.Application) -> None:
            # A server waits for its open connections before it is gone.
            self.close_streams()
            for gate in (*self.held.values(), *self.held_after.values()):
                gate.set()

        app.on_shutdown.append(end_streams)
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

    async def _not_found(self, request: web.Request) -> web.Response:
        self.unknown_paths.append(request.path)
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
        if "Authorization" in request.headers:
            self.passwords_seen += 1
        if (gate := self.held.get(f"/control/{endpoint}")) is not None:
            self.waiting += 1
            try:
                await gate.wait()
            finally:
                self.waiting -= 1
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
            return self._text("on\n" if self._reported_standby() else "off\n")
        if what in ("on", "off"):
            self._set_standby(what == "on")
            return self._ok()
        return self._error()

    def _reported_standby(self) -> bool:
        reported = self.standby
        if self._lag_left > 0:
            self._lag_left -= 1
            reported = not reported
        return reported

    def _set_standby(self, standby: bool) -> None:
        if self.standby != standby:
            self.standby = standby
            self._lag_left = self.standby_lag
            self.emit("standby", value=int(standby))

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

    # -- /api/v1 ---------------------------------------------------------

    @staticmethod
    def _problem(status: int, code: str, detail: str = "") -> web.Response:
        """Refuse a request the way /api/v1 does."""
        body = {"type": f"/errors/{code}", "title": "", "status": status}
        return web.Response(
            status=status,
            text=json.dumps({**body, "detail": detail}),
            content_type="application/problem+json",
        )

    @staticmethod
    def _answer(data: object) -> web.Response:
        return web.Response(text=json.dumps(data), content_type="application/json")

    @staticmethod
    def _taken() -> web.Response:
        """Answer a command: taken, and carried out a moment later."""
        return web.Response(status=202)

    def _session_of(self, request: web.Request) -> str | None:
        """Return the session a request carries, None if it holds none."""
        token = request.cookies.get(SESSION_COOKIE)
        return token if token in self.sessions else None

    def _session_state(self, token: str | None) -> dict[str, object]:
        level = "system" if token else "read" if self.lan_read else "public"
        return {
            "authenticated": token is not None,
            "level": level,
            "user": self.username if token else "",
            "csrf": self.sessions[token] if token else "",
            "csrf_header": CSRF_HEADER,
            "expires_in": 3600 if token else 0,
            "password_change_required": bool(token) and self.first_password,
            "language": "en",
        }

    async def _v1(self, request: web.Request) -> web.StreamResponse:
        if not self.api_v1:
            return await self._not_found(request)
        path = "/" + request.match_info["path"]
        query = request.query_string
        line = f"{request.method} {path}"
        self.requests.append(f"{line}?{query}" if query else line)
        if (gate := self.held.get(path)) is not None:
            self.waiting += 1
            try:
                await gate.wait()
            finally:
                self.waiting -= 1
        if self.host_refused:
            return self._problem(400, "no-authority")
        if path in self.dropped:
            if request.transport is not None:
                request.transport.close()
            return web.Response()
        if (override := self.overrides.get(path)) is not None:
            if isinstance(override, int):
                return self._problem(override, "internal-error")
            if isinstance(override, tuple):
                return self._problem(*override)
            return self._answer(json.loads(override))

        route = self._v1_route(request.method, path)
        if route is None:
            return self._problem(404, "no-such-route")
        needed, handler = route
        token = self._session_of(request)
        if needed != "public":
            if token and self.first_password and path != "/logout":
                return self._problem(403, "password-change-required")
            if needed == "read" and not (token or self.lan_read):
                return self._problem(403, "not-permitted")
            if needed in ("write", "system") and (
                token is None
                or request.headers.get(CSRF_HEADER) != self.sessions[token]
            ):
                return self._problem(403, "not-permitted")

        body: dict[str, Any] = {}
        if request.can_read_body:
            try:
                body = await request.json()
            except ValueError:
                return self._problem(400, "bad-json")
            if not isinstance(body, dict):
                return self._problem(400, "bad-json")
        result = handler(request, body)
        if (gate := self.held_after.get(path)) is not None:
            self.waiting += 1
            try:
                await gate.wait()
            finally:
                self.waiting -= 1
        if (other := self.replaced.get(path)) is not None:
            if asyncio.iscoroutine(result):
                result.close()
            return web.Response(status=other[0], text=other[1], content_type=other[2])
        return await result if asyncio.iscoroutine(result) else result

    def _v1_route(
        self, method: str, path: str
    ) -> (
        tuple[
            str,
            Callable[
                [web.Request, dict[str, Any]],
                web.StreamResponse | Awaitable[web.StreamResponse],
            ],
        ]
        | None
    ):
        routes = {
            ("GET", "/session"): ("public", self._v1_session),
            ("POST", "/login"): ("public", self._v1_login),
            ("POST", "/logout"): ("write", self._v1_logout),
            ("GET", "/system/info"): ("read", self._v1_info),
            ("GET", "/network/interfaces"): ("read", self._v1_interfaces),
            ("GET", "/system/standby"): ("read", self._v1_get_standby),
            ("POST", "/system/standby"): ("system", self._v1_set_standby),
            ("POST", "/system/reboot"): ("system", self._v1_reboot),
            ("POST", "/system/shutdown"): ("system", self._v1_shutdown),
            ("GET", "/osd/volume"): ("read", self._v1_get_volume),
            ("PUT", "/osd/volume"): ("write", self._v1_set_volume),
            ("PUT", "/osd/mute"): ("write", self._v1_set_mute),
            ("POST", "/osd/remote/key"): ("write", self._v1_key),
            ("POST", "/osd/message"): ("write", self._v1_message),
            ("GET", "/channels/current"): ("read", self._v1_current),
            ("GET", "/channels"): ("read", self._v1_channels),
            ("GET", "/channels/logos"): ("read", self._v1_logos),
            ("GET", "/bouquets"): ("read", self._v1_bouquets),
            ("GET", "/epg"): ("read", self._v1_epg),
            ("GET", "/epg/event"): ("read", self._v1_epg_event),
            ("GET", "/tuner/signal"): ("read", self._v1_signal),
            ("GET", "/recordings"): ("read", self._v1_recordings),
            ("POST", "/zap"): ("write", self._v1_zap),
            ("POST", "/mode"): ("write", self._v1_mode),
            ("GET", "/events"): ("read", self._v1_events),
        }
        if method == "GET" and path.startswith("/channels/") and path.endswith("/logo"):
            return "read", self._v1_logo
        return routes.get((method, path))

    @staticmethod
    def _only(body: dict[str, Any], *names: str) -> bool:
        """Return whether a body names nothing the route does not declare."""
        return all(name in names for name in body)

    def _v1_session(self, request: web.Request, _body: dict) -> web.Response:
        return self._answer(self._session_state(self._session_of(request)))

    def _v1_login(self, _request: web.Request, body: dict) -> web.Response:
        self.login_attempts += 1
        self.passwords_seen += 1
        if self.busy_logins > 0:
            self.busy_logins -= 1
            response = self._problem(429, "too-many-attempts")
            response.headers["Retry-After"] = "7"
            return response
        if (
            self.username is None
            or body.get("user") != self.username
            or body.get("password") != self.password
        ):
            return self._problem(401, "not-permitted")
        token = secrets.token_hex(16)
        self.sessions[token] = secrets.token_hex(16)
        response = self._answer(self._session_state(token))
        response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="Lax")
        return response

    def _v1_logout(self, request: web.Request, _body: dict) -> web.Response:
        self.sessions.pop(request.cookies.get(SESSION_COOKIE, ""), None)
        return web.Response(status=204)

    def _v1_info(self, _request: web.Request, _body: dict) -> web.Response:
        return self._answer(
            {
                "vendor": self.vendor,
                "model": self.model,
                "chipset": self.arch,
                "image_version": "4.0.35",
                "kernel": "5.15.0",
                "hostname": "box",
                "uptime": 1234,
                "api": {"major": 1, "minor": 0},
                "os": "Tuxbox-OS",
                "machine": "armv7l",
                "neutrino_version": self.software,
                "neutrino_git": "",
            }
        )

    def _v1_interfaces(self, _request: web.Request, _body: dict) -> web.Response:
        usual = [
            {"name": "eth0", "ipv4": "192.0.2.10", "mac": self.mac, "up": True},
            {"name": "wlan0", "ipv4": "", "mac": "02:00:00:00:00:01", "up": False},
        ]
        return self._answer({"items": self.interfaces or usual})

    def _v1_get_standby(self, _request: web.Request, _body: dict) -> web.Response:
        return self._answer({"on": self._reported_standby()})

    def _v1_set_standby(self, _request: web.Request, body: dict) -> web.Response:
        if not self._only(body, "on") or not isinstance(body.get("on"), bool):
            return self._problem(400, "missing-parameter")
        self._set_standby(body["on"])
        return self._taken()

    def _v1_reboot(self, _request: web.Request, _body: dict) -> web.Response:
        self.rebooted = True
        return self._taken()

    def _v1_shutdown(self, _request: web.Request, _body: dict) -> web.Response:
        self.shut_down = True
        return self._taken()

    def _v1_get_volume(self, _request: web.Request, _body: dict) -> web.Response:
        return self._answer({"percent": self.volume, "muted": self.muted})

    def _v1_set_volume(self, _request: web.Request, body: dict) -> web.Response:
        percent = body.get("percent")
        if not self._only(body, "percent") or type(percent) is not int:
            return self._problem(400, "missing-parameter")
        if not 0 <= percent <= 100:
            return self._problem(400, "out-of-range")
        self.volume = percent
        if percent > 0:
            self.muted = False
        self.emit("volume", value=percent)
        return self._taken()

    def _v1_set_mute(self, _request: web.Request, body: dict) -> web.Response:
        if not self._only(body, "on") or not isinstance(body.get("on"), bool):
            return self._problem(400, "missing-parameter")
        self.muted = body["on"]
        self.emit("mute", value=int(self.muted))
        return self._taken()

    def _v1_key(self, _request: web.Request, body: dict) -> web.Response:
        name = body.get("name")
        if not self._only(body, "name") or not isinstance(name, str):
            return self._problem(400, "missing-parameter")
        if not name.startswith("KEY_") or name == "KEY_UNKNOWN":
            return self._problem(400, "no-such-key")
        self.keys.append(name)
        return self._taken()

    def _v1_message(self, _request: web.Request, body: dict) -> web.Response:
        text = body.get("text")
        kind = body.get("kind", "hint")
        if not self._only(body, "text", "kind") or not isinstance(text, str):
            return self._problem(400, "missing-parameter")
        if not text or len(text.encode()) > 4096 or kind not in ("hint", "box"):
            return self._problem(400, "bad-string")
        # Filed under the names /control/ has for the two kinds.
        self.messages.append(("nmsg" if kind == "box" else "popup", text, ""))
        return self._taken()

    def _v1_item(self, channel: FakeChannel) -> dict[str, object]:
        return {
            "id": channel.id,
            "epg_id": channel.id,
            "number": channel.number,
            "name": channel.name,
            "url": "",
            "kind": "radio" if channel.radio else "tv",
            "scrambled": False,
            "locked": False,
        }

    def _v1_current(self, _request: web.Request, _body: dict) -> web.Response:
        channel = self.channel(self.channel_id)
        if self.standby or self.mode not in ("tv", "radio") or channel is None:
            # In standby, or showing something else, such as a recording.
            return self._problem(404, "no-running-channel")
        return self._answer({**self._v1_item(channel), "streams_known": True})

    def _v1_listed(self, radio: bool, bouquet: int | None) -> list[FakeChannel]:
        """Return the channels of a bouquet, or of the whole list."""
        channels: dict[str, FakeChannel] = {}
        for number, (_name, bouquet_channels) in self.bouquets.items():
            if bouquet is not None and number != bouquet:
                continue
            for channel in bouquet_channels:
                if channel.radio == radio:
                    channels.setdefault(channel.id, channel)
        return list(channels.values())

    def _v1_channels(self, request: web.Request, _body: dict) -> web.Response:
        query = request.query
        if not all(
            name in ("mode", "bouquet", "cursor", "limit") for name in query
        ) or query.get("mode", "tv") not in ("tv", "radio"):
            return self._problem(400, "no-such-parameter")
        bouquet = int(query["bouquet"]) if "bouquet" in query else None
        if bouquet is not None and bouquet not in self.bouquets:
            return self._problem(404, "no-such-bouquet")
        channels = self._v1_listed(query.get("mode", "tv") == "radio", bouquet)
        limit = int(query.get("limit", "100"))
        if not 1 <= limit <= 500:
            return self._problem(400, "out-of-range")
        if cursor := query.get("cursor"):
            ids = [channel.id for channel in channels]
            if cursor not in ids:
                return self._problem(400, "bad-cursor")
            channels = channels[ids.index(cursor) + 1 :]
        answer: dict[str, object] = {
            "items": [self._v1_item(channel) for channel in channels[:limit]]
        }
        if len(channels) > limit:
            answer["next_cursor"] = channels[limit - 1].id
        return self._answer(answer)

    def _has_logo(self, channel_id: str) -> bool:
        return self.logo_ids is None or channel_id in self.logo_ids

    def _v1_logos(self, request: web.Request, _body: dict) -> web.Response:
        radio = request.query.get("mode", "tv") == "radio"
        look = request.query.get("files") == "true"
        return self._answer(
            {
                "items": [
                    {
                        "id": channel.id,
                        "short_id": channel.id[-11:],
                        "name": channel.name,
                        "path": (
                            channel.logo if look and self._has_logo(channel.id) else ""
                        ),
                        "resolved": "",
                    }
                    for channel in self._v1_listed(radio, None)
                ]
            }
        )

    def _v1_logo(self, request: web.Request, _body: dict) -> web.Response:
        channel_id = request.match_info["path"].split("/")[1]
        if self.channel(channel_id) is None or not self._has_logo(channel_id):
            return self._problem(404, "no-such-logo")
        return web.Response(body=PNG, content_type="image/png")

    def _v1_bouquets(self, _request: web.Request, _body: dict) -> web.Response:
        items = []
        for number, (name, channels) in self.bouquets.items():
            user = number not in self.provider_bouquets
            items.append(
                {
                    "id": number,
                    "name": name,
                    "hidden": number in self.hidden_bouquets,
                    "locked": False,
                    "user_bouquet": user,
                    "origin": "user" if user else "provider",
                    "editable": True,
                    "tv_count": sum(not channel.radio for channel in channels),
                    "radio_count": sum(channel.radio for channel in channels),
                }
            )
        return self._answer({"items": items})

    def _v1_guide(self) -> list[dict[str, object]]:
        """Return the guide of the running channel with its moments.

        The running programme began `elapsed_min` ago, at a full minute.
        """
        if self.current is None:
            return []
        start = (int(time.time()) - self.current.elapsed_min * 60) // 60 * 60
        items = []
        for number, event in enumerate((self.current, self.next), start=1):
            if event is None:
                break
            items.append(
                {
                    "id": f"{self.channel_id}{number:04x}",
                    "channel_id": self.channel_id,
                    "title": event.title,
                    "description": event.subtitle,
                    "start": start,
                    "duration": event.duration_min * 60,
                }
            )
            start += event.duration_min * 60
        return items

    def _v1_epg(self, request: web.Request, _body: dict) -> web.Response:
        query = request.query
        try:
            opens, closes = int(query["from"]), int(query["to"])
        except (KeyError, ValueError):
            return self._problem(400, "missing-parameter")
        if closes <= opens:
            return self._problem(400, "empty-window")
        items = []
        if query.get("channel") == self.channel_id:
            items = [
                item
                for item in self._v1_guide()
                if item["start"] < closes and item["start"] + item["duration"] > opens
            ]
        return self._answer({"items": items})

    def _v1_epg_event(self, request: web.Request, _body: dict) -> web.Response:
        events = (self.current, self.next)
        for item, event in zip(self._v1_guide(), events, strict=False):
            if (
                event is not None
                and request.query.get("id") == item["id"]
                and request.query.get("start") == str(item["start"])
            ):
                return self._answer(
                    {**item, "long_description": event.description, "rating": 0}
                )
        return self._problem(404, "no-such-event")

    def _v1_signal(self, _request: web.Request, _body: dict) -> web.Response:
        if self.standby:
            return self._problem(409, "no-tuner")
        sig, snr, ber = self.signal
        return self._answer(
            {
                "adapter": 0,
                "number": 0,
                "strength": round(sig * FULL_SCALE / 100),
                "snr": round(snr * FULL_SCALE / 100),
                "full_scale": FULL_SCALE,
                "bit_error_rate": ber,
                "locked": True,
            }
        )

    def _v1_recordings(self, _request: web.Request, _body: dict) -> web.Response:
        items = [
            {
                "id": number,
                "channel_id": self.channel_id,
                "title": "",
                "start": 0,
                "path": "/media/hdd/movie/file.ts",
                "timeshift": shift,
                "started_by": "immediate",
            }
            for number, (running, shift) in enumerate(
                ((self.recording, False), (self.timeshift, True)), start=1
            )
            if running
        ]
        return self._answer({"items": items})

    def _v1_wake(self, body: dict) -> web.Response | None:
        """Wake the box for a command, or refuse the command in standby."""
        if self.standby:
            if body.get("wake") is not True:
                return self._problem(409, "box-in-standby")
            self._set_standby(False)
        return None

    def _v1_zap(self, _request: web.Request, body: dict) -> web.Response:
        if not self._only(body, "channel_id", "wake", "stop_playback"):
            return self._problem(400, "no-such-parameter")
        channel = self.channel(str(body.get("channel_id")))
        if channel is None:
            return self._problem(404, "no-such-channel")
        if (refusal := self._v1_wake(body)) is not None:
            return refusal
        self.channel_id = channel.id
        self.mode = "radio" if channel.radio else "tv"
        self.emit("zap", channel_id=channel.id)
        return self._taken()

    def _v1_mode(self, _request: web.Request, body: dict) -> web.Response:
        if not self._only(body, "mode", "wake") or body.get("mode") not in (
            "tv",
            "radio",
        ):
            return self._problem(400, "missing-parameter")
        if (refusal := self._v1_wake(body)) is not None:
            return refusal
        self.mode = body["mode"]
        self.emit("mode")
        return self._taken()

    async def _v1_events(self, request: web.Request, _body: dict) -> web.StreamResponse:
        response = web.StreamResponse(
            headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"}
        )
        await response.prepare(request)
        await response.write(b"retry: 10000\n\n:\n\n")
        stream: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._streams.append(stream)
        try:
            while (frame := await stream.get()) is not None:
                await response.write(frame)
        except ConnectionError:
            # The listener went away without a word.
            pass
        finally:
            self._streams.remove(stream)
        return response


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--username")
    parser.add_argument("--password")
    parser.add_argument("--model", default="HD60")
    parser.add_argument("--mac", default="00:11:22:33:44:55")
    parser.add_argument(
        "--api-v1",
        action="store_true",
        help="be a box with current software, which offers /api/v1 as well",
    )
    args = parser.parse_args()
    box = FakeBox(
        username=args.username,
        password=args.password,
        model=args.model,
        mac=args.mac,
        api_v1=args.api_v1,
    )
    if args.api_v1:
        box.software = "2026.12.72"
    web.run_app(box.app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
