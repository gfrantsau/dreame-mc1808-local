from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.helpers.entity import EntityCategory

from .cleaning_controls import Mc1808RoomIdsText, Mc1808ZoneCoordinatesText
from .const import DOMAIN, SIID_CLEAN
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


class Mc1808ScheduleText(Mc1808Entity, TextEntity):
    _attr_name = "Schedule (raw)"
    _attr_mode = TextMode.TEXT
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_max = 2048

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_schedule_raw"

    @property
    def native_value(self) -> str:
        # timer is a read/write property. Empty is a valid state meaning no schedule.
        return str(self.coordinator.data.get("schedule") or "")

    async def async_set_value(self, value: str) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 5, value)
        await self.coordinator.async_request_refresh()


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        Mc1808ScheduleText(coordinator),
        Mc1808RoomIdsText(coordinator),
        Mc1808ZoneCoordinatesText(coordinator),
    ])
