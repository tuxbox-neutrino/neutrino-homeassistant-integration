"""Tests for adding a box and changing how it is reached."""

from __future__ import annotations

import socket

import aiohttp
from aiohttp.test_utils import TestServer
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neutrino.const import CONF_BOUQUETS, DOMAIN

from .conftest import StartBox, entry_for
from .fake_box import FakeBox


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def start_flow(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]
    return result["flow_id"]


async def test_box_is_added_with_its_address_alone(
    hass: HomeAssistant, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "AX HD60"
    assert result["data"] == {
        CONF_HOST: server.host,
        CONF_PORT: server.port,
        "mac": "00:11:22:33:44:55",
        "vendor": "AX",
        "model": "HD60",
        "arch": "HI3798MV200",
        "software": "Tuxbox-Neutrino 3.25.1",
    }
    assert result["result"].unique_id == "00:11:22:33:44:55"


async def test_port_defaults_to_80(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    schema = result["data_schema"]
    assert schema({CONF_HOST: "192.0.2.10"}) == {
        CONF_HOST: "192.0.2.10",
        CONF_PORT: 80,
    }


async def test_address_typed_as_a_link_is_understood(
    hass: HomeAssistant, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: f"http://{server.host}:{server.port}/", CONF_PORT: 80}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == server.host
    assert result["data"][CONF_PORT] == server.port


async def test_address_with_the_port_attached_is_understood(
    hass: HomeAssistant, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: f" {server.host}:{server.port} ", CONF_PORT: 80}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == server.host
    assert result["data"][CONF_PORT] == server.port


async def test_address_that_cannot_be_one_is_refused_and_can_be_corrected(
    hass: HomeAssistant, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    for nonsense in (
        "my box",
        "http://",
        "192.0.2.10:port",
        "192.0.2.10:99999",
        "192.0.2.10:²",
    ):
        result = await hass.config_entries.flow.async_configure(
            flow_id, {CONF_HOST: nonsense, CONF_PORT: 80}
        )
        assert result["type"] is FlowResultType.FORM, nonsense
        assert result["errors"] == {"base": "invalid_host"}, nonsense

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_unreachable_address_can_be_corrected(
    hass: HomeAssistant, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: "127.0.0.1", CONF_PORT: free_port()}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_address_of_another_device_is_refused(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    async def page(_request: aiohttp.web.Request) -> aiohttp.web.Response:
        return aiohttp.web.Response(
            text="<html>router</html>", content_type="text/html"
        )

    app = aiohttp.web.Application()
    app.router.add_get("/{tail:.*}", page)
    other = TestServer(app)
    await other.start_server()
    try:
        flow_id = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            flow_id, {CONF_HOST: other.host, CONF_PORT: other.port}
        )
    finally:
        await other.close()

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_neutrino"}


async def test_box_with_login_asks_for_user_and_password(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    box.username, box.password = "root", "secret"
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"
    assert not result["errors"]

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: "root", CONF_PASSWORD: "wrong"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"
    assert result["errors"] == {"base": "invalid_auth"}

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: "root", CONF_PASSWORD: "secret"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_USERNAME] == "root"
    assert result["data"][CONF_PASSWORD] == "secret"
    assert result["data"][CONF_HOST] == server.host


async def test_same_box_is_not_added_twice_and_gets_its_new_address(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    entry = entry_for(box, server)
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_HOST: "192.0.2.10", CONF_PORT: 80}
    )
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == server.host
    assert entry.data[CONF_PORT] == server.port


async def test_second_box_is_added_beside_the_first(
    hass: HomeAssistant, config_entry: MockConfigEntry, start_box: StartBox
) -> None:
    second = await start_box(
        FakeBox(vendor="AirDigital", model="Zgemma H7", mac="00:11:22:33:44:66")
    )
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: second.host, CONF_PORT: second.port}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "AirDigital Zgemma H7"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


async def test_box_without_mac_is_known_by_its_address(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    box.mac = "00:00:00:00:00:00"
    flow_id = await start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id is None

    flow_id = await start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_stores_the_new_password(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.username, box.password = "root", "new-secret"

    result = await config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "root", CONF_PASSWORD: "old-secret"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "root", CONF_PASSWORD: "new-secret"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_USERNAME] == "root"
    assert config_entry.data[CONF_PASSWORD] == "new-secret"


async def test_reauth_refuses_another_box_at_the_address(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.mac = "00:11:22:33:44:66"
    box.username, box.password = "root", "new-secret"

    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "root", CONF_PASSWORD: "new-secret"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "another_device"
    assert CONF_PASSWORD not in config_entry.data


async def test_reconfigure_moves_the_box_to_a_new_address(
    hass: HomeAssistant,
    box: FakeBox,
    start_box: StartBox,
    config_entry: MockConfigEntry,
) -> None:
    moved = await start_box(box)

    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: moved.host, CONF_PORT: moved.port}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data[CONF_PORT] == moved.port
    assert config_entry.data["mac"] == "00:11:22:33:44:55"


async def test_reconfigure_refuses_the_address_of_another_box(
    hass: HomeAssistant, start_box: StartBox, config_entry: MockConfigEntry
) -> None:
    other = await start_box(FakeBox(mac="00:11:22:33:44:66"))
    old_port = config_entry.data[CONF_PORT]

    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: other.host, CONF_PORT: other.port}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "another_device"
    assert config_entry.data[CONF_PORT] == old_port


async def test_reconfigure_refuses_a_box_that_does_not_say_who_it_is(
    hass: HomeAssistant, start_box: StartBox, config_entry: MockConfigEntry
) -> None:
    other = await start_box(FakeBox(mac="00:00:00:00:00:00"))
    old_port = config_entry.data[CONF_PORT]

    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: other.host, CONF_PORT: other.port}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "another_device"
    assert config_entry.data[CONF_PORT] == old_port
    assert config_entry.data["mac"] == "00:11:22:33:44:55"


async def test_options_offer_the_bouquets_of_the_box(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCAN_INTERVAL: 30, CONF_BOUQUETS: ["News"]},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded_entry.options == {CONF_SCAN_INTERVAL: 30, CONF_BOUQUETS: ["News"]}


async def test_options_work_while_the_box_is_off(
    hass: HomeAssistant, server: TestServer, loaded_entry: MockConfigEntry
) -> None:
    await server.close()

    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 60}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded_entry.options[CONF_SCAN_INTERVAL] == 60
