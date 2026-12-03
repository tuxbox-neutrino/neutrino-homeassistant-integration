"""Tests for the client talking to a box over /api/v1."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import timedelta
from typing import Any

import aiohttp
import pytest
from aiohttp.test_utils import TestServer

from custom_components.neutrino import coreapi
from custom_components.neutrino.api import (
    NeutrinoAuthError,
    NeutrinoBusyError,
    NeutrinoClient,
    NeutrinoConnectionError,
    NeutrinoError,
    NeutrinoHostError,
    NeutrinoPasswordChangeError,
    NeutrinoRefusedError,
    NeutrinoResponseError,
)

from .fake_box import PNG, FakeBox, FakeChannel

USER = "root"
PASSWORD = "correct horse battery"
ZDF = "b24403f300012b66"
VOX = "aa0004210001ef11"
BAYERN3 = "9d2a044d00016e3c"


def control_requests(box: FakeBox) -> list[str]:
    """Return the requests a box saw on its old interface."""
    return [request for request in box.requests if " " not in request]


@pytest.fixture
def box() -> FakeBox:
    return FakeBox(api_v1=True, username=USER, password=PASSWORD, software="2026.12.72")


@pytest.fixture
async def server(box: FakeBox, socket_enabled: None):
    server = TestServer(box.app())
    await server.start_server()
    yield server
    await server.close()


@pytest.fixture
async def session():
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
        yield session


@pytest.fixture
def client(server: TestServer, session: aiohttp.ClientSession) -> NeutrinoClient:
    """A client that knows the login of the box."""
    return NeutrinoClient(
        session, server.host, server.port, username=USER, password=PASSWORD
    )


@pytest.fixture
def reader(server: TestServer, session: aiohttp.ClientSession) -> NeutrinoClient:
    """A client without a login."""
    return NeutrinoClient(session, server.host, server.port)


# -- which interface -----------------------------------------------------


async def test_box_with_api_v1_is_asked_there(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_device_info()
    await client.async_get_state()

    assert client.api == "v1"
    assert control_requests(box) == []


async def test_box_without_api_v1_is_asked_over_control(
    session: aiohttp.ClientSession, socket_enabled: None
) -> None:
    old = FakeBox()
    server = TestServer(old.app())
    await server.start_server()
    try:
        client = NeutrinoClient(session, server.host, server.port)
        state = await client.async_get_state()
    finally:
        await server.close()

    assert client.api == "control"
    assert state.volume == 40
    assert "standby" in control_requests(old)


async def test_interface_is_unknown_before_the_box_answered(
    client: NeutrinoClient,
) -> None:
    assert client.api is None


async def test_interface_is_looked_up_again_after_the_box_was_away(
    box: FakeBox, session: aiohttp.ClientSession, socket_enabled: None
) -> None:
    """A box can come back with other software, such as another boot slot."""
    server = TestServer(box.app())
    await server.start_server()
    client = NeutrinoClient(session, server.host, server.port)
    await client.async_get_state()
    port = server.port
    await server.close()
    with pytest.raises(NeutrinoConnectionError):
        await client.async_get_state()

    old = FakeBox(volume=15)
    server = TestServer(old.app(), port=port)
    await server.start_server()
    try:
        state = await client.async_get_state()
    finally:
        await server.close()

    assert client.api == "control"
    assert state.volume == 15


async def test_box_that_comes_back_with_current_software_is_asked_over_api_v1(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """/control/ still answers there, but tells nothing by itself."""
    box.api_v1 = False
    await client.async_get_state()
    assert client.api == "control"
    box.dropped.add("standby")
    with pytest.raises(NeutrinoConnectionError):
        await client.async_get_state()

    box.dropped.clear()
    box.api_v1 = True
    await client.async_get_state()

    assert client.api == "v1"
    assert client.pushes


async def test_interface_is_looked_up_again_when_the_box_answers_like_older_software(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """The box may be back with other software before anybody missed it."""
    await client.async_get_state()
    box.api_v1 = False
    box.volume = 15

    state = await client.async_get_state()

    assert client.api == "control"
    assert state.volume == 15


async def test_interface_is_unknown_again_when_requests_are_sent_elsewhere(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """Something in front of the box may send every request to its own page."""
    await client.async_get_state()
    box.stranger = 302

    with pytest.raises(NeutrinoError):
        await client.async_get_state()

    assert client.api is None
    box.stranger = None
    assert (await client.async_get_state()).volume == 40
    assert client.api == "v1"


async def test_box_is_not_taken_for_an_older_one_while_something_else_answers(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_state()
    assert client.may_push
    box.stranger = 404

    with pytest.raises(NeutrinoError):
        await client.async_get_state()

    assert client.api is None
    assert client.may_push


async def test_picture_that_is_not_there_does_not_tell_what_software_a_box_has(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_state()
    box.stranger = 404
    with pytest.raises(NeutrinoError):
        await client.async_get_state()

    assert await client.async_get_image("/logo.png") is None
    assert client.may_push


async def test_login_is_kept_from_what_takes_the_address_over(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(30)
    seen = box.passwords_seen
    box.stranger = 404

    for _ in range(2):
        with pytest.raises(NeutrinoError):
            await client.async_get_state()
    with pytest.raises(NeutrinoError):
        await client.async_set_volume(35)

    assert box.passwords_seen == seen


async def test_page_sent_for_a_command_is_no_sign_that_the_box_took_it(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(30)
    box.stranger = 200

    with pytest.raises(NeutrinoError):
        await client.async_send_message("Dinner is ready")
    with pytest.raises(NeutrinoError):
        await client.async_set_volume(35)


@pytest.mark.parametrize(
    "answer",
    [
        (200, "<!DOCTYPE html><html><title>Sign in</title></html>", "text/html"),
        (200, "", "text/plain"),
        (200, '{"status": "ok"}', "application/json"),
        (202, "<!DOCTYPE html><html><title>Sign in</title></html>", "text/html"),
    ],
    ids=["page", "nothing", "other-json", "page-as-taken"],
)
async def test_key_the_box_took_is_not_pressed_again_after_an_answer_from_elsewhere(
    box: FakeBox, client: NeutrinoClient, answer: tuple[int, str, str]
) -> None:
    """Something in front of the box may put its answer in place of the box's."""
    await client.async_get_state()
    box.replaced["/osd/remote/key"] = answer

    with pytest.raises(NeutrinoError):
        await client.async_send_key("KEY_DOWN")

    assert box.keys == ["KEY_DOWN"]


async def test_login_is_kept_from_what_answers_the_session_query_with_a_page(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """A box tells the state of a session also when it has ended it."""
    await client.async_set_volume(30)
    seen = box.passwords_seen
    box.stranger = 200

    with suppress(NeutrinoError):
        await client.async_check_login()

    assert box.passwords_seen == seen


# -- device info ---------------------------------------------------------


async def test_device_info_names_the_box(reader: NeutrinoClient) -> None:
    info = await reader.async_get_device_info()

    assert info.vendor == "AX"
    assert info.model == "HD60"
    assert info.arch == "HI3798MV200"
    assert info.mac == "00:11:22:33:44:55"
    assert info.software == "2026.12.72"
    assert info.image == "Tuxbox-OS 4.0.35"
    assert info.name == "AX HD60"


async def test_mac_is_the_one_of_the_interface_with_an_address(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    """As /control/ names it, so a box keeps its identity on either interface."""
    box.interfaces = [
        {"name": "br-0", "ipv4": "172.18.0.1", "mac": "02:42:00:00:00:01", "up": True},
        {"name": "eth0", "ipv4": "", "mac": "00:11:22:33:44:55", "up": False},
        {"name": "wlan0", "ipv4": "192.0.2.7", "mac": "00:11:22:33:44:66", "up": True},
    ]

    info = await reader.async_get_device_info()

    assert info.mac == "00:11:22:33:44:66"


async def test_device_info_lists_the_network_cards_a_box_is_known_by(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    """Whichever of them has the address at the moment, it is the same box."""
    box.interfaces = [
        {"name": "br-0", "ipv4": "172.18.0.1", "mac": "02:42:00:00:00:01", "up": True},
        {"name": "wlan0", "ipv4": "192.0.2.7", "mac": "00:11:22:33:44:66", "up": True},
        {"name": "eth0", "ipv4": "", "mac": "00:11:22:33:44:55", "up": False},
        {"name": "eth1", "ipv4": "", "mac": "00:00:00:00:00:00", "up": False},
    ]

    info = await reader.async_get_device_info()

    assert info.macs == ("00:11:22:33:44:66", "00:11:22:33:44:55")


async def test_device_info_ignores_an_empty_mac(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.interfaces = [
        {"name": "eth0", "ipv4": "192.0.2.7", "mac": "00:00:00:00:00:00", "up": True},
        {"name": "sit0", "ipv4": "", "mac": "", "up": False},
    ]

    info = await reader.async_get_device_info()

    assert info.mac is None


# -- state ---------------------------------------------------------------


async def test_state_of_a_running_box(reader: NeutrinoClient) -> None:
    state = await reader.async_get_state()

    assert state.standby is False
    assert state.recording is False
    assert state.mode == "tv"
    assert state.volume == 40
    assert state.muted is False
    assert state.channel is not None
    assert state.channel.id == ZDF
    assert state.channel.name == "ZDF HD"
    assert state.channel.radio is False
    assert state.channel.logo == f"/api/v1/channels/{ZDF}/logo"
    assert (state.signal, state.snr, state.ber) == (61, 83, 0)


async def test_state_carries_current_and_next_event_with_their_moments(
    reader: NeutrinoClient,
) -> None:
    state = await reader.async_get_state()

    current, upcoming = state.current, state.next
    assert current is not None
    assert current.title == "heute journal"
    assert current.subtitle == "Wetter"
    assert current.description == "Die Nachrichten des Tages."
    assert current.start is not None
    assert current.end is not None
    assert current.end - current.start == timedelta(minutes=30)
    assert current.start.second == 0
    assert current.start.tzinfo is not None
    assert upcoming is not None
    assert upcoming.title == "Markus Lanz"
    assert upcoming.subtitle == "Talkshow"
    assert upcoming.description is None
    assert upcoming.start == current.end
    assert upcoming.end == current.end + timedelta(minutes=75)


async def test_long_text_of_a_programme_is_asked_for_once(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_state()
    await reader.async_get_state()

    assert len([r for r in box.requests if r.startswith("GET /epg/event")]) == 2


async def test_state_without_guide_data_has_no_events(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.current = None

    state = await reader.async_get_state()

    assert state.channel is not None
    assert state.current is None
    assert state.next is None


async def test_state_in_standby_asks_only_for_standby_and_recording(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.standby = True
    await reader.async_get_state()
    box.requests.clear()

    state = await reader.async_get_state()

    assert state.standby is True
    assert state.recording is False
    assert state.channel is None
    assert state.volume is None
    assert box.requests == ["GET /system/standby", "GET /recordings"]


async def test_state_of_a_box_playing_radio(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.channel_id = BAYERN3
    box.mode = "radio"

    state = await reader.async_get_state()

    assert state.mode == "radio"
    assert state.channel is not None
    assert state.channel.radio is True


async def test_state_when_muted(box: FakeBox, reader: NeutrinoClient) -> None:
    box.muted = True

    state = await reader.async_get_state()

    assert state.muted is True


async def test_state_of_a_recording_box(box: FakeBox, reader: NeutrinoClient) -> None:
    box.recording = True

    state = await reader.async_get_state()

    assert state.recording is True


async def test_timeshift_is_no_recording(box: FakeBox, reader: NeutrinoClient) -> None:
    box.timeshift = True

    state = await reader.async_get_state()

    assert state.recording is False


async def test_channel_without_a_picture_has_no_logo(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.logo_ids = {VOX}

    state = await reader.async_get_state()

    assert state.channel is not None
    assert state.channel.logo is None


async def test_state_without_a_tuner_has_no_signal(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.overrides["/tuner/signal"] = 409

    state = await reader.async_get_state()

    assert state.volume == 40
    assert (state.signal, state.snr, state.ber) == (None, None, None)


# -- signing in ----------------------------------------------------------


async def test_reading_from_the_home_network_needs_no_sign_in(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_device_info()
    await reader.async_get_state()

    assert box.login_attempts == 0


async def test_login_is_missing_for_a_box_that_wants_one_for_commands(
    reader: NeutrinoClient, client: NeutrinoClient
) -> None:
    await reader.async_get_state()
    await client.async_get_state()

    assert reader.login_needed is True
    assert client.login_needed is False


async def test_command_without_a_login_raises_auth_error(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    with pytest.raises(NeutrinoAuthError):
        await reader.async_set_volume(55)

    assert box.volume == 40


async def test_client_signs_in_once(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_get_state()
    await client.async_set_volume(55)
    await client.async_set_mute(True)

    assert box.volume == 55
    assert box.login_attempts == 1
    assert len(box.sessions) == 1


async def test_wrong_password_raises_auth_error_and_is_not_tried_again(
    box: FakeBox, server: TestServer, session: aiohttp.ClientSession
) -> None:
    """Wrong sign-ins make the box slow down everybody's."""
    client = NeutrinoClient(
        session, server.host, server.port, username=USER, password="wrong"
    )

    with pytest.raises(NeutrinoAuthError):
        await client.async_get_state()
    with pytest.raises(NeutrinoAuthError):
        await client.async_set_volume(55)

    assert box.login_attempts == 1


async def test_client_signs_in_again_when_its_session_ran_out(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(55)
    box.sessions.clear()

    await client.async_set_volume(60)

    assert box.volume == 60
    assert box.login_attempts == 2


async def test_session_the_box_ended_is_opened_again_when_asked_to_check(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """Reading goes on without a session, so nothing else shows it is gone."""
    await client.async_get_state()
    box.end_sessions()

    await client.async_get_state()
    assert box.login_attempts == 1
    await client.async_check_login()

    assert box.login_attempts == 2
    assert len(box.sessions) == 1


async def test_check_of_a_session_that_stands_does_not_sign_in_again(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_state()

    await client.async_check_login()

    assert box.login_attempts == 1


async def test_password_changed_at_the_box_shows_when_asked_to_check(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_state()
    box.password = "another one"
    box.end_sessions()

    with pytest.raises(NeutrinoAuthError):
        await client.async_check_login()
    with pytest.raises(NeutrinoAuthError):
        await client.async_get_state()


async def test_check_without_a_login_asks_nothing(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_state()
    asked = len(box.requests)

    await reader.async_check_login()

    assert len(box.requests) == asked


async def test_closing_signs_out(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_get_state()
    assert len(box.sessions) == 1

    await client.async_close()

    assert box.sessions == {}


async def test_closing_without_a_session_asks_nothing(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_state()
    asked = len(box.requests)

    await reader.async_close()

    assert len(box.requests) == asked


async def test_closing_while_the_box_is_away_is_no_error(
    server: TestServer, client: NeutrinoClient
) -> None:
    await client.async_get_state()
    await server.close()

    await client.async_close()


async def test_first_password_raises_password_change_error(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.first_password = True

    with pytest.raises(NeutrinoPasswordChangeError):
        await client.async_get_state()
    with pytest.raises(NeutrinoPasswordChangeError):
        await client.async_get_state()

    assert box.login_attempts == 1


async def test_box_that_puts_sign_ins_off_is_left_alone_for_that_time(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.busy_logins = 1

    with pytest.raises(NeutrinoBusyError):
        await client.async_get_state()
    with pytest.raises(NeutrinoBusyError):
        await client.async_get_state()

    assert box.login_attempts == 1


async def test_reading_from_elsewhere_needs_a_sign_in(
    box: FakeBox, reader: NeutrinoClient, client: NeutrinoClient
) -> None:
    box.lan_read = False

    with pytest.raises(NeutrinoAuthError):
        await reader.async_get_state()
    state = await client.async_get_state()

    assert state.volume == 40


async def test_box_asked_under_a_name_it_does_not_go_by(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.host_refused = True

    with pytest.raises(NeutrinoHostError):
        await reader.async_get_device_info()


# -- commands ------------------------------------------------------------


async def test_set_volume(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_set_volume(55)

    assert box.volume == 55


async def test_set_volume_is_limited_to_the_scale(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(250)

    assert box.volume == 100


async def test_mute_and_unmute(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_set_mute(True)
    assert box.muted is True

    await client.async_set_mute(False)
    assert box.muted is False


async def test_standby_on_and_off(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_set_standby(True)
    assert box.standby is True

    await client.async_set_standby(False)
    assert box.standby is False


async def test_zap_switches_the_channel(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_zap(VOX)

    assert box.channel_id == VOX


async def test_zap_wakes_the_box_and_changes_to_radio(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.standby = True

    await client.async_zap(BAYERN3, radio=True)

    assert box.standby is False
    assert box.channel_id == BAYERN3
    assert box.mode == "radio"
    assert not [r for r in box.requests if r.startswith("POST /mode")]


async def test_zap_to_an_unknown_channel_is_refused(client: NeutrinoClient) -> None:
    with pytest.raises(NeutrinoRefusedError) as refusal:
        await client.async_zap("1234567890abcdef")

    assert refusal.value.code == "no-such-channel"


async def test_zap_by_name_finds_the_channel_in_the_whole_list(
    monkeypatch: pytest.MonkeyPatch, box: FakeBox, client: NeutrinoClient
) -> None:
    monkeypatch.setattr(coreapi, "PAGE_SIZE", 2)

    await client.async_zap_by_name("tagesschau24 HD")

    assert box.channel_id == "ad70040f00012887"


async def test_zap_by_name_finds_a_radio_channel(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_zap_by_name("BR24")

    assert box.channel_id == "9d2a044d00016e42"
    assert box.mode == "radio"


async def test_zap_by_unknown_name_is_refused(
    box: FakeBox, client: NeutrinoClient
) -> None:
    with pytest.raises(NeutrinoRefusedError):
        await client.async_zap_by_name("No Such Channel")

    assert box.channel_id == ZDF


async def test_set_mode(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_set_mode("radio")

    assert box.mode == "radio"


async def test_send_key(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_send_key("KEY_OK")

    assert box.keys == ["KEY_OK"]


async def test_unknown_key_is_refused(box: FakeBox, client: NeutrinoClient) -> None:
    with pytest.raises(NeutrinoRefusedError):
        await client.async_send_key("KEY_UNKNOWN")

    assert box.keys == []


async def test_popup_message_keeps_special_characters(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_send_message("Wäsche fertig & 100% trocken?")

    assert box.messages == [("popup", "Wäsche fertig & 100% trocken?", "")]


async def test_message_that_waits_for_ok(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_send_message("Doorbell", confirm=True)

    assert box.messages == [("nmsg", "Doorbell", "")]


async def test_message_is_cut_to_what_the_box_takes(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_send_message("ä" * 3000)

    assert box.messages == [("popup", "ä" * 2048, "")]


async def test_reboot(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_reboot()

    assert box.rebooted is True


async def test_shutdown(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_shutdown()

    assert box.shut_down is True


async def test_command_the_box_cannot_carry_out_is_no_refusal(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.overrides["/osd/mute"] = 500

    with pytest.raises(coreapi.NeutrinoResponseError) as failure:
        await client.async_set_mute(True)

    assert not isinstance(failure.value, NeutrinoRefusedError)


# -- bouquets and channels -----------------------------------------------


async def test_tv_bouquets(reader: NeutrinoClient) -> None:
    bouquets = await reader.async_get_bouquets()

    assert [(bouquet.number, bouquet.name) for bouquet in bouquets] == [
        (1, "Favourites"),
        (2, "News"),
    ]


async def test_radio_bouquets(reader: NeutrinoClient) -> None:
    bouquets = await reader.async_get_bouquets(radio=True)

    assert [(bouquet.number, bouquet.name) for bouquet in bouquets] == [(3, "Radio")]
    assert bouquets[0].radio is True


async def test_hidden_bouquets_are_left_out(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    box.hidden_bouquets = {1}

    bouquets = await reader.async_get_bouquets()

    assert [bouquet.name for bouquet in bouquets] == ["News"]


async def test_bouquets_of_the_user_only(box: FakeBox, reader: NeutrinoClient) -> None:
    box.provider_bouquets = {1}

    bouquets = await reader.async_get_bouquets(user_only=True)

    assert [bouquet.name for bouquet in bouquets] == ["News"]


async def test_channels_of_a_bouquet_are_read_page_by_page(
    monkeypatch: pytest.MonkeyPatch, box: FakeBox, reader: NeutrinoClient
) -> None:
    monkeypatch.setattr(coreapi, "PAGE_SIZE", 2)
    box.logo_ids = {VOX}

    channels = await reader.async_get_channels(1)

    assert [(channel.number, channel.name) for channel in channels] == [
        (1, "Das Erste HD"),
        (2, "ZDF HD"),
        (3, "VOX HD"),
    ]
    assert [channel.logo for channel in channels] == [
        None,
        None,
        f"/api/v1/channels/{VOX}/logo",
    ]
    assert not any(channel.radio for channel in channels)


async def test_radio_channels_are_marked(reader: NeutrinoClient) -> None:
    channels = await reader.async_get_channels(3, radio=True)

    assert [channel.name for channel in channels] == ["Bayern 3", "BR24"]
    assert all(channel.radio for channel in channels)


async def test_list_of_pictures_is_asked_for_once(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_channels(1)
    await reader.async_get_channels(2)
    await reader.async_get_state()

    assert len([r for r in box.requests if r.startswith("GET /channels/logos")]) == 1


async def test_image_is_fetched_from_the_box(reader: NeutrinoClient) -> None:
    image = await reader.async_get_image(f"/api/v1/channels/{ZDF}/logo")

    assert image == (PNG, "image/png")


async def test_missing_image_is_none(box: FakeBox, reader: NeutrinoClient) -> None:
    box.logo_ids = set()

    assert await reader.async_get_image(f"/api/v1/channels/{ZDF}/logo") is None


async def test_sign_out_reaches_the_box_after_a_request_that_got_no_answer(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(30)
    box.dropped.add("/system/standby")
    with pytest.raises(NeutrinoConnectionError):
        await client.async_get_state()
    box.dropped.clear()

    await client.async_close()

    assert box.sessions == {}


async def test_nothing_signs_in_again_after_signing_out(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(30)
    await client.async_close()

    with pytest.raises(NeutrinoError):
        await client.async_get_state()
    with pytest.raises(NeutrinoError):
        await client.async_set_volume(35)

    assert box.sessions == {}
    assert box.requests.count("POST /login") == 1
    assert box.volume == 30


async def test_session_the_box_opens_while_it_is_signed_out_of_is_closed_again(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """Signing out may come while the box is answering a sign-in."""
    gate = box.hold("/login", after=True)
    command = asyncio.create_task(client.async_set_volume(30))
    await wait_until(lambda: box.waiting)

    leaving = asyncio.create_task(client.async_close())
    await asyncio.sleep(0.05)
    gate.set()
    await leaving

    with pytest.raises(NeutrinoError):
        await command
    assert box.sessions == {}
    assert box.volume == 40


async def test_session_the_box_opens_for_a_request_that_was_given_up_is_closed_again(
    box: FakeBox, client: NeutrinoClient
) -> None:
    """Who asked may be stopped while the box is answering the sign-in."""
    gate = box.hold("/login", after=True)
    command = asyncio.create_task(client.async_set_volume(30))
    await wait_until(lambda: box.waiting)

    command.cancel()
    await asyncio.wait({command})
    gate.set()
    await client.async_close()

    assert box.sessions == {}
    assert box.volume == 40


async def test_session_opened_for_a_request_that_was_given_up_serves_the_next_one(
    box: FakeBox, client: NeutrinoClient
) -> None:
    gate = box.hold("/login", after=True)
    command = asyncio.create_task(client.async_set_volume(30))
    await wait_until(lambda: box.waiting)
    command.cancel()
    await asyncio.wait({command})
    gate.set()

    await client.async_set_volume(35)

    assert box.requests.count("POST /login") == 1
    assert len(box.sessions) == 1
    assert box.volume == 35


async def test_request_under_way_while_signing_out_does_not_sign_in_again(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(30)
    gate = box.hold("/osd/volume")
    command = asyncio.create_task(client.async_set_volume(35))
    await wait_until(lambda: box.waiting)

    await client.async_close()
    gate.set()

    # The box does not know the session any more and says so.
    with pytest.raises(NeutrinoError):
        await command
    assert box.requests.count("POST /login") == 1
    assert box.sessions == {}
    assert box.volume == 30


async def test_nothing_is_asked_after_signing_out(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_state()
    await reader.async_close()
    asked = len(box.requests)

    async def on_event(name: str, data: dict[str, Any]) -> None:
        raise AssertionError(name)

    with pytest.raises(NeutrinoError):
        await reader.async_get_state()
    with pytest.raises(NeutrinoError):
        await asyncio.wait_for(reader.async_listen(on_event), 2)

    assert len(box.requests) == asked


async def test_nothing_is_asked_by_a_client_that_signed_out_before_it_asked(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_close()

    with pytest.raises(NeutrinoError):
        await reader.async_get_state()

    assert box.requests == []


# -- events --------------------------------------------------------------


async def wait_until(condition: Any, seconds: float = 2) -> None:
    """Wait for something another task does over real HTTP."""
    for _ in range(int(seconds / 0.01)):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen in time")


async def test_box_with_api_v1_tells_what_changes(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_state()
    seen: list[tuple[str, dict[str, Any]]] = []

    async def on_event(name: str, data: dict[str, Any]) -> None:
        seen.append((name, data))

    assert reader.pushes is True
    listener = asyncio.create_task(reader.async_listen(on_event))
    await wait_until(lambda: box.listeners)
    box.emit("volume", value=30)
    box.emit("zap", channel_id=VOX)
    await wait_until(lambda: len(seen) == 2)
    box.close_streams()
    await asyncio.wait_for(listener, 2)

    assert seen == [
        ("volume", {"channel_id": "0", "value": 30, "text": ""}),
        ("zap", {"channel_id": VOX, "value": 0, "text": ""}),
    ]


async def test_stream_tells_when_it_is_open(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    """From then on nothing the box announces is lost."""
    await reader.async_get_state()
    seen: list[str] = []

    async def on_event(name: str, data: dict[str, Any]) -> None:
        seen.append(name)

    async def on_open() -> None:
        seen.append(f"open with {box.listeners} listening")

    listener = asyncio.create_task(reader.async_listen(on_event, on_open))
    await wait_until(lambda: seen)
    box.emit("zap", channel_id=VOX)
    await wait_until(lambda: len(seen) == 2)
    box.close_streams()
    await asyncio.wait_for(listener, 2)

    assert seen == ["open with 1 listening", "zap"]


async def test_page_sent_for_the_event_stream_is_no_stream(
    box: FakeBox, reader: NeutrinoClient
) -> None:
    await reader.async_get_state()
    seen: list[str] = []

    async def on_event(name: str, data: dict[str, Any]) -> None:
        seen.append(name)

    async def on_open() -> None:
        seen.append("open")

    box.stranger = 200
    with pytest.raises(NeutrinoError):
        await asyncio.wait_for(reader.async_listen(on_event, on_open), 2)

    assert seen == []


async def test_box_without_api_v1_tells_nothing(
    session: aiohttp.ClientSession, socket_enabled: None
) -> None:
    old = FakeBox()
    server = TestServer(old.app())
    await server.start_server()
    try:
        client = NeutrinoClient(session, server.host, server.port)
        await client.async_get_state()

        async def on_event(name: str, data: dict[str, Any]) -> None:
            raise AssertionError(name)

        await asyncio.wait_for(client.async_listen(on_event), 2)
    finally:
        await server.close()

    assert client.pushes is False


async def test_box_with_no_place_for_a_stream_keeps_its_session(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_state()
    box.overrides["/events"] = (503, "too-many-streams")

    async def on_event(name: str, data: dict[str, Any]) -> None:
        raise AssertionError(name)

    for _ in range(3):
        with pytest.raises(NeutrinoResponseError):
            await client.async_listen(on_event)
        await client.async_check_login()
        await client.async_set_volume(40)

    assert len(box.sessions) == 1
    assert box.requests.count("POST /login") == 1


async def test_stream_refused_for_an_ended_session_opens_after_signing_in(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.lan_read = False
    await client.async_get_state()
    box.end_sessions()
    seen: list[str] = []

    async def on_event(name: str, data: dict[str, Any]) -> None:
        seen.append(name)

    with pytest.raises(NeutrinoResponseError):
        await client.async_listen(on_event)
    await client.async_check_login()
    listener = asyncio.create_task(client.async_listen(on_event))
    await wait_until(lambda: box.listeners)
    box.emit("zap", channel_id=VOX)
    await wait_until(lambda: seen)
    box.close_streams()
    await asyncio.wait_for(listener, 2)

    assert seen == ["zap"]
    assert len(box.sessions) == 1


async def test_switching_by_name_tells_an_unknown_name_from_a_refusal(
    box: FakeBox, client: NeutrinoClient
) -> None:
    with pytest.raises(NeutrinoRefusedError) as unknown:
        await client.async_zap_by_name("No such channel")
    box.overrides["/zap"] = (409, "recording-holds-tuner")
    with pytest.raises(NeutrinoRefusedError) as held:
        await client.async_zap_by_name("VOX HD")

    assert unknown.value.code == "no-such-channel"
    assert held.value.code == "recording-holds-tuner"


async def test_more_channels_than_a_page_holds(
    monkeypatch: pytest.MonkeyPatch, box: FakeBox, reader: NeutrinoClient
) -> None:
    monkeypatch.setattr(coreapi, "PAGE_SIZE", 3)
    box.bouquets[1][1].extend(
        FakeChannel(f"c0de0000000000{number:02x}", f"Channel {number}", number)
        for number in range(4, 11)
    )

    channels = await reader.async_get_channels(1)

    assert len(channels) == 10
    assert channels[-1].name == "Channel 10"
