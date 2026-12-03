"""Tests for the sensors of a box."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import advance, control_only, entity_id
from .fake_box import FakeBox


async def test_channel_sensor(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    sensor = entity_id(hass, "sensor", "channel", box)

    assert sensor == "sensor.ax_hd60_channel"
    assert hass.states.get(sensor).state == "ZDF HD"


async def test_program_sensor_tells_what_is_on_and_until_when(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    # The box says: started at 21:45 its time, 10 of 30 minutes have passed.
    freezer.move_to("2026-11-20 20:55:40+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "program", box))

    assert state.state == "heute journal"
    assert state.attributes["subtitle"] == "Wetter"
    assert state.attributes["description"] == "Die Nachrichten des Tages."
    assert state.attributes["start"] == datetime(2026, 11, 20, 20, 45, tzinfo=UTC)
    assert state.attributes["end"] == datetime(2026, 11, 20, 21, 15, tzinfo=UTC)


async def test_next_program_sensor(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    freezer.move_to("2026-11-20 20:55:40+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "next_program", box))

    assert state.state == "Markus Lanz"
    assert state.attributes["subtitle"] == "Talkshow"
    assert state.attributes["start"] == datetime(2026, 11, 20, 21, 15, tzinfo=UTC)
    assert state.attributes["end"] == datetime(2026, 11, 20, 22, 30, tzinfo=UTC)


@control_only
async def test_next_program_after_a_gap_starts_at_its_own_time(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    assert box.next is not None
    box.next.start = "00:20"  # after midnight, long after the current one ends
    freezer.move_to("2026-11-20 20:55:40+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "next_program", box))

    assert state.attributes["start"] == datetime(2026, 11, 20, 23, 20, tzinfo=UTC)


async def test_sensors_know_nothing_while_the_box_is_in_standby(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    loaded_entry: MockConfigEntry,
) -> None:
    box.standby = True

    await advance(hass, freezer, 10)

    for key in ("channel", "program", "next_program"):
        assert hass.states.get(entity_id(hass, "sensor", key, box)).state == "unknown"


async def test_channel_without_guide_data_has_no_program(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    box.current = None
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "program", box))

    assert state.state == "unknown"
    assert "start" not in state.attributes


async def test_very_long_title_is_cut_to_what_a_state_can_hold(
    hass: HomeAssistant, box: FakeBox, config_entry: MockConfigEntry
) -> None:
    assert box.current is not None
    box.current.title = "x" * 300
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "program", box))

    assert state.state == "x" * 254 + "…"


@control_only
@pytest.mark.parametrize(
    "now", ["2026-11-20 20:54:57+00:00", "2026-11-20 20:56:03+00:00"]
)
async def test_start_holds_when_the_clocks_differ_a_little(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
    now: str,
) -> None:
    # The box says: started at a quarter to, 10 minutes ago. By the clock of
    # Home Assistant that was a little less than 10 or more than 11 minutes ago.
    freezer.move_to(now)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "program", box))

    assert state.attributes["start"] == datetime(2026, 11, 20, 20, 45, tzinfo=UTC)
    assert state.attributes["end"] == datetime(2026, 11, 20, 21, 15, tzinfo=UTC)


@control_only
async def test_start_is_counted_back_when_the_clock_of_the_box_does_not_fit(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    # A box in a time zone half an hour off names another minute of the hour.
    assert box.current is not None
    box.current.start = "21:15"
    freezer.move_to("2026-11-20 20:55:40+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "program", box))

    assert state.attributes["start"] == datetime(2026, 11, 20, 20, 45, tzinfo=UTC)


@control_only
@pytest.mark.parametrize(
    ("now", "current", "upcoming", "expected"),
    [
        # Summer time ends: 02:15 comes a second time, 45 minutes after 02:30.
        ("2026-10-25 00:40:20+00:00", "02:30", "02:15", (2026, 10, 25, 1, 15)),
        # Summer time starts: 03:10 comes 25 minutes after 01:45.
        ("2026-03-29 00:55:20+00:00", "01:45", "03:10", (2026, 3, 29, 1, 10)),
    ],
)
async def test_next_start_in_the_night_the_clocks_change(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
    now: str,
    current: str,
    upcoming: str,
    expected: tuple[int, ...],
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    assert box.current is not None
    assert box.next is not None
    box.current.start, box.next.start = current, upcoming
    freezer.move_to(now)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id(hass, "sensor", "next_program", box))

    assert state.attributes["start"] == datetime(*expected, tzinfo=UTC)


@control_only
async def test_start_time_that_is_none_is_no_crash(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    box: FakeBox,
    config_entry: MockConfigEntry,
) -> None:
    assert box.current is not None
    assert box.next is not None
    box.current.start, box.next.start = "99:99", "24:60"
    freezer.move_to("2026-11-20 20:55:40+00:00")
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    program = hass.states.get(entity_id(hass, "sensor", "program", box))
    upcoming = hass.states.get(entity_id(hass, "sensor", "next_program", box))

    assert program.attributes["start"] == datetime(2026, 11, 20, 20, 45, tzinfo=UTC)
    # Without usable clock times the next one starts when this one ends.
    assert upcoming.attributes["start"] == datetime(2026, 11, 20, 21, 15, tzinfo=UTC)


async def test_signal_sensors_are_off_unless_wanted(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    registry = er.async_get(hass)

    for key in ("signal", "snr", "ber"):
        entry = registry.async_get(entity_id(hass, "sensor", key, box))
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert entry.entity_category == "diagnostic"


async def test_signal_sensors_report_the_tuner_once_enabled(
    hass: HomeAssistant, box: FakeBox, loaded_entry: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    ids = {key: entity_id(hass, "sensor", key, box) for key in ("signal", "snr", "ber")}
    for sensor in ids.values():
        registry.async_update_entity(sensor, disabled_by=None)

    await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()

    signal = hass.states.get(ids["signal"])
    snr = hass.states.get(ids["snr"])
    assert (signal.state, signal.attributes["unit_of_measurement"]) == ("61", "%")
    assert (snr.state, snr.attributes["unit_of_measurement"]) == ("83", "%")
    assert hass.states.get(ids["ber"]).state == "0"
