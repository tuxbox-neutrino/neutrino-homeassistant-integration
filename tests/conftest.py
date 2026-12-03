"""Shared fixtures."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from datetime import timedelta

import pytest
from aiohttp.test_utils import TestServer
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.neutrino.const import DOMAIN

from .fake_box import FakeBox

type StartBox = Callable[..., Awaitable[TestServer]]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


class _Reports(logging.Handler):
    """Keep what Home Assistant reports about code that needs to change."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.texts: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.texts.append(record.getMessage())


@pytest.fixture(autouse=True)
def no_deprecated_calls() -> Iterator[None]:
    """Fail a test in which Home Assistant reports a deprecated call of ours.

    Home Assistant only logs such a call for a custom integration and removes
    the call a few releases later.
    """
    reports = _Reports()
    logger = logging.getLogger("homeassistant.helpers.frame")
    logger.addHandler(reports)
    yield
    logger.removeHandler(reports)
    ours = [text for text in reports.texts if f"'{DOMAIN}'" in text]
    assert not ours, "\n".join(ours)


@pytest.fixture
async def start_box(socket_enabled: None) -> AsyncIterator[StartBox]:
    """Serve fake boxes over HTTP on localhost for the length of a test."""
    servers: list[TestServer] = []

    async def start(box: FakeBox, port: int | None = None) -> TestServer:
        server = TestServer(box.app(), port=port)
        # No access log: aiohttp cannot write its time stamp while a test
        # holds the clock.
        await server.start_server(access_log=None)
        servers.append(server)
        return server

    yield start
    for server in servers:
        await server.close()


@pytest.fixture
def box() -> FakeBox:
    return FakeBox()


@pytest.fixture
async def server(box: FakeBox, start_box: StartBox) -> TestServer:
    return await start_box(box)


def entry_for(box: FakeBox, server: TestServer, **options: object) -> MockConfigEntry:
    """Build the config entry the setup dialog would have stored for a box."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"{box.vendor} {box.model}",
        unique_id=box.mac,
        data={
            CONF_HOST: server.host,
            CONF_PORT: server.port,
            "mac": box.mac,
            "vendor": box.vendor,
            "model": box.model,
            "arch": box.arch,
            "software": box.software,
        },
        options=options,
    )


@pytest.fixture
def config_entry(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> MockConfigEntry:
    entry = entry_for(box, server)
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Set the integration up for the fake box."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


def device_of(hass: HomeAssistant, box: FakeBox) -> dr.DeviceEntry:
    """Return the one device a box became."""
    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, box.mac)
    assert entry is not None, f"no config entry for {box.mac}"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1, f"{len(devices)} devices for {box.mac}"
    assert (DOMAIN, box.mac) in devices[0].identifiers
    return devices[0]


def entity_id(hass: HomeAssistant, platform: str, key: str, box: FakeBox) -> str:
    """Return the id of one entity of a box."""
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{box.mac}_{key}")
    assert found is not None, f"no {platform} entity {key} for {box.mac}"
    return found


async def advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float
) -> None:
    """Let time pass, so that polls and delayed refreshes run."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    # Polls run as background tasks and talk to the fake box over real HTTP.
    await hass.async_block_till_done(wait_background_tasks=True)
