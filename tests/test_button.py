"""Tests for the buttons of a box."""

from __future__ import annotations

import pytest
from aiohttp.test_utils import TestServer
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import entity_id
from .fake_box import FakeBox


async def press(hass: HomeAssistant, button: str) -> None:
    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: button}, blocking=True
    )


async def test_reboot_button(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    button = entity_id(hass, "button", "reboot", box)
    assert hass.states.get(button).attributes["device_class"] == "restart"

    await press(hass, button)

    assert box.rebooted is True
    assert box.shut_down is False


async def test_shutdown_button(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    await press(hass, entity_id(hass, "button", "shutdown", box))

    assert box.shut_down is True
    assert box.rebooted is False


async def test_button_of_a_box_that_went_away_fails(
    hass: HomeAssistant, server: TestServer, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    await server.close()

    with pytest.raises(HomeAssistantError):
        await press(hass, entity_id(hass, "button", "reboot", box))
