"""Select platform for remote climate seat levels."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    REMOTE_SEAT_FRONT_LEVELS,
    REMOTE_SEAT_LEVELS,
    REMOTE_SEAT_REAR_LEVELS,
)
from .entity import MeatPiEntity, async_add_once_reported

if TYPE_CHECKING:
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import MeatPiConfigEntry

PARALLEL_UPDATES = 0


def _seat_select_description(seat: str, levels: tuple[str, ...]) -> SelectEntityDescription:
    return SelectEntityDescription(
        key=f"remote_seat_{seat}",
        translation_key=f"remote_seat_{seat}",
        options=list(levels),
    )


SEAT_SELECT_DESCRIPTIONS = (
    _seat_select_description("driver", REMOTE_SEAT_FRONT_LEVELS),
    _seat_select_description("passenger", REMOTE_SEAT_FRONT_LEVELS),
    _seat_select_description("rear_left", REMOTE_SEAT_REAR_LEVELS),
    _seat_select_description("rear_right", REMOTE_SEAT_REAR_LEVELS),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MeatPiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the seat level selectors for devices with remote commands."""
    coordinator = config_entry.runtime_data.coordinator

    @callback
    def _reports_remote_climate() -> bool:
        status = (coordinator.data or {}).get("status", {})
        return isinstance(status, dict) and "remote_climate_active" in status

    for description in SEAT_SELECT_DESCRIPTIONS:
        async_add_once_reported(
            hass,
            config_entry,
            async_add_entities,
            Platform.SELECT,
            description.key,
            _reports_remote_climate,
            partial(MeatPiRemoteSeatSelectEntity, config_entry, description),
        )


class MeatPiRemoteSeatSelectEntity(MeatPiEntity, SelectEntity, RestoreEntity):
    """Persistent seat level choice for the next remote climate start."""

    def __init__(
        self,
        config_entry: MeatPiConfigEntry,
        entity_description: SelectEntityDescription,
    ) -> None:
        super().__init__(config_entry, entity_description)
        self._attr_current_option = "no_change"

    async def async_added_to_hass(self) -> None:
        """Restore the last chosen level across restarts."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if (
            last_state is not None
            and last_state.state in self.entity_description.options
            and last_state.state in REMOTE_SEAT_LEVELS
        ):
            self._attr_current_option = last_state.state

    async def async_select_option(self, option: str) -> None:
        """Store the chosen level until the next climate start."""
        if option not in self.entity_description.options:
            raise ValueError(f"Invalid seat level: {option}")
        self._attr_current_option = option
        self.async_write_ha_state()

    def _async_handle_event(self, webhook_id: str, data: dict[str, str]) -> None:
        """Seat levels are local choices, not status readings."""

    @callback
    def _handle_coordinator_update(self) -> None:
        """Seat levels are local choices; status updates do not change them."""
        self.async_write_ha_state()
