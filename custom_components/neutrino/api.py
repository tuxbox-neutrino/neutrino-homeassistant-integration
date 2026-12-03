"""Client for the HTTP interface of a Neutrino box.

Current Neutrino versions offer /api/v1, which is used where a box has it.
A box with older software is asked over /control/, the interface before it.

The module needs aiohttp only, so it can be used and tested without Home
Assistant.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import aiohttp

from .control import ControlClient
from .coreapi import CoreApiClient, EventHandler, announces_channel
from .link import DEFAULT_PORT, Link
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
)

__all__ = [
    "DEFAULT_PORT",
    "MODE_RADIO",
    "MODE_TV",
    "NO_SUCH_CHANNEL",
    "Bouquet",
    "Channel",
    "DeviceInfo",
    "Event",
    "NeutrinoAuthError",
    "NeutrinoBusyError",
    "NeutrinoClient",
    "NeutrinoConnectionError",
    "NeutrinoError",
    "NeutrinoHostError",
    "NeutrinoPasswordChangeError",
    "NeutrinoRefusedError",
    "NeutrinoResponseError",
    "State",
    "announces_channel",
]

API_V1 = "v1"
API_CONTROL = "control"

type _Backend = ControlClient | CoreApiClient


class NeutrinoClient:
    """Talks to one box over the interface it offers."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int = DEFAULT_PORT,
        *,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        self._link = Link(session, host, port)
        self.host = host
        self.port = port
        self.base_url = self._link.base_url
        self._control = ControlClient(self._link, username, password)
        self._core = CoreApiClient(self._link, username, password)
        self._backend: _Backend | None = None
        # The interface the box was last seen with.
        self._seen: _Backend | None = None

    @property
    def api(self) -> str | None:
        """Return the interface the box is asked over, None while unknown."""
        if self._backend is None:
            return None
        return API_V1 if self._backend is self._core else API_CONTROL

    @property
    def login_needed(self) -> bool:
        """Return whether the box wants a login for commands that is not known.

        Reading works without one then, from the home network of the box.
        """
        return self._backend is not None and self._backend.login_needed

    @property
    def pushes(self) -> bool:
        """Return whether the box tells what changes without being asked."""
        return self._backend is not None and self._backend.pushes

    @property
    def may_push(self) -> bool:
        """Return whether the box may tell what changes, once it answers.

        Other than `pushes`, this is known while the box is away: False for
        one that was last seen with older software.
        """
        return self._seen is None or self._seen.pushes

    async def _async_backend(self) -> _Backend:
        if self._backend is None:
            offered = await self._core.async_probe()
            self._backend = self._core if offered else self._control
        return self._backend

    async def _ask[T](self, call: Callable[[_Backend], Awaitable[T]]) -> T:
        """Ask the box over its interface, which is looked up where unknown.

        It is unknown again after the box did not answer, or not the way
        the interface does: a box may come back with other software, such
        as another boot slot, and something else may have its address.
        """
        backend = await self._async_backend()
        try:
            answer = await call(backend)
        except NeutrinoError as err:
            if isinstance(err, NeutrinoConnectionError) or err.foreign:
                self._backend = None
            raise
        if answer is not None:
            # A command the address took, or a picture that is not there,
            # does not tell what answers.
            self._seen = backend
        return answer

    async def _run[T](self, call: Callable[[_Backend], Awaitable[T]]) -> T:
        """Ask the box over the interface it offers.

        Where the answer is not one of the interface the box had when it
        was looked at last, it is asked once more over the one it has now.
        """
        known = self._backend is not None
        try:
            return await self._ask(call)
        except NeutrinoError as err:
            if not known or not err.foreign:
                raise
        return await self._ask(call)

    async def async_listen(
        self,
        on_event: EventHandler,
        on_open: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Hand over what the box tells about changes, until its stream ends.

        `on_open` is called once the stream is open, see CoreApiClient.
        Returns at once for a box that tells nothing by itself.
        """
        backend = await self._async_backend()
        if isinstance(backend, CoreApiClient):
            await backend.async_listen(on_event, on_open)

    async def async_check_login(self) -> None:
        """Make sure the login still stands, where the box keeps a session."""
        await self._run(lambda box: box.async_check_login())

    async def async_close(self) -> None:
        """Sign out of a box that keeps a session, and ask nothing any more."""
        await self._control.async_close()
        await self._core.async_close()

    # -- reading ---------------------------------------------------------

    async def async_get_device_info(self) -> DeviceInfo:
        """Read vendor, model, MAC address and software of the box."""
        return await self._run(lambda box: box.async_get_device_info())

    async def async_get_state(self) -> State:
        """Read what the box is doing right now."""
        return await self._run(lambda box: box.async_get_state())

    async def async_get_bouquets(
        self, *, radio: bool = False, user_only: bool = False
    ) -> list[Bouquet]:
        """List the bouquets that hold TV (or radio) channels."""
        return await self._run(
            lambda box: box.async_get_bouquets(radio=radio, user_only=user_only)
        )

    async def async_get_channels(
        self, bouquet: int, *, radio: bool = False
    ) -> list[Channel]:
        """List the TV (or radio) channels of one bouquet."""
        return await self._run(
            lambda box: box.async_get_channels(int(bouquet), radio=radio)
        )

    async def async_get_image(self, path: str | None) -> tuple[bytes, str] | None:
        """Fetch a picture, such as a channel logo, by its path on the box."""
        if not path or not path.startswith("/") or path.startswith("//"):
            return None
        return await self._run(lambda box: box.async_get_image(path))

    # -- commands --------------------------------------------------------

    async def async_set_standby(self, standby: bool) -> None:
        """Send the box to standby or wake it up."""
        await self._run(lambda box: box.async_set_standby(standby))

    async def async_set_volume(self, volume: int) -> None:
        """Set the volume on the box's scale of 0 to 100."""
        level = max(0, min(100, int(volume)))
        await self._run(lambda box: box.async_set_volume(level))

    async def async_set_mute(self, mute: bool) -> None:
        """Mute or unmute the sound."""
        await self._run(lambda box: box.async_set_mute(mute))

    async def async_zap(self, channel_id: str, *, radio: bool | None = None) -> None:
        """Switch to a channel by its id.

        `radio` tells whether it is a radio channel, where that is known.
        """
        await self._run(lambda box: box.async_zap(channel_id, radio=radio))

    async def async_zap_by_name(self, name: str) -> None:
        """Switch to a channel by its name."""
        await self._run(lambda box: box.async_zap_by_name(name))

    async def async_set_mode(self, mode: str) -> None:
        """Switch between TV and radio."""
        if mode not in (MODE_TV, MODE_RADIO):
            raise ValueError(f"Unknown mode: {mode}")
        await self._run(lambda box: box.async_set_mode(mode))

    async def async_send_key(self, key: str) -> None:
        """Press a key of the remote control, such as KEY_OK."""
        await self._run(lambda box: box.async_send_key(key))

    async def async_send_message(
        self,
        message: str,
        *,
        timeout: int | None = None,  # noqa: ASYNC109
        confirm: bool = False,
    ) -> None:
        """Show a text on the TV.

        A popup disappears by itself; with `confirm` the message waits to be
        closed with the remote control. `timeout` is the number of seconds
        the box shows the text, not a time limit for this call.
        """
        await self._run(
            lambda box: box.async_send_message(
                message, timeout=timeout, confirm=confirm
            )
        )

    async def async_reboot(self) -> None:
        """Restart the box."""
        await self._run(lambda box: box.async_reboot())

    async def async_shutdown(self) -> None:
        """Switch the box off."""
        await self._run(lambda box: box.async_shutdown())
