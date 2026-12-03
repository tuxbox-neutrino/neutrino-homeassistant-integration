"""Shows messages on the TV a box is connected to."""

from __future__ import annotations

from homeassistant.components.notify import NotifyEntity, NotifyEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NeutrinoConfigEntry, NeutrinoCoordinator
from .entity import NeutrinoEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeutrinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the message target of a box."""
    async_add_entities([NeutrinoNotify(entry.runtime_data)])


class NeutrinoNotify(NeutrinoEntity, NotifyEntity):
    """Shows text on the TV. A box in standby shows nothing."""

    _attr_name = None
    _attr_supported_features = NotifyEntityFeature.TITLE

    def __init__(self, coordinator: NeutrinoCoordinator) -> None:
        super().__init__(coordinator, "notify")

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Show a popup that disappears by itself."""
        await self.async_send_box_message(f"{title}\n{message}" if title else message)

    async def async_send_box_message(
        self,
        message: str,
        timeout: int | None = None,  # noqa: ASYNC109
        confirm: bool = False,
    ) -> None:
        """Show a popup, or with `confirm` a message that waits to be closed.

        `timeout` is the number of seconds the box shows the text.
        """
        await self.coordinator.async_send(
            self.coordinator.client.async_send_message(
                message, timeout=timeout, confirm=confirm
            )
        )
