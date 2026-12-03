"""Tests for the recording indicator of a box."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import advance, entity_id
from .fake_box import FakeBox


async def test_recording_follows_the_box(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    loaded_entry: MockConfigEntry,
) -> None:
    sensor = entity_id(hass, "binary_sensor", "recording", box)
    assert sensor == "binary_sensor.ax_hd60_recording"
    assert hass.states.get(sensor).state == "off"

    box.recording = True
    await advance(hass, freezer, 10)

    assert hass.states.get(sensor).state == "on"


async def test_recording_is_reported_in_standby_too(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.standby = True
    box.recording = True
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "binary_sensor", "recording", box))

    assert state.state == "on"
