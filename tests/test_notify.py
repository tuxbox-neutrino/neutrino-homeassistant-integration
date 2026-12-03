"""Tests for showing messages on the TV."""

from __future__ import annotations

import pytest
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neutrino.const import DOMAIN

from .conftest import control_only, device_of, entity_id, v1_only
from .fake_box import FakeBox


@pytest.fixture
def notifier(hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry) -> str:
    return entity_id(hass, "notify", "notify", box)


async def test_notify_shows_a_popup(
    hass: HomeAssistant, box: FakeBox, notifier: str
) -> None:
    assert notifier == "notify.ax_hd60"

    await hass.services.async_call(
        "notify",
        "send_message",
        {ATTR_ENTITY_ID: notifier, "message": "Es klingelt an der Tür"},
        blocking=True,
    )

    assert box.messages == [("popup", "Es klingelt an der Tür", "")]


async def test_notify_puts_the_title_above_the_message(
    hass: HomeAssistant, box: FakeBox, notifier: str
) -> None:
    await hass.services.async_call(
        "notify",
        "send_message",
        {
            ATTR_ENTITY_ID: notifier,
            "message": "Programm beendet",
            "title": "Waschmaschine",
        },
        blocking=True,
    )

    assert box.messages == [("popup", "Waschmaschine\nProgramm beendet", "")]


@control_only
async def test_send_message_action_with_timeout(
    hass: HomeAssistant, box: FakeBox, notifier: str
) -> None:
    await hass.services.async_call(
        DOMAIN,
        "send_message",
        {ATTR_ENTITY_ID: notifier, "message": "Essen ist fertig", "timeout": 30},
        blocking=True,
    )

    assert box.messages == [("popup", "Essen ist fertig", "30")]


@v1_only
async def test_box_with_current_software_shows_a_message_as_long_as_it_is_set_to(
    hass: HomeAssistant, box: FakeBox, notifier: str
) -> None:
    await hass.services.async_call(
        DOMAIN,
        "send_message",
        {ATTR_ENTITY_ID: notifier, "message": "Essen ist fertig", "timeout": 30},
        blocking=True,
    )

    assert box.messages == [("popup", "Essen ist fertig", "")]


@v1_only
async def test_reason_the_box_gives_for_a_refusal_is_passed_on(
    hass: HomeAssistant, box: FakeBox, notifier: str
) -> None:
    box.overrides["/osd/message"] = (409, "message-on-screen")

    with pytest.raises(HomeAssistantError) as refused:
        await hass.services.async_call(
            "notify",
            "send_message",
            {ATTR_ENTITY_ID: notifier, "message": "Hallo"},
            blocking=True,
        )

    assert refused.value.translation_key == "command_refused"
    assert refused.value.translation_placeholders == {
        "name": "AX HD60",
        "reason": "message-on-screen",
    }


async def test_send_message_action_that_waits_for_ok(
    hass: HomeAssistant, box: FakeBox, notifier: str
) -> None:
    await hass.services.async_call(
        DOMAIN,
        "send_message",
        {ATTR_ENTITY_ID: notifier, "message": "Fenster ist offen", "confirm": True},
        blocking=True,
    )

    assert box.messages == [("nmsg", "Fenster ist offen", "")]


async def test_send_message_action_reaches_the_box_by_its_device(
    hass: HomeAssistant, box: FakeBox, notifier: str, loaded_entry: MockConfigEntry
) -> None:
    device = device_of(hass, box)

    await hass.services.async_call(
        DOMAIN,
        "send_message",
        {"device_id": device.id, "message": "Hallo"},
        blocking=True,
    )

    assert box.messages == [("popup", "Hallo", "")]


async def test_message_to_a_box_that_went_away_fails(
    hass: HomeAssistant, server, box: FakeBox, notifier: str
) -> None:
    await server.close()

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "notify",
            "send_message",
            {ATTR_ENTITY_ID: notifier, "message": "Hallo"},
            blocking=True,
        )
