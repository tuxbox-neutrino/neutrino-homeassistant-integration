"""Tests for the client that talks to a box's /control/ interface."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

import aiohttp
import pytest
from aiohttp.test_utils import TestServer

from custom_components.neutrino import link
from custom_components.neutrino.api import (
    NeutrinoAuthError,
    NeutrinoClient,
    NeutrinoConnectionError,
    NeutrinoError,
    NeutrinoRefusedError,
    NeutrinoResponseError,
)

from .fake_box import PNG, FakeBox


@pytest.fixture
def box() -> FakeBox:
    return FakeBox()


@pytest.fixture
async def server(box: FakeBox, socket_enabled: None):
    server = TestServer(box.app())
    await server.start_server()
    yield server
    await server.close()


@pytest.fixture
async def session():
    async with aiohttp.ClientSession() as session:
        yield session


@pytest.fixture
def client(server: TestServer, session: aiohttp.ClientSession) -> NeutrinoClient:
    return NeutrinoClient(session, server.host, server.port)


# -- device info ---------------------------------------------------------


async def test_device_info_names_the_box(client: NeutrinoClient) -> None:
    info = await client.async_get_device_info()

    assert info.vendor == "AX"
    assert info.model == "HD60"
    assert info.arch == "HI3798MV200"
    assert info.mac == "00:11:22:33:44:55"
    assert info.software == "Tuxbox-Neutrino 3.25.1"
    assert info.image == "Tuxbox-OS 4.0.35"
    assert info.name == "AX HD60"


async def test_device_info_without_boxinfo_uses_hwinfo(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.has_boxinfo = False

    info = await client.async_get_device_info()

    assert info.vendor is None
    assert info.model == "AX HD60"
    assert info.arch == "HI3798MV200"
    assert info.name == "AX HD60"


async def test_device_info_ignores_an_empty_mac(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.mac = "00:00:00:00:00:00"

    info = await client.async_get_device_info()

    assert info.mac is None


# -- state ---------------------------------------------------------------


async def test_state_of_a_running_box(client: NeutrinoClient) -> None:
    state = await client.async_get_state()

    assert state.standby is False
    assert state.mode == "tv"
    assert state.volume == 40
    assert state.muted is False
    assert state.recording is False
    assert state.channel is not None
    assert state.channel.id == "b24403f300012b66"
    assert state.channel.name == "ZDF HD"
    assert state.channel.logo == "/share/tuxbox/neutrino/icons/logo/3f300012b66.png"
    assert state.signal == 61
    assert state.snr == 83
    assert state.ber == 0


async def test_state_carries_current_and_next_event(client: NeutrinoClient) -> None:
    state = await client.async_get_state()

    assert state.current is not None
    assert state.current.title == "heute journal"
    assert state.current.subtitle == "Wetter"
    assert state.current.description == "Die Nachrichten des Tages."
    assert state.current.start_clock == "21:45"
    assert state.current.duration_min == 30
    assert state.current.elapsed_min == 10
    assert state.next is not None
    assert state.next.title == "Markus Lanz"
    assert state.next.start_clock == "22:15"
    assert state.next.duration_min == 75
    assert state.next.elapsed_min is None


async def test_state_without_guide_data_has_no_events(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.current = None

    state = await client.async_get_state()

    assert state.channel is not None
    assert state.channel.name == "ZDF HD"
    assert state.current is None
    assert state.next is None


async def test_state_in_standby_asks_only_for_standby_and_recording(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.standby = True
    box.recording = True

    state = await client.async_get_state()

    assert state.standby is True
    assert state.recording is True
    assert state.channel is None
    assert state.volume is None
    assert sorted(box.requests) == ["setmode?status", "standby"]


async def test_state_reads_json_with_invalid_escapes(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.legacy_json = True
    assert box.current is not None
    box.current.subtitle = "Zu Gast im 'Studio'"

    state = await client.async_get_state()

    assert state.current is not None
    assert state.current.subtitle == "Zu Gast im 'Studio'"


async def test_state_when_muted(box: FakeBox, client: NeutrinoClient) -> None:
    box.muted = True

    state = await client.async_get_state()

    assert state.muted is True


# -- errors --------------------------------------------------------------


async def test_wrong_credentials_raise_auth_error(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.username, box.password = "root", "secret"

    with pytest.raises(NeutrinoAuthError):
        await client.async_get_state()


async def test_credentials_are_sent(
    box: FakeBox, server: TestServer, session: aiohttp.ClientSession
) -> None:
    box.username, box.password = "root", "s3cret pässword"
    client = NeutrinoClient(
        session, server.host, server.port, username="root", password="s3cret pässword"
    )

    state = await client.async_get_state()

    assert state.volume == 40


@pytest.fixture
def signed(
    box: FakeBox, server: TestServer, session: aiohttp.ClientSession
) -> NeutrinoClient:
    """A client that knows the login of a box that wants one."""
    box.username, box.password = "root", "s3cret"
    return NeutrinoClient(
        session, server.host, server.port, username="root", password="s3cret"
    )


async def wait_until(condition: Any, seconds: float = 2) -> None:
    """Wait for something another task does over real HTTP."""
    for _ in range(int(seconds / 0.01)):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen in time")


async def test_login_is_sent_with_a_request_after_the_box_asked_for_it(
    box: FakeBox, signed: NeutrinoClient
) -> None:
    state = await signed.async_get_state()

    assert state.volume == 40
    assert box.requests[:2] == ["standby", "standby"]
    # Each request went out without the login first.
    assert box.passwords_seen * 2 == len(box.requests)


async def test_login_is_kept_from_what_else_answers_at_the_address(
    box: FakeBox, signed: NeutrinoClient
) -> None:
    box.stranger = 404

    with pytest.raises(NeutrinoError):
        await signed.async_get_state()
    with pytest.raises(NeutrinoError):
        await signed.async_get_device_info()

    assert box.passwords_seen == 0
    # Each time it was asked once for either interface, and no more.
    assert box.unknown_paths == [
        "/api/v1/session",
        "/control/standby",
        "/api/v1/session",
        "/control/info",
    ]


async def test_login_is_kept_from_what_asks_for_none_the_box_would_take(
    box: FakeBox, signed: NeutrinoClient
) -> None:
    # No box: it does not say that it takes a user name and a password.
    box.stranger = 401

    with pytest.raises(NeutrinoAuthError):
        await signed.async_get_state()

    assert box.passwords_seen == 0


async def test_login_is_kept_from_what_takes_the_address_over(
    box: FakeBox, signed: NeutrinoClient
) -> None:
    await signed.async_get_state()
    seen = box.passwords_seen
    box.stranger = 404

    for _ in range(3):
        with pytest.raises(NeutrinoError):
            await signed.async_get_state()

    assert box.passwords_seen == seen
    box.stranger = None
    assert (await signed.async_get_state()).volume == 40


async def test_requests_that_overlap_are_each_answered_after_the_login(
    box: FakeBox, signed: NeutrinoClient
) -> None:
    gate = box.hold("/control/standby")
    looks = [asyncio.create_task(signed.async_get_state()) for _ in range(2)]
    await wait_until(lambda: box.waiting == 2)

    gate.set()

    assert [state.volume for state in await asyncio.gather(*looks)] == [40, 40]


async def test_command_is_not_sent_with_the_login_once_the_box_was_let_go_of(
    box: FakeBox, signed: NeutrinoClient
) -> None:
    """The box may ask for the login when nobody wants the command any more."""
    await signed.async_get_state()
    gate = box.hold("/control/volume")
    command = asyncio.create_task(signed.async_set_volume(35))
    await wait_until(lambda: box.waiting)

    await signed.async_close()
    gate.set()

    with pytest.raises(NeutrinoError):
        await command
    assert box.volume == 40


async def test_nothing_is_asked_after_the_box_was_let_go_of(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_get_state()
    await client.async_close()
    asked = len(box.requests)

    with pytest.raises(NeutrinoError):
        await client.async_get_state()
    with pytest.raises(NeutrinoError):
        await client.async_set_volume(35)

    assert len(box.requests) == asked
    assert box.volume == 40


async def test_unreachable_box_raises_connection_error(
    session: aiohttp.ClientSession, socket_enabled: None
) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        free_port = sock.getsockname()[1]
    client = NeutrinoClient(session, "127.0.0.1", free_port)

    with pytest.raises(NeutrinoConnectionError):
        await client.async_get_state()


async def test_address_that_is_none_raises_connection_error(
    session: aiohttp.ClientSession,
) -> None:
    client = NeutrinoClient(session, "http://192.0.2.10")

    with pytest.raises(NeutrinoConnectionError):
        await client.async_get_device_info()


async def test_answer_without_end_is_cut_off(
    monkeypatch: pytest.MonkeyPatch, box: FakeBox, client: NeutrinoClient
) -> None:
    monkeypatch.setattr(link, "MAX_ANSWER_BYTES", 1000)
    box.overrides["info"] = "x" * 5000

    with pytest.raises(NeutrinoResponseError):
        await client.async_get_device_info()


async def test_something_else_on_the_port_raises_response_error(
    session: aiohttp.ClientSession, socket_enabled: None
) -> None:
    async def page(_request: aiohttp.web.Request) -> aiohttp.web.Response:
        return aiohttp.web.Response(text="<html>hello</html>", content_type="text/html")

    app = aiohttp.web.Application()
    app.router.add_get("/{tail:.*}", page)
    other = TestServer(app)
    await other.start_server()
    try:
        client = NeutrinoClient(session, other.host, other.port)
        with pytest.raises(NeutrinoResponseError):
            await client.async_get_device_info()
    finally:
        await other.close()


# -- commands ------------------------------------------------------------


async def test_set_volume(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_set_volume(65)

    assert box.volume == 65


async def test_set_volume_is_limited_to_the_scale(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_set_volume(140)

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
    await client.async_zap("aa0004210001ef11")

    assert box.channel_id == "aa0004210001ef11"


async def test_zap_by_name_switches_the_channel(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_zap_by_name("tagesschau24 HD")

    assert box.channel_id == "ad70040f00012887"


async def test_zap_by_unknown_name_is_refused(client: NeutrinoClient) -> None:
    with pytest.raises(NeutrinoRefusedError):
        await client.async_zap_by_name("No such channel")


async def test_command_that_fails_otherwise_is_no_refusal(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.overrides["zapto"] = 500

    with pytest.raises(NeutrinoResponseError) as error:
        await client.async_zap_by_name("ZDF HD")

    assert not isinstance(error.value, NeutrinoRefusedError)


async def test_set_mode(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_set_mode("radio")

    assert box.mode == "radio"


async def test_send_key(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_send_key("KEY_OK")

    assert box.keys == ["KEY_OK"]


async def test_unknown_key_is_refused(box: FakeBox, client: NeutrinoClient) -> None:
    with pytest.raises(NeutrinoRefusedError):
        await client.async_send_key("KEY_UNKNOWN")


async def test_popup_message_keeps_special_characters(
    box: FakeBox, client: NeutrinoClient
) -> None:
    await client.async_send_message("Es klingelt: Tür & Tor? 100%", timeout=15)

    assert box.messages == [("popup", "Es klingelt: Tür & Tor? 100%", "15")]


async def test_message_that_waits_for_ok(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_send_message("Waschmaschine fertig", confirm=True)

    assert box.messages == [("nmsg", "Waschmaschine fertig", "")]


async def test_reboot(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_reboot()

    assert box.rebooted is True


async def test_shutdown(box: FakeBox, client: NeutrinoClient) -> None:
    await client.async_shutdown()

    assert box.shut_down is True


# -- channel lists -------------------------------------------------------


async def test_tv_bouquets(client: NeutrinoClient) -> None:
    bouquets = await client.async_get_bouquets()

    assert [(bouquet.number, bouquet.name) for bouquet in bouquets] == [
        (1, "Favourites"),
        (2, "News"),
    ]


async def test_bouquets_from_json_with_a_trailing_comma(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.legacy_json = True

    bouquets = await client.async_get_bouquets()

    assert [bouquet.name for bouquet in bouquets] == ["Favourites", "News"]


async def test_bouquet_list_of_another_shape_is_empty(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.overrides["getbouquets"] = '{"success": "true", "data": {"bouquets": 1}}'

    assert await client.async_get_bouquets() == []


async def test_channel_list_of_another_shape_is_empty(
    box: FakeBox, client: NeutrinoClient
) -> None:
    box.overrides["getbouquet"] = '{"success": "true", "data": {"channels": "x"}}'

    assert await client.async_get_channels(1) == []


async def test_radio_bouquets(client: NeutrinoClient) -> None:
    bouquets = await client.async_get_bouquets(radio=True)

    assert [(bouquet.number, bouquet.name) for bouquet in bouquets] == [(3, "Radio")]


async def test_channels_of_a_bouquet(client: NeutrinoClient) -> None:
    channels = await client.async_get_channels(2)

    assert [(channel.id, channel.name, channel.number) for channel in channels] == [
        ("ad70040f00012887", "tagesschau24 HD", 4),
        ("b24403f300012b66", "ZDF HD", 5),
    ]
    assert all(channel.radio is False for channel in channels)


async def test_radio_channels_are_marked(client: NeutrinoClient) -> None:
    channels = await client.async_get_channels(3, radio=True)

    assert [channel.name for channel in channels] == ["Bayern 3", "BR24"]
    assert all(channel.radio is True for channel in channels)


# -- pictures ------------------------------------------------------------


async def test_image_is_fetched_from_the_box(client: NeutrinoClient) -> None:
    image = await client.async_get_image(
        "/share/tuxbox/neutrino/icons/logo/3f300012b66.png"
    )

    assert image == (PNG, "image/png")


async def test_missing_image_is_none(client: NeutrinoClient) -> None:
    assert await client.async_get_image("/nowhere/logo.png") is None


async def test_image_path_must_be_a_path_on_the_box(client: NeutrinoClient) -> None:
    assert await client.async_get_image("http://example.org/logo.png") is None
