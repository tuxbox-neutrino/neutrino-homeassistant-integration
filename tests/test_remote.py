"""Tests for the remote control of a box."""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import advance, entity_id
from .fake_box import FakeBox


@pytest.fixture
def remote(hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry) -> str:
    return entity_id(hass, "remote", "remote", box)


async def call(hass: HomeAssistant, service: str, remote: str, **data: Any) -> None:
    await hass.services.async_call(
        "remote", service, {ATTR_ENTITY_ID: remote, **data}, blocking=True
    )


async def test_remote_is_on_while_the_box_is_awake(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, remote: str
) -> None:
    assert remote == "remote.ax_hd60"
    assert hass.states.get(remote).state == "on"

    box.standby = True
    await advance(hass, freezer, 10)

    assert hass.states.get(remote).state == "off"


async def test_keys_are_pressed_in_order(
    hass: HomeAssistant, box: FakeBox, remote: str
) -> None:
    await call(
        hass,
        "send_command",
        remote,
        command=["KEY_MENU", "KEY_DOWN", "KEY_OK"],
        delay_secs=0,
    )

    assert box.keys == ["KEY_MENU", "KEY_DOWN", "KEY_OK"]


async def test_keys_may_be_named_without_prefix(
    hass: HomeAssistant, box: FakeBox, remote: str
) -> None:
    await call(
        hass,
        "send_command",
        remote,
        command=["ok", "Volume Up", "page-down", "key_home"],
        delay_secs=0,
    )

    assert box.keys == ["KEY_OK", "KEY_VOLUMEUP", "KEY_PAGEDOWN", "KEY_HOME"]


async def test_keys_are_repeated(
    hass: HomeAssistant, box: FakeBox, remote: str
) -> None:
    await call(
        hass,
        "send_command",
        remote,
        command=["KEY_VOLUMEUP", "KEY_OK"],
        num_repeats=2,
        delay_secs=0,
    )

    assert box.keys == ["KEY_VOLUMEUP", "KEY_OK", "KEY_VOLUMEUP", "KEY_OK"]


async def test_state_is_read_again_after_keys(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, remote: str
) -> None:
    await call(hass, "send_command", remote, command=["KEY_POWER"], delay_secs=0)
    box.standby = True  # what the key does on a real box

    await advance(hass, freezer, 2)

    assert hass.states.get(remote).state == "off"


async def test_key_the_box_does_not_know_fails(
    hass: HomeAssistant, box: FakeBox, remote: str
) -> None:
    with pytest.raises(HomeAssistantError):
        await call(
            hass,
            "send_command",
            remote,
            command=["KEY_OK", "KEY_UNKNOWN", "KEY_MENU"],
            delay_secs=0,
        )

    assert box.keys == ["KEY_OK"]


async def test_turn_off_and_on(hass: HomeAssistant, box: FakeBox, remote: str) -> None:
    await call(hass, "turn_off", remote)
    assert box.standby is True
    assert hass.states.get(remote).state == "off"

    await call(hass, "turn_on", remote)
    assert box.standby is False
    assert hass.states.get(remote).state == "on"
