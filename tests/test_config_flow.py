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

from .conftest import (
    PASSWORD,
    USERNAME,
    V1,
    StartBox,
    control_only,
    entry_for,
    make_box,
    spin,
    v1_only,
)
from .fake_box import FakeBox

WIRELESS = "02:00:00:00:00:01"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def box_with_login(api: str, **settings: object) -> FakeBox:
    """Return a box that wants a login, whichever interface it offers."""
    if api == V1:
        return make_box(V1, **settings)
    return FakeBox(username=USERNAME, password=PASSWORD, **settings)


def on_wireless(box: FakeBox) -> None:
    """Let a box change from its network cable to its wireless card."""
    box.interfaces = [
        {"name": "eth0", "ipv4": "", "mac": box.mac, "up": False},
        {"name": "wlan0", "ipv4": "192.0.2.11", "mac": WIRELESS, "up": True},
    ]


async def start_flow(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]
    return result["flow_id"]


async def enter_address(
    hass: HomeAssistant, flow_id: str, box: FakeBox, host: str, port: int
) -> dict:
    """Enter an address, and the login where the box asks for one."""
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: host, CONF_PORT: port}
    )
    if result["type"] is FlowResultType.FORM and result["step_id"] == "auth":
        assert not result["errors"]
        result = await hass.config_entries.flow.async_configure(
            flow_id, {CONF_USERNAME: box.username, CONF_PASSWORD: box.password}
        )
    return result


@control_only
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


@v1_only
async def test_box_with_current_software_is_added_with_address_and_login(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"
    assert not result["errors"]

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "AX HD60"
    assert result["data"] == {
        CONF_HOST: server.host,
        CONF_PORT: server.port,
        CONF_USERNAME: USERNAME,
        CONF_PASSWORD: PASSWORD,
        "mac": "00:11:22:33:44:55",
        "vendor": "AX",
        "model": "HD60",
        "arch": "HI3798MV200",
        "software": "2026.12.72",
    }
    assert result["result"].unique_id == "00:11:22:33:44:55"
    # The dialog signed out again; the session left is the one in use.
    assert len(box.sessions) == 1


@v1_only
async def test_box_that_still_has_its_first_password_tells_what_to_do(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    box.first_password = True
    flow_id = await start_flow(hass)
    await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"
    assert result["errors"] == {"base": "password_change_required"}

    box.first_password = False
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@v1_only
async def test_box_that_puts_sign_ins_off_asks_to_wait(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    box.busy_logins = 1
    flow_id = await start_flow(hass)
    await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "too_many_attempts"}

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@v1_only
async def test_box_that_does_not_go_by_the_name_entered_says_so(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    box.host_refused = True
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "host_not_accepted"}

    box.host_refused = False
    result = await enter_address(hass, flow_id, box, server.host, server.port)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@v1_only
async def test_box_that_is_already_set_up_is_not_asked_for_its_login(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    entry_for(box, server).add_to_hass(hass)
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert box.login_attempts == 0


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
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await enter_address(
        hass, flow_id, box, f"http://{server.host}:{server.port}/", 80
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == server.host
    assert result["data"][CONF_PORT] == server.port


async def test_address_with_the_port_attached_is_understood(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await enter_address(
        hass, flow_id, box, f" {server.host}:{server.port} ", 80
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == server.host
    assert result["data"][CONF_PORT] == server.port


async def test_address_that_cannot_be_one_is_refused_and_can_be_corrected(
    hass: HomeAssistant, box: FakeBox, server: TestServer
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

    result = await enter_address(hass, flow_id, box, server.host, server.port)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_unreachable_address_can_be_corrected(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    flow_id = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: "127.0.0.1", CONF_PORT: free_port()}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    result = await enter_address(hass, flow_id, box, server.host, server.port)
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


@v1_only
async def test_login_left_empty_is_not_taken_for_one(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    """The box tells who it is without one, but takes no command that way."""
    flow_id = await start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_HOST: server.host, CONF_PORT: server.port}
    )
    assert result["step_id"] == "auth"

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: "", CONF_PASSWORD: ""}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"
    assert result["errors"] == {"base": "invalid_auth"}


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


async def test_box_with_current_software_is_added_beside_an_older_one(
    hass: HomeAssistant, start_box: StartBox
) -> None:
    older = FakeBox()
    entry_for(older, await start_box(older)).add_to_hass(hass)
    current = make_box(V1, vendor="AirDigital", model="Zgemma H7")
    current.mac = "00:11:22:33:44:66"
    server = await start_box(current)
    flow_id = await start_flow(hass)

    result = await enter_address(hass, flow_id, current, server.host, server.port)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "AirDigital Zgemma H7"
    assert result["data"]["software"] == "2026.12.72"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


async def test_box_without_mac_is_known_by_its_address(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    box.mac = "00:00:00:00:00:00"
    box.interfaces = [
        {"name": "eth0", "ipv4": "192.0.2.10", "mac": box.mac, "up": True}
    ]
    flow_id = await start_flow(hass)
    result = await enter_address(hass, flow_id, box, server.host, server.port)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id is None

    flow_id = await start_flow(hass)
    result = await enter_address(hass, flow_id, box, server.host, server.port)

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
    stored = config_entry.data.get(CONF_PASSWORD)
    box.username, box.password = "root", "new-secret"

    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "root", CONF_PASSWORD: "new-secret"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "another_device"
    assert config_entry.data.get(CONF_PASSWORD) == stored


@v1_only
async def test_reauth_adds_the_login_a_box_wants_since_its_new_software(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    entry = entry_for(FakeBox(), server)
    entry.add_to_hass(hass)
    assert CONF_PASSWORD not in entry.data

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_USERNAME] == USERNAME
    assert entry.data[CONF_PASSWORD] == PASSWORD


@v1_only
async def test_reauth_names_the_first_password(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.first_password = True

    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "password_change_required"}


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
    assert config_entry.data.get(CONF_PASSWORD) == box.password


@v1_only
async def test_reconfigure_takes_a_box_that_wants_a_login_since_its_new_software(
    hass: HomeAssistant, box: FakeBox, server: TestServer, start_box: StartBox
) -> None:
    """The login is asked for right after, once the box is set up again."""
    entry = entry_for(FakeBox(), server)
    entry.add_to_hass(hass)
    moved = await start_box(box)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: moved.host, CONF_PORT: moved.port}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == moved.port
    assert entry.data["software"] == "2026.12.72"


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


async def test_reconfigure_keeps_the_login_from_another_box(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    box = box_with_login(api)
    entry = entry_for(box, await start_box(box))
    entry.add_to_hass(hass)
    other_box = make_box(api, mac="00:11:22:33:44:66")
    other = await start_box(other_box)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: other.host, CONF_PORT: other.port}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "another_device"
    assert other_box.passwords_seen == 0


@v1_only
async def test_reconfigure_stores_the_address_it_checked(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    """Two answers to the dialog may be under way at the same time."""
    box = box_with_login(api)
    server = await start_box(box)
    entry = entry_for(box, server)
    entry.add_to_hass(hass)
    other_box = box_with_login(api, mac="00:11:22:33:44:66", lan_read=False)
    other = await start_box(other_box)
    flow_id = (await entry.start_reconfigure_flow(hass))["flow_id"]
    configure = hass.config_entries.flow.async_configure

    gate = box.hold("/system/info")
    first = hass.async_create_task(
        configure(flow_id, {CONF_HOST: server.host, CONF_PORT: server.port})
    )
    await spin(lambda: box.waiting)
    await configure(flow_id, {CONF_HOST: other.host, CONF_PORT: other.port})
    gate.set()
    result = await first
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == server.port
    assert other_box.passwords_seen == 0


@v1_only
async def test_box_found_again_is_stored_with_the_address_that_was_checked(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    """Two answers to the dialog may be under way at the same time."""
    box = box_with_login(api)
    server = await start_box(box)
    entry = entry_for(box, server)
    entry.add_to_hass(hass)
    other_box = box_with_login(api, mac="00:11:22:33:44:66", lan_read=False)
    other = await start_box(other_box)
    flow_id = await start_flow(hass)
    configure = hass.config_entries.flow.async_configure

    gate = box.hold("/system/info")
    first = hass.async_create_task(
        configure(flow_id, {CONF_HOST: server.host, CONF_PORT: server.port})
    )
    await spin(lambda: box.waiting)
    await configure(flow_id, {CONF_HOST: other.host, CONF_PORT: other.port})
    gate.set()
    result = await first
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_PORT] == server.port
    assert other_box.passwords_seen == 0


async def test_reconfigure_asks_for_the_login_where_the_box_tells_nothing_without(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    box = box_with_login(api, lan_read=False)
    entry = entry_for(box, await start_box(box))
    entry.add_to_hass(hass)
    moved = await start_box(box)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: moved.host, CONF_PORT: moved.port}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_auth"
    assert not result["errors"]
    # Who answers there is not known yet, so it was not handed the login.
    assert box.passwords_seen == 0

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: "wrong"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_auth"
    assert result["errors"] == {"base": "invalid_auth"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == moved.port
    assert entry.data[CONF_USERNAME] == USERNAME
    assert entry.data[CONF_PASSWORD] == PASSWORD


async def test_reconfigure_takes_the_login_a_box_wants_at_its_new_address(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    """The box was set up without one, and its new software asks for it."""
    box = box_with_login(api, lan_read=False)
    moved = await start_box(box)
    entry = entry_for(FakeBox(), await start_box(FakeBox()))
    entry.add_to_hass(hass)
    assert CONF_PASSWORD not in entry.data

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: moved.host, CONF_PORT: moved.port}
    )
    assert result["step_id"] == "reconfigure_auth"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == moved.port
    assert entry.data[CONF_PASSWORD] == PASSWORD


async def test_reconfigure_refuses_another_box_also_after_its_login(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    box = box_with_login(api)
    entry = entry_for(box, await start_box(box))
    entry.add_to_hass(hass)
    old_port = entry.data[CONF_PORT]
    other_box = box_with_login(api, lan_read=False, mac="00:11:22:33:44:66")
    other_box.password = "the other one"
    other = await start_box(other_box)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: other.host, CONF_PORT: other.port}
    )
    assert result["step_id"] == "reconfigure_auth"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: "the other one"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "another_device"
    assert entry.data[CONF_PORT] == old_port
    assert entry.data[CONF_PASSWORD] == PASSWORD


async def test_reconfigure_asks_for_the_login_of_a_box_that_cannot_be_told_apart(
    hass: HomeAssistant, api: str, start_box: StartBox
) -> None:
    """A box that names no hardware address may be any box."""
    box = box_with_login(api, mac="00:00:00:00:00:00")
    entry = entry_for(box, await start_box(box))
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, unique_id=None)
    moved = await start_box(box)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: moved.host, CONF_PORT: moved.port}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_auth"
    assert box.passwords_seen == 0

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == moved.port


@v1_only
async def test_box_that_changed_its_network_card_is_moved_as_the_same_box(
    hass: HomeAssistant,
    box: FakeBox,
    start_box: StartBox,
    config_entry: MockConfigEntry,
) -> None:
    on_wireless(box)
    moved = await start_box(box)

    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: moved.host, CONF_PORT: moved.port}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data[CONF_PORT] == moved.port
    # It stays the device it was set up as.
    assert config_entry.unique_id == box.mac
    assert config_entry.data["mac"] == box.mac


@v1_only
async def test_box_that_changed_its_network_card_is_not_added_twice(
    hass: HomeAssistant,
    box: FakeBox,
    server: TestServer,
    config_entry: MockConfigEntry,
) -> None:
    on_wireless(box)
    flow_id = await start_flow(hass)

    result = await enter_address(hass, flow_id, box, server.host, server.port)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


@v1_only
async def test_reauth_takes_the_box_after_it_changed_its_network_card(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    on_wireless(box)
    box.password = "new-secret"

    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: "new-secret"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_PASSWORD] == "new-secret"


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
