"""Neutrino set-top boxes in Home Assistant."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components.notify import DOMAIN as NOTIFY_DOMAIN
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator, create_client

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.NOTIFY,
    Platform.REMOTE,
    Platform.SENSOR,
]

SERVICE_SEND_MESSAGE = "send_message"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all boxes share: the action to show a message on the TV."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        entity_domain=NOTIFY_DOMAIN,
        schema={
            vol.Required("message"): cv.string,
            vol.Optional("timeout"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=3600)
            ),
            vol.Optional("confirm", default=False): cv.boolean,
        },
        func="async_send_box_message",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NeutrinoConfigEntry) -> bool:
    """Set up one box."""
    coordinator = NeutrinoCoordinator(hass, entry, create_client(hass, entry.data))
    # A box that is switched off is no reason to fail: its entities are set
    # up as unavailable and come to life once it answers.
    await coordinator.async_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start_listening()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NeutrinoConfigEntry) -> bool:
    """Unload one box."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
