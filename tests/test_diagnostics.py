"""Tests for the diagnostics download of a box."""

from __future__ import annotations

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from .conftest import V1, spin
from .fake_box import FakeBox


async def test_diagnostics_show_the_state_without_secrets(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    api: str,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    box.username, box.password = "root", "secret"
    hass.config_entries.async_update_entry(
        config_entry,
        data={**config_entry.data, CONF_USERNAME: "root", CONF_PASSWORD: "secret"},
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    if api == V1:
        await spin(lambda: config_entry.runtime_data.listening)

    diagnostics = await get_diagnostics_for_config_entry(
        hass, hass_client, config_entry
    )

    assert diagnostics["entry"]["data"]["password"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["username"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["mac"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["host"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["model"] == "HD60"
    assert diagnostics["available"] is True
    assert diagnostics["interface"] == api
    # Whether the box is heard when it tells what changes.
    assert diagnostics["listening"] is (api == V1)
    assert diagnostics["state"]["volume"] == 40
    assert diagnostics["state"]["channel"]["name"] == "ZDF HD"
    assert diagnostics["source_list"] == ["Das Erste HD", "ZDF HD", "VOX HD"]
    assert "secret" not in str(diagnostics)
