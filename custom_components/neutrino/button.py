"""Buttons to restart a box or switch it off."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NeutrinoClient
from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator
from .entity import NeutrinoEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class NeutrinoButtonDescription(ButtonEntityDescription):
    """Describes a button and the command it sends."""

    press_fn: Callable[[NeutrinoClient], Awaitable[None]]


BUTTONS: tuple[NeutrinoButtonDescription, ...] = (
    NeutrinoButtonDescription(
        key="reboot",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda client: client.async_reboot(),
    ),
    NeutrinoButtonDescription(
        key="shutdown",
        translation_key="shutdown",
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda client: client.async_shutdown(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeutrinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons of a box."""
    async_add_entities(
        NeutrinoButton(entry.runtime_data, description) for description in BUTTONS
    )


class NeutrinoButton(NeutrinoEntity, ButtonEntity):
    """Sends one command to a box."""

    entity_description: NeutrinoButtonDescription

    def __init__(
        self, coordinator: NeutrinoCoordinator, description: NeutrinoButtonDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        """Send the command."""
        await self.coordinator.async_send(
            self.entity_description.press_fn(self.coordinator.client)
        )
