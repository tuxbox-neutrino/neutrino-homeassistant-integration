"""Tests for following what a box with current software tells by itself."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import pytest
from aiohttp.test_utils import TestServer
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.util.async_ import get_scheduled_timer_handles
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.neutrino.const import EVENTS_RETRY_DELAY, REFRESH_DELAY

from .conftest import (
    V1,
    StartBox,
    advance,
    entity_id,
    entry_for,
    settle,
    spin,
    stays,
)
from .fake_box import FakeBox, FakeChannel

ZDF = "b24403f300012b66"
VOX = "aa0004210001ef11"
TAGESSCHAU24 = FakeChannel("ad70040f00012887", "tagesschau24 HD", 4)


@pytest.fixture
def api() -> str:
    """Only boxes with current software have an event stream."""
    return V1


async def listening(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, entry: MockConfigEntry
) -> None:
    """Wait until the box is listened to.

    That includes the look at it that follows: what it did before its
    stream was open is caught up on.
    """
    await spin(lambda: entry.runtime_data.listening)
    await advance(hass, freezer, REFRESH_DELAY + 1)


@pytest.fixture
async def entry(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
) -> MockConfigEntry:
    """A box that is asked so rarely that only its own word shows a change."""
    entry = entry_for(box, server, **{CONF_SCAN_INTERVAL: 3600})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await listening(hass, freezer, entry)
    return entry


async def heard(hass: HomeAssistant, box: FakeBox, player: str) -> None:
    """Wait until Home Assistant has heard all the box announced so far.

    Announcements arrive in their order, and one about the volume shows.
    """
    box.volume = 1 if box.volume != 1 else 2
    box.emit("volume", value=box.volume)
    await spin(
        lambda: hass.states.get(player).attributes["volume_level"] * 100 == box.volume
    )


async def start_look(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    player: str,
    path: str,
    reason: str = "mode",
) -> asyncio.Event:
    """Let the box give a reason to look at it, and keep the look waiting.

    It waits where it asks for `path`, until the event returned is set.
    """
    box.emit(reason)
    await heard(hass, box, player)
    gate = box.hold(path)
    freezer.tick(timedelta(seconds=REFRESH_DELAY + 1))
    async_fire_time_changed(hass)
    await spin(lambda: box.waiting)
    return gate


@pytest.fixture
def player(hass: HomeAssistant, box: FakeBox, entry: MockConfigEntry) -> str:
    return entity_id(hass, "media_player", "media_player", box)


async def test_volume_set_at_the_box_shows_at_once(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    reads = box.state_reads()
    box.volume = 55

    box.emit("volume", value=55)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.55)

    assert box.state_reads() == reads


async def test_mute_at_the_box_shows_at_once(
    hass: HomeAssistant, box: FakeBox, player: str
) -> None:
    box.muted = True

    box.emit("mute", value=1)
    await spin(lambda: hass.states.get(player).attributes["is_volume_muted"])

    box.muted = False
    box.emit("mute", value=0)
    await spin(lambda: not hass.states.get(player).attributes["is_volume_muted"])


async def test_channel_switched_at_the_box_shows_without_waiting_for_the_poll(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.channel_id = VOX

    box.emit("zap", channel_id=VOX)
    await settle(
        hass, freezer, lambda: hass.states.get(player).attributes["source"] == "VOX HD"
    )


async def test_volume_set_right_after_a_switch_does_not_hide_the_switch(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.channel_id = VOX
    box.volume = 33

    box.emit("zap", channel_id=VOX)
    box.emit("volume", value=33)
    await settle(
        hass, freezer, lambda: hass.states.get(player).attributes["source"] == "VOX HD"
    )

    assert hass.states.get(player).attributes["volume_level"] == 0.33


async def test_standby_at_the_box_shows_without_waiting_for_the_poll(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.standby = True

    box.emit("standby", value=1)
    await settle(hass, freezer, lambda: hass.states.get(player).state == "off")


async def test_recording_started_at_the_box_shows_without_waiting_for_the_poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    entry: MockConfigEntry,
) -> None:
    recording = entity_id(hass, "binary_sensor", "recording", box)
    assert hass.states.get(recording).state == "off"
    box.recording = True

    box.emit("record-start", channel_id=ZDF)
    await settle(hass, freezer, lambda: hass.states.get(recording).state == "on")


async def test_bouquets_changed_at_the_box_fill_the_source_list_anew(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.bouquets[1][1].append(FakeChannel("ad70040f00012887", "tagesschau24 HD", 4))

    box.emit("bouquets-changed")
    await settle(
        hass,
        freezer,
        lambda: "tagesschau24 HD" in hass.states.get(player).attributes["source_list"],
    )


async def test_guide_data_that_arrives_for_the_channel_fills_in_the_programme(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
) -> None:
    programme, box.current = box.current, None
    entry = entry_for(box, server, **{CONF_SCAN_INTERVAL: 3600})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await listening(hass, freezer, entry)
    sensor = entity_id(hass, "sensor", "program", box)
    assert hass.states.get(sensor).state == "unknown"
    box.current = programme

    # The stream names the channel by the lower part of its id.
    box.emit("epg-updated", channel_id=ZDF[-12:])
    await settle(
        hass, freezer, lambda: hass.states.get(sensor).state == "heute journal"
    )


async def test_guide_data_of_other_channels_is_no_reason_to_ask(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
) -> None:
    box.current = None
    entry = entry_for(box, server, **{CONF_SCAN_INTERVAL: 3600})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await listening(hass, freezer, entry)
    player = entity_id(hass, "media_player", "media_player", box)
    reads = box.state_reads()

    box.emit("epg-updated", channel_id=VOX[-12:])
    # What is sent after it has arrived, so the first has as well.
    box.emit("volume", value=41)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.41)
    await advance(hass, freezer, 5)

    assert box.state_reads() == reads


async def test_guide_data_is_no_reason_to_ask_once_the_programme_is_known(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    player: str,
) -> None:
    """A box keeps collecting guide data, and says so each time."""
    reads = box.state_reads()

    box.emit("epg-updated", channel_id=ZDF[-12:])
    box.emit("volume", value=41)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.41)
    await advance(hass, freezer, 5)

    assert box.state_reads() == reads


async def test_what_does_not_change_the_state_is_no_reason_to_ask(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    player: str,
) -> None:
    reads = box.state_reads()

    box.emit("timer-changed")
    box.emit("settings-changed")
    box.emit("volume", value=41)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.41)
    await advance(hass, freezer, 5)

    assert box.state_reads() == reads


async def test_volume_set_while_the_box_is_being_read_stays(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    reads = box.state_reads()
    # The volume is read before the channel.
    gate = await start_look(hass, freezer, box, player, "/channels/current")

    box.emit("volume", value=55)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.55)
    gate.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert box.state_reads() == reads + 1
    assert hass.states.get(player).attributes["volume_level"] == 0.55


async def test_mute_while_the_box_is_being_read_stays(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    gate = await start_look(hass, freezer, box, player, "/channels/current")

    box.emit("mute", value=1)
    await spin(lambda: hass.states.get(player).attributes["is_volume_muted"])
    gate.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(player).attributes["is_volume_muted"]


async def test_channel_switched_while_the_box_is_being_read_shows_after_it(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    # The signal is read last, after the channel.
    gate = await start_look(hass, freezer, box, player, "/tuner/signal")

    box.channel_id = VOX
    box.emit("zap", channel_id=VOX)
    await heard(hass, box, player)
    # The look takes longer than an announcement is waited after.
    freezer.tick(timedelta(seconds=2 * REFRESH_DELAY))
    async_fire_time_changed(hass)
    for _ in range(100):
        await asyncio.sleep(0)
    gate.set()

    await settle(
        hass, freezer, lambda: hass.states.get(player).attributes["source"] == "VOX HD"
    )


async def test_look_asked_for_while_the_box_is_being_read_waits_on_one_timer(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    entry: MockConfigEntry,
    player: str,
) -> None:
    """Home Assistant 2026.2 keeps a timer that is pending when it sets one."""
    # The channel is read after the volume.
    gate = await start_look(hass, freezer, box, player, "/osd/volume")
    box.channel_id = VOX
    box.emit("zap", channel_id=VOX)
    await heard(hass, box, player)

    gate.set()
    await spin(lambda: hass.states.get(player).attributes["source"] == "VOX HD")
    for _ in range(20):
        await asyncio.sleep(0)

    debouncer = entry.runtime_data._debounced_refresh
    timers = [
        handle
        for handle in get_scheduled_timer_handles(hass.loop)
        if not handle.cancelled()
        and getattr(handle._callback, "__self__", None) is debouncer
    ]
    assert len(timers) == 1
    # The look that was asked for follows.
    reads = box.state_reads()
    await advance(hass, freezer, REFRESH_DELAY + 1)
    await spin(lambda: box.state_reads() == reads + 1)


async def test_bouquets_changed_while_the_lists_are_read_are_read_again(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    # What the box runs on is read after its channel lists.
    gate = await start_look(
        hass, freezer, box, player, "/system/info", "bouquets-changed"
    )

    box.bouquets[1][1].append(TAGESSCHAU24)
    box.emit("bouquets-changed")
    await heard(hass, box, player)
    gate.set()

    await settle(
        hass,
        freezer,
        lambda: "tagesschau24 HD" in hass.states.get(player).attributes["source_list"],
    )


async def test_channel_switched_while_nobody_listened_shows_once_the_stream_is_back(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    reads = box.state_reads()
    box.close_streams()
    # The look that follows the end of the stream is over.
    await settle(
        hass, freezer, lambda: box.state_reads() > reads, step=REFRESH_DELAY + 1
    )
    assert not box.listeners

    box.channel_id = VOX
    await settle(hass, freezer, lambda: box.listeners, step=EVENTS_RETRY_DELAY)

    # Soon after, and not when the stream ends the next time.
    await settle(
        hass,
        freezer,
        lambda: hass.states.get(player).attributes["source"] == "VOX HD",
        step=REFRESH_DELAY + 1,
    )
    assert box.listeners == 1


async def test_bouquets_changed_while_nobody_listened_show_once_the_stream_is_back(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.close_streams()
    await spin(lambda: not box.listeners)

    box.bouquets[1][1].append(TAGESSCHAU24)
    await settle(
        hass,
        freezer,
        lambda: "tagesschau24 HD" in hass.states.get(player).attributes["source_list"],
        step=EVENTS_RETRY_DELAY,
    )


async def test_bouquets_changed_before_the_stream_could_be_opened_show_once_it_is(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
) -> None:
    """A box has a place for a few listeners only."""
    box.overrides["/events"] = (503, "too-many-streams")
    entry = entry_for(box, server, **{CONF_SCAN_INTERVAL: 3600})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)
    reads = box.state_reads()
    # The look that follows the refusal: then the listener waits to ask again.
    await settle(hass, freezer, lambda: box.state_reads() > reads)
    assert len(box.requested("GET /events")) == 1

    box.bouquets[1][1].append(TAGESSCHAU24)
    del box.overrides["/events"]
    await advance(hass, freezer, EVENTS_RETRY_DELAY + 1)
    await listening(hass, freezer, entry)

    # Not later, when a stream that fell silent is opened anew.
    assert len(box.requested("GET /events")) == 2
    assert "tagesschau24 HD" in hass.states.get(player).attributes["source_list"]


async def test_volume_set_while_the_box_wakes_up_stays(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, box: FakeBox, player: str
) -> None:
    box.standby = True
    box.emit("standby")
    await settle(hass, freezer, lambda: hass.states.get(player).state == "off")

    box.standby = False
    box.emit("standby")
    for _ in range(300):
        await asyncio.sleep(0)
    # The volume is read before the channel.
    gate = box.hold("/channels/current")
    freezer.tick(timedelta(seconds=REFRESH_DELAY + 1))
    async_fire_time_changed(hass)
    await spin(lambda: box.waiting)
    box.volume = 55
    box.emit("volume", value=55)
    for _ in range(300):
        await asyncio.sleep(0)
    gate.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(player).attributes["volume_level"] == 0.55


async def test_stream_that_ended_is_opened_again(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    entry: MockConfigEntry,
) -> None:
    box.close_streams()
    await spin(lambda: not entry.runtime_data.listening)
    assert not box.listeners

    await settle(hass, freezer, lambda: box.listeners, step=EVENTS_RETRY_DELAY)

    assert box.listeners == 1
    assert entry.runtime_data.listening
    player = entity_id(hass, "media_player", "media_player", box)
    box.emit("volume", value=12)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.12)


async def test_box_that_was_away_is_found_and_listened_to_before_its_next_poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
    start_box: StartBox,
    player: str,
) -> None:
    port = server.port
    await server.close()
    await settle(hass, freezer, lambda: hass.states.get(player).state == "unavailable")

    await start_box(box, port=port)
    # Far less than the hour after which the box is polled.
    await settle(
        hass,
        freezer,
        lambda: hass.states.get(player).state == "playing" and box.listeners,
        step=EVENTS_RETRY_DELAY,
    )

    box.emit("volume", value=12)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.12)


async def test_box_that_waits_for_a_new_login_is_left_alone(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    entry: MockConfigEntry,
    player: str,
) -> None:
    box.first_password = True
    box.close_streams()
    await settle(hass, freezer, lambda: hass.states.get(player).state == "unavailable")
    assert entry.async_get_active_flows(hass, {"reauth"})

    asked = len(box.requests)
    await stays(
        hass, freezer, lambda: len(box.requests) == asked, step=EVENTS_RETRY_DELAY
    )


async def test_older_box_is_not_asked_for_an_event_stream(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, start_box: StartBox
) -> None:
    older = FakeBox()
    entry = entry_for(older, await start_box(older))
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, freezer, 4 * EVENTS_RETRY_DELAY)

    # Asked once which interface it offers, and never for the stream.
    assert older.unknown_paths == ["/api/v1/session"]


@pytest.fixture
async def unpolled(
    hass: HomeAssistant, box: FakeBox, server: TestServer
) -> MockConfigEntry:
    """A box for which polling is switched off in Home Assistant."""
    entry = entry_for(box, server)
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, pref_disable_polling=True)
    return entry


async def test_box_that_is_not_polled_is_found_again_after_it_was_away(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
    start_box: StartBox,
    unpolled: MockConfigEntry,
) -> None:
    assert await hass.config_entries.async_setup(unpolled.entry_id)
    await hass.async_block_till_done()
    await spin(lambda: box.listeners)
    player = entity_id(hass, "media_player", "media_player", box)
    port = server.port
    await server.close()
    await settle(hass, freezer, lambda: hass.states.get(player).state == "unavailable")

    await start_box(box, port=port)
    await settle(
        hass,
        freezer,
        lambda: hass.states.get(player).state == "playing" and box.listeners,
        step=EVENTS_RETRY_DELAY,
    )

    box.emit("volume", value=12)
    await spin(lambda: hass.states.get(player).attributes["volume_level"] == 0.12)


async def test_box_that_is_not_polled_is_looked_at_again_after_a_look_that_failed(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    unpolled: MockConfigEntry,
) -> None:
    """The stream may stay open while the box does not answer a question."""
    assert await hass.config_entries.async_setup(unpolled.entry_id)
    await hass.async_block_till_done()
    await listening(hass, freezer, unpolled)
    player = entity_id(hass, "media_player", "media_player", box)
    box.overrides["/system/standby"] = 500
    box.emit("mode")
    await settle(hass, freezer, lambda: hass.states.get(player).state == "unavailable")

    del box.overrides["/system/standby"]
    await advance(hass, freezer, EVENTS_RETRY_DELAY + 1)
    await advance(hass, freezer, REFRESH_DELAY + 1)

    assert hass.states.get(player).state == "playing"
    # The stream was open all the time, so it was not its end that helped.
    assert len(box.requested("GET /events")) == 1


async def test_box_that_is_not_polled_and_was_off_at_the_start_is_found(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    server: TestServer,
    start_box: StartBox,
    unpolled: MockConfigEntry,
) -> None:
    port = server.port
    await server.close()
    assert await hass.config_entries.async_setup(unpolled.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", box)
    assert hass.states.get(player).state == "unavailable"

    await start_box(box, port=port)
    await settle(
        hass,
        freezer,
        lambda: hass.states.get(player).state == "playing" and box.listeners,
        step=EVENTS_RETRY_DELAY,
    )


async def test_older_box_that_is_not_polled_is_left_alone(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, start_box: StartBox
) -> None:
    """It is found with its next poll, and polling it is not wanted here."""
    older = FakeBox()
    server = await start_box(older)
    entry = entry_for(older, server)
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, pref_disable_polling=True)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    player = entity_id(hass, "media_player", "media_player", older)
    port = server.port
    await server.close()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(player).state == "unavailable"

    await start_box(older, port=port)
    asked = len(older.requests) + len(older.unknown_paths)
    await stays(
        hass,
        freezer,
        lambda: len(older.requests) + len(older.unknown_paths) == asked,
        step=EVENTS_RETRY_DELAY,
    )


async def test_look_under_way_when_the_box_is_unloaded_does_not_sign_in_again(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    box: FakeBox,
    entry: MockConfigEntry,
    player: str,
) -> None:
    # What the box announces is looked at outside of what Home Assistant
    # ends with the entry.
    gate = await start_look(hass, freezer, box, player, "/channels/current")
    attempts = box.login_attempts

    assert await hass.config_entries.async_unload(entry.entry_id)
    gate.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert box.sessions == {}
    assert box.login_attempts == attempts
    assert not [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING and "neutrino" in record.name
    ]


async def test_nothing_looks_at_the_box_while_it_is_signed_out_of(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    entry: MockConfigEntry,
    player: str,
) -> None:
    box.emit("zap", channel_id=ZDF)
    await heard(hass, box, player)
    gate = box.hold("/logout")
    reads = box.state_reads()

    unload = hass.async_create_task(hass.config_entries.async_unload(entry.entry_id))
    await spin(lambda: box.waiting)
    freezer.tick(timedelta(seconds=REFRESH_DELAY + 1))
    async_fire_time_changed(hass)
    for _ in range(100):
        await asyncio.sleep(0)
    gate.set()

    assert await unload
    assert box.state_reads() == reads
    assert box.sessions == {}
