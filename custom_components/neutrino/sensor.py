"""Sensors of a box: channel, programme guide and tuner signal."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator, NeutrinoData
from .entity import NeutrinoEntity

PARALLEL_UPDATES = 0

# The longest text Home Assistant accepts as a state.
MAX_STATE_LENGTH = 255


def _cut(text: str | None) -> str | None:
    if text is not None and len(text) > MAX_STATE_LENGTH:
        return text[: MAX_STATE_LENGTH - 1] + "…"
    return text


def _without_none(attributes: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in attributes.items() if value is not None}


def _program_attributes(data: NeutrinoData) -> dict[str, Any]:
    event = data.state.current
    if event is None:
        return {}
    return _without_none(
        {
            "subtitle": event.subtitle,
            "description": event.description,
            "start": data.current_start,
            "end": data.current_end,
        }
    )


def _next_program_attributes(data: NeutrinoData) -> dict[str, Any]:
    event = data.state.next
    if event is None:
        return {}
    end = None
    if data.next_start is not None and event.duration_min:
        end = data.next_start + timedelta(minutes=event.duration_min)
    return _without_none(
        {
            "subtitle": event.subtitle,
            "description": event.description,
            "start": data.next_start,
            "end": end,
        }
    )


@dataclass(frozen=True, kw_only=True)
class NeutrinoSensorDescription(SensorEntityDescription):
    """Describes a sensor and how to read it from the state of a box."""

    value_fn: Callable[[NeutrinoData], StateType]
    attributes_fn: Callable[[NeutrinoData], dict[str, Any]] | None = None


SENSORS: tuple[NeutrinoSensorDescription, ...] = (
    NeutrinoSensorDescription(
        key="channel",
        translation_key="channel",
        value_fn=lambda data: _cut(
            data.state.channel.name if data.state.channel else None
        ),
    ),
    NeutrinoSensorDescription(
        key="program",
        translation_key="program",
        value_fn=lambda data: _cut(
            data.state.current.title if data.state.current else None
        ),
        attributes_fn=_program_attributes,
    ),
    NeutrinoSensorDescription(
        key="next_program",
        translation_key="next_program",
        value_fn=lambda data: _cut(data.state.next.title if data.state.next else None),
        attributes_fn=_next_program_attributes,
    ),
    NeutrinoSensorDescription(
        key="signal",
        translation_key="signal",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.state.signal,
    ),
    NeutrinoSensorDescription(
        key="snr",
        translation_key="snr",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.state.snr,
    ),
    NeutrinoSensorDescription(
        key="ber",
        translation_key="ber",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.state.ber,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeutrinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of a box."""
    async_add_entities(
        NeutrinoSensor(entry.runtime_data, description) for description in SENSORS
    )


class NeutrinoSensor(NeutrinoEntity, SensorEntity):
    """One value read from a box."""

    entity_description: NeutrinoSensorDescription
    # Long texts that change with every programme do not belong in the history.
    _unrecorded_attributes = frozenset({"description"})

    def __init__(
        self, coordinator: NeutrinoCoordinator, description: NeutrinoSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        data = self.coordinator.data
        return self.entity_description.value_fn(data) if data is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        attributes_fn = self.entity_description.attributes_fn
        if data is None or attributes_fn is None:
            return None
        return attributes_fn(data)
