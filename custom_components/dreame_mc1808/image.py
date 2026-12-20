from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


class Mc1808MapImage(Mc1808Entity, ImageEntity):
    """Room map from Xiaomi Cloud, wired through the CoordinatorEntity lifecycle."""

    _attr_name = "Map"
    _attr_content_type = "image/png"
    _attr_entity_registry_enabled_default = True
    _attr_icon = "mdi:map"
    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, coordinator: Mc1808Coordinator) -> None:
        Mc1808Entity.__init__(self, coordinator)
        ImageEntity.__init__(self, hass)
        self._attr_unique_id = f"{coordinator.device_uid}_map_image"

    @property
    def device_info(self):
        return self.coordinator.device_info

    @property
    def available(self) -> bool:
        return self.coordinator.direct_map.snapshot is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        snapshot = self.coordinator.direct_map.snapshot
        if snapshot:
            self._attr_image_last_updated = snapshot.fetched_at
        super()._handle_coordinator_update()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        snapshot = self.coordinator.direct_map.snapshot
        if snapshot:
            self._attr_image_last_updated = snapshot.fetched_at
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        snapshot = self.coordinator.direct_map.snapshot
        return snapshot.image if snapshot is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, object | None]:
        snapshot = self.coordinator.direct_map.snapshot
        direct_map = self.coordinator.direct_map
        attrs: dict[str, object | None] = {
            "source": "direct_cloud" if snapshot else None,
            "last_map_request": getattr(self.coordinator, "last_map_request", None),
            "map_error": direct_map.last_error,
            "last_robot_position": direct_map.last_robot_position,
            "last_robot_position_updated_at": (
                direct_map.last_robot_position_updated_at.isoformat()
                if direct_map.last_robot_position_updated_at is not None
                else None
            ),
            "last_robot_map_position": direct_map.last_robot_map_position,
            "last_robot_map_position_updated_at": (
                direct_map.last_robot_map_position_updated_at.isoformat()
                if direct_map.last_robot_map_position_updated_at is not None
                else None
            ),
        }
        if snapshot:
            coordinator_data = self.coordinator.data or {}
            attrs.update({
                "map_name": snapshot.map_name,
                "rooms": snapshot.rooms,
                "room_count": len(snapshot.rooms),
                "vacuum_position": snapshot.vacuum_position,
                "charger": snapshot.charger,
                "map_fetched_at": snapshot.fetched_at.isoformat(),
                "calibration_points": snapshot.calibration_points,
                "movement_trail": coordinator_data.get(
                    "movement_trail",
                    self.coordinator.direct_map.movement_trail,
                ),
                "movement_trail_session": coordinator_data.get(
                    "movement_trail_session",
                    self.coordinator.direct_map.movement_trail_session,
                ),
            })
        return attrs


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Mc1808MapImage(hass, coordinator)])
