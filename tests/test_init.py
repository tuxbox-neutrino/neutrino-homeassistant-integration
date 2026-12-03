"""Tests for setting boxes up, several at once, and for keeping them polled."""

from __future__ import annotations

import socket

import pytest
from aiohttp.test_utils import TestServer
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neutrino.const import DOMAIN

from .conftest import (
    PASSWORD,
    USERNAME,
    V1,
    StartBox,
    advance,
    device_of,
    entity_id,
    entry_for,
    make_box,
    settle,
    spin,
    v1_only,
)
from .fake_box import FakeBox


def reauth_flows(hass: HomeAssistant) -> list[str]:
    """Return the entries a new login is asked for."""
    return [
        flow["context"]["entry_id"]
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"]["source"] == SOURCE_REAUTH
    ]


async def test_box_becomes_a_device(
    hass: HomeAssistant, box: FakeBox, server: TestServer, loaded_entry: MockConfigEntry
) -> None:
    device = device_of(hass, box)

    assert device.name == "AX HD60"
    assert device.manufacturer == "AX"
    assert device.model == "HD60"
    assert device.hw_version == "HI3798MV200"
    assert device.sw_version == box.software
    assert box.software in ("Tuxbox-Neutrino 3.25.1", "2026.12.72")
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, "00:11:22:33:44:55")}
    assert device.configuration_url == f"http://{server.host}:{server.port}"


async def test_box_that_is_off_is_set_up_and_comes_to_life_later(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    start_box: StartBox,
) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="AX HD60",
        unique_id=box.mac,
        data={"host": "127.0.0.1", "port": port, "mac": box.mac, "model": "HD60"},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    player = entity_id(hass, "media_player", "media_player", box)
    assert hass.states.get(player).state == "unavailable"

    await start_box(box, port=port)
    await advance(hass, freezer, 10)

    assert hass.states.get(player).state == "playing"
    assert hass.states.get(player).attributes["source_list"] == [
        "Das Erste HD",
        "ZDF HD",
        "VOX HD",
    ]


async def test_two_boxes_are_set_up_and_controlled_separately(
    hass: HomeAssistant, start_box: StartBox
) -> None:
    living_room = FakeBox(model="HD60", mac="00:11:22:33:44:55", volume=40)
    bedroom = FakeBox(
        vendor="AirDigital", model="Zgemma H7", mac="00:11:22:33:44:66", volume=20
    )
    for box in (living_room, bedroom):
        entry = entry_for(box, await start_box(box))
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    first = entity_id(hass, "media_player", "media_player", living_room)
    second = entity_id(hass, "media_player", "media_player", bedroom)
    assert first != second
    assert hass.states.get(first).attributes["volume_level"] == 0.4
    assert hass.states.get(second).attributes["volume_level"] == 0.2
    assert device_of(hass, living_room).id != device_of(hass, bedroom).id

    await hass.services.async_call(
        "media_player",
        "volume_set",
        {ATTR_ENTITY_ID: second, "volume_level": 0.3},
        blocking=True,
    )
    await hass.services.async_call(
        "media_player", "turn_off", {ATTR_ENTITY_ID: first}, blocking=True
    )

    assert (living_room.volume, living_room.standby) == (40, True)
    assert (bedroom.volume, bedroom.standby) == (30, False)
    assert hass.states.get(first).state == "off"
    assert hass.states.get(second).state == "playing"


async def test_current_and_older_box_are_controlled_side_by_side(
    hass: HomeAssistant, start_box: StartBox
) -> None:
    older = FakeBox(model="HD60", mac="00:11:22:33:44:55", volume=40)
    current = make_box(V1, vendor="AirDigital", model="Zgemma H7", volume=20)
    current.mac = "00:11:22:33:44:66"
    for box in (older, current):
        entry = entry_for(box, await start_box(box))
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    first = entity_id(hass, "media_player", "media_player", older)
    second = entity_id(hass, "media_player", "media_player", current)
    assert hass.states.get(first).attributes["volume_level"] == 0.4
    assert hass.states.get(second).attributes["volume_level"] == 0.2

    for player, level in ((first, 0.5), (second, 0.3)):
        await hass.services.async_call(
            "media_player",
            "volume_set",
            {ATTR_ENTITY_ID: player, "volume_level": level},
            blocking=True,
        )
    await hass.services.async_call(
        "media_player", "turn_off", {ATTR_ENTITY_ID: second}, blocking=True
    )

    assert (older.volume, older.standby) == (50, False)
    assert (current.volume, current.standby) == (30, True)
    # Each over its own interface.
    assert "volume?50" in older.requests
    assert current.requested("PUT /osd/volume")
    assert "volume?30" not in current.requests


async def test_login_refused_while_running_asks_for_a_new_one(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    loaded_entry: MockConfigEntry,
) -> None:
    box.username, box.password = "root", "secret"
    # A box with current software ends its sessions with the old password.
    box.end_sessions()

    await settle(hass, freezer, lambda: reauth_flows(hass))

    assert reauth_flows(hass) == [loaded_entry.entry_id]
    player = entity_id(hass, "media_player", "media_player", box)
    assert hass.states.get(player).state == "unavailable"


@v1_only
async def test_box_that_wants_a_login_since_its_new_software_asks_for_it(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    """Such a box was added without a login, which its old software took."""
    entry = entry_for(FakeBox(), server)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # What it does is still shown ...
    player = entity_id(hass, "media_player", "media_player", box)
    assert hass.states.get(player).state == "playing"
    assert reauth_flows(hass) == [entry.entry_id]
    # ... but it takes no command.
    with pytest.raises(HomeAssistantError) as refused:
        await hass.services.async_call(
            "media_player",
            "volume_set",
            {ATTR_ENTITY_ID: player, "volume_level": 0.3},
            blocking=True,
        )
    assert refused.value.translation_key == "login_needed"
    assert box.volume == 40

    flow_id = hass.config_entries.flow.async_progress()[0]["flow_id"]
    await hass.config_entries.flow.async_configure(
        flow_id, {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    await hass.async_block_till_done()
    await hass.services.async_call(
        "media_player",
        "volume_set",
        {ATTR_ENTITY_ID: player, "volume_level": 0.3},
        blocking=True,
    )
    assert box.volume == 30
    assert reauth_flows(hass) == []


async def test_box_is_asked_as_often_as_set(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
) -> None:
    entry = entry_for(box, server, **{CONF_SCAN_INTERVAL: 30})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    polls = box.state_reads()

    await advance(hass, freezer, 20)
    assert box.state_reads() == polls

    await advance(hass, freezer, 10)
    assert box.state_reads() == polls + 1


async def test_software_version_follows_an_update_of_the_box(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    loaded_entry: MockConfigEntry,
) -> None:
    box.software = "Tuxbox-Neutrino 3.26.0"

    await advance(hass, freezer, 3600)

    assert device_of(hass, box).sw_version == "Tuxbox-Neutrino 3.26.0"
    assert loaded_entry.data["software"] == "Tuxbox-Neutrino 3.26.0"


async def test_trouble_with_the_channel_list_does_not_take_the_box_down(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    box.dropped = {"getbouquets", "getbouquet", "/bouquets", "/channels"}
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)

    state = hass.states.get(player)
    assert state.state == "playing"
    assert state.attributes["source"] == "ZDF HD"
    assert "source_list" not in state.attributes

    # It is not asked for again with every poll ...
    def asked() -> int:
        return len(box.requested("getbouquets") + box.requested("GET /bouquets"))

    before = asked()
    assert before
    await advance(hass, freezer, 10)
    assert hass.states.get(player).state == "playing"
    assert asked() == before

    # ... but a few minutes later, and then it is there.
    box.dropped.clear()
    await advance(hass, freezer, 300)
    assert hass.states.get(player).attributes["source_list"] == [
        "Das Erste HD",
        "ZDF HD",
        "VOX HD",
    ]


async def test_unload_removes_the_box_from_the_states(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    player = entity_id(hass, "media_player", "media_player", box)

    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    assert loaded_entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(player).state == "unavailable"


@v1_only
async def test_unload_signs_out_and_ends_the_event_stream(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    await spin(lambda: box.listeners)
    assert len(box.sessions) == 1

    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    await spin(lambda: not box.listeners)

    assert box.sessions == {}
