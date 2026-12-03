"""Tells whether a box is recording."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator
from .entity import NeutrinoEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeutrinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the recording indicator of a box."""
    async_add_entities([NeutrinoRecording(entry.runtime_data)])


class NeutrinoRecording(NeutrinoEntity, BinarySensorEntity):
    """On while the box records, in standby too."""

    _attr_translation_key = "recording"

    def __init__(self, coordinator: NeutrinoCoordinator) -> None:
        super().__init__(coordinator, "recording")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        return data.state.recording if data is not None else None
