"""Tests for setting boxes up, several at once, and for keeping them polled."""

from __future__ import annotations

import socket

from aiohttp.test_utils import TestServer
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neutrino.const import DOMAIN

from .conftest import StartBox, advance, entity_id, entry_for
from .fake_box import FakeBox


def device_of(hass: HomeAssistant, box: FakeBox) -> dr.DeviceEntry:
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, box.mac)})
    assert device is not None
    return device


async def test_box_becomes_a_device(
    hass: HomeAssistant, box: FakeBox, server: TestServer, loaded_entry: MockConfigEntry
) -> None:
    device = device_of(hass, box)

    assert device.name == "AX HD60"
    assert device.manufacturer == "AX"
    assert device.model == "HD60"
    assert device.hw_version == "HI3798MV200"
    assert device.sw_version == "Tuxbox-Neutrino 3.25.1"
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


async def test_login_refused_while_running_asks_for_a_new_one(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    loaded_entry: MockConfigEntry,
) -> None:
    box.username, box.password = "root", "secret"

    await advance(hass, freezer, 10)

    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]
    assert flows[0]["context"]["entry_id"] == loaded_entry.entry_id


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
    polls = len(box.requested("standby"))

    await advance(hass, freezer, 20)
    assert len(box.requested("standby")) == polls

    await advance(hass, freezer, 10)
    assert len(box.requested("standby")) == polls + 1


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
    box.dropped = {"getbouquets", "getbouquet"}
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)

    state = hass.states.get(player)
    assert state.state == "playing"
    assert state.attributes["source"] == "ZDF HD"
    assert "source_list" not in state.attributes

    # It is not asked for again with every poll ...
    asked = len(box.requested("getbouquets"))
    await advance(hass, freezer, 10)
    assert hass.states.get(player).state == "playing"
    assert len(box.requested("getbouquets")) == asked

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
