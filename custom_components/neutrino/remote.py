"""The remote control of a box: any key, pressed from Home Assistant."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    DEFAULT_NUM_REPEATS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NeutrinoError, NeutrinoRefusedError
from .const import DOMAIN
from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator
from .entity import NeutrinoEntity

PARALLEL_UPDATES = 0

KEY_PREFIX = "KEY_"


def key_name(command: str) -> str:
    """Return the name the box knows a key by.

    "KEY_VOLUMEUP" is taken as it is; "ok", "Volume Up" or "page-down" are
    turned into KEY_OK, KEY_VOLUMEUP and KEY_PAGEDOWN.
    """
    name = command.strip().upper()
    if name.startswith(KEY_PREFIX):
        return name
    for separator in " -_":
        name = name.replace(separator, "")
    return f"{KEY_PREFIX}{name}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeutrinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the remote control of a box."""
    async_add_entities([NeutrinoRemote(entry.runtime_data)])


class NeutrinoRemote(NeutrinoEntity, RemoteEntity):
    """Presses keys of the remote control on a box."""

    _attr_name = None

    def __init__(self, coordinator: NeutrinoCoordinator) -> None:
        super().__init__(coordinator, "remote")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        return not data.state.standby if data is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Wake the box from standby."""
        await self.coordinator.async_set_standby(False)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send the box to standby."""
        await self.coordinator.async_set_standby(True)

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Press keys one after the other."""
        keys = [key_name(name) for name in command]
        repeats = kwargs.get(ATTR_NUM_REPEATS, DEFAULT_NUM_REPEATS)
        delay = kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)
        client = self.coordinator.client
        first = True
        try:
            for _ in range(repeats):
                for key in keys:
                    if not first:
                        await asyncio.sleep(delay)
                    first = False
                    try:
                        await client.async_send_key(key)
                    except NeutrinoRefusedError as err:
                        if err.code not in (None, "no-such-key"):
                            raise self.coordinator.command_error(err) from err
                        raise ServiceValidationError(
                            translation_domain=DOMAIN,
                            translation_key="unknown_key",
                            translation_placeholders={"key": key},
                        ) from err
                    except NeutrinoError as err:
                        raise self.coordinator.command_error(err) from err
        finally:
            # A key can change anything, so look at the box again.
            await self.coordinator.async_request_refresh()
