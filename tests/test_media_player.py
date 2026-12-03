"""Tests for the media player of a box."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from aiohttp.test_utils import TestServer
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import (
    ClientSessionGenerator,
    WebSocketGenerator,
)

from custom_components.neutrino import coordinator as coordinator_module
from custom_components.neutrino.const import CONF_BOUQUETS

from .conftest import advance, entity_id, entry_for, v1_only
from .fake_box import PNG, FakeBox, FakeChannel

ZDF = "b24403f300012b66"
VOX = "aa0004210001ef11"
ERSTES = "b45403fb0001283d"
TAGESSCHAU24 = "ad70040f00012887"
BAYERN3 = "9d2a044d00016e3c"


@pytest.fixture
def player(hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry) -> str:
    """Return the entity id of the media player of the fake box."""
    return entity_id(hass, "media_player", "media_player", box)


async def call(hass: HomeAssistant, service: str, player: str, **data: Any) -> None:
    await hass.services.async_call(
        "media_player", service, {ATTR_ENTITY_ID: player, **data}, blocking=True
    )


# -- what it shows -------------------------------------------------------


async def test_running_box_is_playing_its_channel(
    hass: HomeAssistant, player: str
) -> None:
    state = hass.states.get(player)

    assert state.state == "playing"
    assert state.attributes["volume_level"] == 0.4
    assert state.attributes["is_volume_muted"] is False
    assert state.attributes["source"] == "ZDF HD"
    assert state.attributes["media_channel"] == "ZDF HD"
    assert state.attributes["media_title"] == "heute journal"
    assert state.attributes["media_content_type"] == "channel"
    assert state.attributes["media_content_id"] == ZDF
    assert state.attributes["device_class"] == "receiver"


async def test_it_is_named_like_the_box(hass: HomeAssistant, player: str) -> None:
    assert player == "media_player.ax_hd60"
    assert hass.states.get(player).attributes["friendly_name"] == "AX HD60"


async def test_supported_features(hass: HomeAssistant, player: str) -> None:
    assert hass.states.get(player).attributes["supported_features"] == (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.PREVIOUS_TRACK
        | MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.BROWSE_MEDIA
    )


async def test_channel_without_guide_data_shows_the_channel_as_title(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.current = None
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.attributes["media_title"] == "ZDF HD"
    assert "media_duration" not in state.attributes


async def test_box_in_standby_is_off(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.standby = True
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.state == "off"


async def test_box_showing_something_else_than_a_channel_is_on(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.mode = "pic"
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.state == "on"


async def test_progress_of_the_running_programme(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    # The box says: 10 of 30 minutes have passed.
    freezer.move_to("2026-11-20 20:55:40+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    # Given as "at the start the position was 0": that stays the same for
    # the whole programme, and the progress bar counts on from it.
    assert state.attributes["media_duration"] == 1800
    assert state.attributes["media_position"] == 0
    assert state.attributes["media_position_updated_at"] == datetime(
        2026, 11, 20, 20, 45, tzinfo=UTC
    )


async def test_running_programme_writes_no_new_state_with_every_poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    freezer.move_to("2026-11-20 20:55:20+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)
    before = hass.states.get(player)
    polls = box.state_reads()

    await advance(hass, freezer, 10)
    await advance(hass, freezer, 10)

    assert box.state_reads() == polls + 2
    assert hass.states.get(player) is before


async def test_changes_at_the_box_show_up_with_the_next_poll(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.volume = 70
    box.channel_id = VOX

    await advance(hass, freezer, 10)

    state = hass.states.get(player)
    assert state.attributes["volume_level"] == 0.7
    assert state.attributes["source"] == "VOX HD"


async def test_box_that_stops_answering_becomes_unavailable_and_recovers(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
    start_box,
    player: str,
) -> None:
    port = server.port
    await server.close()
    await advance(hass, freezer, 10)
    assert hass.states.get(player).state == "unavailable"

    await start_box(box, port=port)
    await advance(hass, freezer, 10)
    assert hass.states.get(player).state == "playing"


# -- source list ---------------------------------------------------------


async def test_source_list_holds_the_first_favourites_bouquet(
    hass: HomeAssistant, player: str
) -> None:
    assert hass.states.get(player).attributes["source_list"] == [
        "Das Erste HD",
        "ZDF HD",
        "VOX HD",
    ]


async def test_source_list_skips_bouquets_the_box_made_itself(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.provider_bouquets = {1}
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.attributes["source_list"] == ["tagesschau24 HD", "ZDF HD"]


async def test_source_list_falls_back_to_the_first_bouquet(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.provider_bouquets = {1, 2}
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.attributes["source_list"] == ["Das Erste HD", "ZDF HD", "VOX HD"]


async def test_source_list_of_selected_bouquets_lists_each_channel_once(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    entry = entry_for(box, server, **{CONF_BOUQUETS: ["News", "Favourites"]})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.attributes["source_list"] == [
        "Das Erste HD",
        "ZDF HD",
        "VOX HD",
        "tagesschau24 HD",
    ]


async def test_selected_bouquet_that_is_gone_falls_back_to_the_default(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> None:
    entry = entry_for(box, server, **{CONF_BOUQUETS: ["Deleted"]})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "media_player", "media_player", box))

    assert state.attributes["source_list"] == ["Das Erste HD", "ZDF HD", "VOX HD"]


async def test_new_channels_show_up_within_an_hour(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.bouquets[1][1].append(FakeChannel("ad70040f00012888", "ONE HD", 4))

    await advance(hass, freezer, 3600)

    assert hass.states.get(player).attributes["source_list"] == [
        "Das Erste HD",
        "ZDF HD",
        "VOX HD",
        "ONE HD",
    ]


# -- volume --------------------------------------------------------------


async def test_volume_set(hass: HomeAssistant, box: FakeBox, player: str) -> None:
    await call(hass, "volume_set", player, volume_level=0.65)

    assert box.volume == 65
    assert hass.states.get(player).attributes["volume_level"] == 0.65


async def test_volume_up_and_down_step_by_five(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(hass, "volume_up", player)
    assert box.volume == 45

    await call(hass, "volume_down", player)
    await call(hass, "volume_down", player)
    assert box.volume == 35


async def test_mute(hass: HomeAssistant, box: FakeBox, player: str) -> None:
    await call(hass, "volume_mute", player, is_volume_muted=True)
    assert box.muted is True
    assert hass.states.get(player).attributes["is_volume_muted"] is True

    await call(hass, "volume_mute", player, is_volume_muted=False)
    assert box.muted is False


# -- power ---------------------------------------------------------------


async def test_turn_off_sends_the_box_to_standby(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(hass, "turn_off", player)

    assert box.standby is True
    assert hass.states.get(player).state == "off"


async def test_turn_on_wakes_the_box(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.standby = True
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)

    await call(hass, "turn_on", player)

    assert box.standby is False
    state = hass.states.get(player)
    assert state.state == "playing"
    assert state.attributes["source"] == "ZDF HD"


async def test_turn_off_waits_for_a_box_that_takes_its_time(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, box: FakeBox, player: str
) -> None:
    monkeypatch.setattr(coordinator_module, "STANDBY_POLL_INTERVAL", 0)
    box.standby_lag = 3

    await call(hass, "turn_off", player)

    assert hass.states.get(player).state == "off"


# -- channels ------------------------------------------------------------


async def test_select_source_switches_the_channel(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(hass, "select_source", player, source="VOX HD")

    assert box.channel_id == VOX
    state = hass.states.get(player)
    assert state.attributes["source"] == "VOX HD"
    assert state.attributes["media_title"] == "VOX HD"


async def test_guide_data_of_the_new_channel_follows_shortly(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    await call(hass, "select_source", player, source="VOX HD")
    assert box.current is not None
    box.current.title = "First Dates"

    await advance(hass, freezer, 2)

    assert hass.states.get(player).attributes["media_title"] == "First Dates"


async def test_select_source_finds_channels_outside_the_source_list(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(hass, "select_source", player, source="tagesschau24 HD")

    assert box.channel_id == TAGESSCHAU24


async def test_select_source_with_an_unknown_channel_fails(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "select_source", player, source="No such channel")

    assert error.value.translation_key == "unknown_channel"
    assert box.channel_id == ZDF


async def test_box_that_does_not_wake_up_is_no_unknown_channel(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    monkeypatch.setattr(coordinator_module, "STANDBY_POLL_INTERVAL", 0)
    monkeypatch.setattr(coordinator_module, "STANDBY_POLL_ATTEMPTS", 3)
    box.standby = True
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)
    box.standby_lag = 100

    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "select_source", player, source="tagesschau24 HD")

    assert error.value.translation_key == "command_failed"


async def test_zap_by_name_that_fails_otherwise_is_no_unknown_channel(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    box.overrides.update({"zapto": 500, "/zap": 500})

    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "select_source", player, source="tagesschau24 HD")

    assert error.value.translation_key == "command_failed"


@v1_only
async def test_channel_by_name_that_a_recording_keeps_off_is_no_unknown_channel(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    box.overrides["/zap"] = (409, "recording-holds-tuner")

    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "select_source", player, source="tagesschau24 HD")

    assert error.value.translation_key == "command_refused"
    assert error.value.translation_placeholders["reason"] == "recording-holds-tuner"


async def test_box_woken_for_an_unknown_channel_is_shown_as_on(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    monkeypatch.setattr(coordinator_module, "STANDBY_POLL_INTERVAL", 0)
    box.standby = True
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)
    assert hass.states.get(player).state == "off"

    with pytest.raises(HomeAssistantError):
        await call(hass, "select_source", player, source="No such channel")
    await advance(hass, freezer, 2)

    assert box.standby is False
    assert hass.states.get(player).state == "playing"


async def test_box_that_woke_up_although_the_command_failed_is_shown_as_on(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    box.standby = True
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)
    # The box takes the command, but then one answer gets lost.
    box.dropped = {"setmode", "/recordings"}

    with pytest.raises(HomeAssistantError):
        await call(hass, "turn_on", player)
    box.dropped.clear()
    await advance(hass, freezer, 2)

    assert box.standby is False
    assert hass.states.get(player).state == "playing"


async def test_select_source_wakes_a_box_in_standby(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    monkeypatch.setattr(coordinator_module, "STANDBY_POLL_INTERVAL", 0)
    box.standby = True
    box.standby_lag = 2
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)

    await call(hass, "select_source", player, source="VOX HD")

    assert box.standby is False
    assert box.channel_id == VOX
    assert hass.states.get(player).state == "playing"


async def test_next_and_previous_step_through_the_source_list(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(hass, "media_next_track", player)
    assert box.channel_id == VOX

    await call(hass, "media_next_track", player)
    assert box.channel_id == ERSTES

    await call(hass, "media_previous_track", player)
    assert box.channel_id == VOX


async def test_next_from_a_channel_outside_the_source_list_starts_at_the_top(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.channel_id = TAGESSCHAU24
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)

    await call(hass, "media_next_track", player)

    assert box.channel_id == ERSTES


async def test_play_media_takes_a_channel_id(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(
        hass, "play_media", player, media_content_type="channel", media_content_id=VOX
    )

    assert box.channel_id == VOX


async def test_play_media_takes_a_channel_name(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    await call(
        hass,
        "play_media",
        player,
        media_content_type="channel",
        media_content_id="tagesschau24 HD",
    )

    assert box.channel_id == TAGESSCHAU24


async def test_play_media_refuses_other_kinds_of_media(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    with pytest.raises(HomeAssistantError):
        await call(
            hass,
            "play_media",
            player,
            media_content_type="music",
            media_content_id="http://example.org/song.mp3",
        )

    assert box.channel_id == ZDF


# -- media browser -------------------------------------------------------


async def browse(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    player: str,
    item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    request: dict[str, Any] = {"type": "media_player/browse_media", "entity_id": player}
    if item is not None:
        request["media_content_type"] = item["media_content_type"]
        request["media_content_id"] = item["media_content_id"]
    await client.send_json_auto_id(request)
    answer = await client.receive_json()
    assert answer["success"], answer
    return answer["result"]


async def test_browser_starts_with_tv_and_radio(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, player: str
) -> None:
    root = await browse(hass, hass_ws_client, player)

    assert [(child["title"], child["can_expand"]) for child in root["children"]] == [
        ("TV", True),
        ("Radio", True),
    ]


async def test_browser_leads_through_bouquets_to_channels(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, box: FakeBox, player: str
) -> None:
    root = await browse(hass, hass_ws_client, player)
    tv = await browse(hass, hass_ws_client, player, root["children"][0])
    assert [child["title"] for child in tv["children"]] == ["Favourites", "News"]

    news = await browse(hass, hass_ws_client, player, tv["children"][1])
    assert [(child["title"], child["can_play"]) for child in news["children"]] == [
        ("tagesschau24 HD", True),
        ("ZDF HD", True),
    ]

    channel = news["children"][0]
    await call(
        hass,
        "play_media",
        player,
        media_content_type=channel["media_content_type"],
        media_content_id=channel["media_content_id"],
    )
    assert box.channel_id == TAGESSCHAU24


async def test_radio_channel_from_the_browser_switches_the_box_to_radio(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, box: FakeBox, player: str
) -> None:
    root = await browse(hass, hass_ws_client, player)
    radio = await browse(hass, hass_ws_client, player, root["children"][1])
    assert [child["title"] for child in radio["children"]] == ["Radio"]
    bouquet = await browse(hass, hass_ws_client, player, radio["children"][0])
    channel = bouquet["children"][0]
    assert channel["title"] == "Bayern 3"

    await call(
        hass,
        "play_media",
        player,
        media_content_type=channel["media_content_type"],
        media_content_id=channel["media_content_id"],
    )

    assert box.mode == "radio"
    assert box.channel_id == BAYERN3


# -- pictures ------------------------------------------------------------


async def test_channel_logo_is_the_picture_of_the_player(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, player: str
) -> None:
    picture = hass.states.get(player).attributes["entity_picture"]
    assert picture.startswith(f"/api/media_player_proxy/{player}")

    client = await hass_client()
    response = await client.get(picture)

    assert response.status == 200
    assert response.content_type == "image/png"
    assert await response.read() == PNG


# -- failures ------------------------------------------------------------


async def test_command_to_a_box_that_went_away_fails(
    hass: HomeAssistant, server: TestServer, box: FakeBox, player: str
) -> None:
    await server.close()

    with pytest.raises(HomeAssistantError):
        await call(hass, "volume_set", player, volume_level=0.2)

    assert box.volume == 40
