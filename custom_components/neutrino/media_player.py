"""The media player of a box: power, volume, channels and what is on."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any

from homeassistant.components.media_player import (
    BrowseError,
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import MODE_RADIO, MODE_TV, Channel, NeutrinoError
from .const import DOMAIN
from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator
from .entity import NeutrinoEntity

PARALLEL_UPDATES = 0

# The modes in which the box shows a live channel.
LIVE_MODES = {MODE_TV, MODE_RADIO, "webtv", "webradio"}

VOLUME_STEP = 0.05

# Ids of the media browser: "tv", "radio", "tv/bouquet/<number>" for the
# folders and "tv/<channel id>" for a channel.
_BOUQUET_ID = re.compile(r"(tv|radio)/bouquet/(\d+)")
_CHANNEL_ID = re.compile(r"(?:(tv|radio)/)?([0-9a-fA-F]{8,16})")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeutrinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the media player of a box."""
    async_add_entities([NeutrinoMediaPlayer(entry.runtime_data)])


class NeutrinoMediaPlayer(NeutrinoEntity, MediaPlayerEntity):
    """A Neutrino box as media player."""

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_volume_step = VOLUME_STEP
    _attr_supported_features = (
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

    def __init__(self, coordinator: NeutrinoCoordinator) -> None:
        super().__init__(coordinator, "media_player")
        # Logo paths of the channels the media browser has listed, by id.
        self._logos: dict[str, str] = {}

    # -- state -----------------------------------------------------------

    @property
    def _channel(self) -> Channel | None:
        data = self.coordinator.data
        return data.state.channel if data is not None else None

    @property
    def state(self) -> MediaPlayerState | None:
        data = self.coordinator.data
        if data is None:
            return None
        if data.state.standby:
            return MediaPlayerState.OFF
        if data.state.mode in LIVE_MODES:
            return MediaPlayerState.PLAYING
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        data = self.coordinator.data
        if data is None or data.state.volume is None:
            return None
        return data.state.volume / 100

    @property
    def is_volume_muted(self) -> bool | None:
        data = self.coordinator.data
        return data.state.muted if data is not None else None

    @property
    def source(self) -> str | None:
        channel = self._channel
        return channel.name if channel is not None else None

    @property
    def source_list(self) -> list[str]:
        return list(self.coordinator.channels)

    @property
    def media_content_type(self) -> MediaType | None:
        return MediaType.CHANNEL if self._channel is not None else None

    @property
    def media_content_id(self) -> str | None:
        channel = self._channel
        return channel.id if channel is not None else None

    @property
    def media_channel(self) -> str | None:
        return self.source

    @property
    def media_title(self) -> str | None:
        data = self.coordinator.data
        if data is not None and data.state.current is not None:
            return data.state.current.title
        return self.source

    @property
    def media_duration(self) -> int | None:
        data = self.coordinator.data
        if data is None or data.current_start is None or data.current_end is None:
            return None
        return int((data.current_end - data.current_start).total_seconds())

    # The position is given as "0 at the start of the programme". That pair
    # stays the same for the whole programme, so a poll that finds nothing
    # new writes no new state, and progress bars count on from it.

    @property
    def media_position(self) -> int | None:
        data = self.coordinator.data
        if data is None or data.current_start is None or data.current_end is None:
            return None
        return 0

    @property
    def media_position_updated_at(self) -> datetime | None:
        data = self.coordinator.data
        if data is None or data.current_start is None or data.current_end is None:
            return None
        return data.current_start

    @property
    def media_image_hash(self) -> str | None:
        channel = self._channel
        if channel is None or not channel.logo:
            return None
        return hashlib.sha256(channel.logo.encode("utf-8")).hexdigest()[:16]

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        """Fetch the logo of the running channel from the box."""
        channel = self._channel
        return await self._async_get_logo(channel.logo if channel else None)

    async def _async_get_logo(
        self, path: str | None
    ) -> tuple[bytes | None, str | None]:
        try:
            image = await self.coordinator.client.async_get_image(path)
        except NeutrinoError:
            image = None
        return image if image is not None else (None, None)

    # -- power and volume ------------------------------------------------

    async def async_turn_on(self) -> None:
        """Wake the box from standby."""
        await self.coordinator.async_set_standby(False)

    async def async_turn_off(self) -> None:
        """Send the box to standby."""
        await self.coordinator.async_set_standby(True)

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume, 0..1."""
        level = round(volume * 100)
        await self.coordinator.async_send(
            self.coordinator.client.async_set_volume(level), volume=level
        )

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self.coordinator.async_send(
            self.coordinator.client.async_set_mute(mute), muted=mute
        )

    # -- channels --------------------------------------------------------

    async def _async_zap_by_name(self, name: str) -> None:
        if not await self.coordinator.async_zap_by_name(name):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_channel",
                translation_placeholders={"channel": name},
            )

    async def async_select_source(self, source: str) -> None:
        """Switch to a channel by its name."""
        if (channel := self.coordinator.channels.get(source)) is not None:
            await self.coordinator.async_zap(channel)
        else:
            await self._async_zap_by_name(source)

    async def _async_step(self, step: int) -> None:
        """Switch to the channel before or after the running one."""
        channels = list(self.coordinator.channels.values())
        if not channels:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_channels"
            )
        current = self._channel
        position = next(
            (
                index
                for index, channel in enumerate(channels)
                if current is not None and channel.id == current.id
            ),
            None,
        )
        if position is None:
            target = channels[0] if step > 0 else channels[-1]
        else:
            target = channels[(position + step) % len(channels)]
        await self.coordinator.async_zap(target)

    async def async_media_next_track(self) -> None:
        """Switch to the next channel of the source list."""
        await self._async_step(1)

    async def async_media_previous_track(self) -> None:
        """Switch to the previous channel of the source list."""
        await self._async_step(-1)

    def _known_channel(self, channel_id: str) -> Channel | None:
        for channel in self.coordinator.channels.values():
            if channel.id == channel_id:
                return channel
        return None

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Switch to a channel given by its id or its name."""
        if media_type != MediaType.CHANNEL:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unsupported_media",
                translation_placeholders={"media_type": str(media_type)},
            )
        if (match := _CHANNEL_ID.fullmatch(media_id)) is None:
            await self._async_zap_by_name(media_id)
            return
        mode, channel_id = match.groups()
        channel = self._known_channel(channel_id)
        if channel is None:
            data = self.coordinator.data
            radio = (
                mode == MODE_RADIO
                if mode
                else data is not None and data.state.mode == MODE_RADIO
            )
            channel = Channel(id=channel_id, name=None, radio=radio)
        await self.coordinator.async_zap(channel)

    # -- media browser ---------------------------------------------------

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """List TV and radio, their bouquets, and the channels of a bouquet."""
        try:
            if not media_content_id:
                return self._browse_root()
            if media_content_id in (MODE_TV, MODE_RADIO):
                return await self._async_browse_bouquets(media_content_id)
            if match := _BOUQUET_ID.fullmatch(media_content_id):
                return await self._async_browse_channels(
                    match.group(1), int(match.group(2))
                )
        except NeutrinoError as err:
            raise BrowseError(str(err)) from err
        raise BrowseError(f"Unknown media: {media_content_id}")

    def _browse_root(self) -> BrowseMedia:
        return BrowseMedia(
            media_class=MediaClass.DIRECTORY,
            media_content_id="",
            media_content_type=MediaType.CHANNELS,
            title=self.coordinator.config_entry.title,
            can_play=False,
            can_expand=True,
            children=[
                self._folder(MODE_TV, "TV"),
                self._folder(MODE_RADIO, "Radio"),
            ],
            children_media_class=MediaClass.DIRECTORY,
        )

    @staticmethod
    def _folder(
        content_id: str, title: str, children: list[BrowseMedia] | None = None
    ) -> BrowseMedia:
        return BrowseMedia(
            media_class=MediaClass.DIRECTORY,
            media_content_id=content_id,
            media_content_type=MediaType.CHANNELS,
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
            children_media_class=(
                MediaClass.DIRECTORY if "/" not in content_id else MediaClass.CHANNEL
            ),
        )

    async def _async_browse_bouquets(self, mode: str) -> BrowseMedia:
        bouquets = await self.coordinator.client.async_get_bouquets(
            radio=mode == MODE_RADIO
        )
        return self._folder(
            mode,
            "Radio" if mode == MODE_RADIO else "TV",
            [
                self._folder(f"{mode}/bouquet/{bouquet.number}", bouquet.name)
                for bouquet in bouquets
            ],
        )

    async def _async_browse_channels(self, mode: str, number: int) -> BrowseMedia:
        client = self.coordinator.client
        radio = mode == MODE_RADIO
        title = next(
            (
                bouquet.name
                for bouquet in await client.async_get_bouquets(radio=radio)
                if bouquet.number == number
            ),
            str(number),
        )
        children = []
        for channel in await client.async_get_channels(number, radio=radio):
            content_id = f"{mode}/{channel.id}"
            thumbnail = None
            if channel.logo:
                self._logos[channel.id] = channel.logo
                thumbnail = self.get_browse_image_url(MediaType.CHANNEL, content_id)
            children.append(
                BrowseMedia(
                    media_class=MediaClass.CHANNEL,
                    media_content_id=content_id,
                    media_content_type=MediaType.CHANNEL,
                    title=channel.name or channel.id,
                    can_play=True,
                    can_expand=False,
                    thumbnail=thumbnail,
                )
            )
        return self._folder(f"{mode}/bouquet/{number}", title, children)

    async def async_get_browse_image(
        self,
        media_content_type: MediaType | str,
        media_content_id: str,
        media_image_id: str | None = None,
    ) -> tuple[bytes | None, str | None]:
        """Fetch the logo of a channel the media browser has listed."""
        match = _CHANNEL_ID.fullmatch(media_content_id)
        path = self._logos.get(match.group(2)) if match else None
        return await self._async_get_logo(path)
