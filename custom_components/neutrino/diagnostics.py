"""Diagnostics download for a box."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import NeutrinoConfigEntry

TO_REDACT = {CONF_HOST, CONF_MAC, CONF_PASSWORD, CONF_USERNAME}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: NeutrinoConfigEntry
) -> dict[str, Any]:
    """Return the settings and the last known state of a box."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "available": coordinator.last_update_success,
        "interface": coordinator.client.api,
        "listening": coordinator.listening,
        "state": asdict(data.state) if data is not None else None,
        "source_list": list(coordinator.channels),
    }
