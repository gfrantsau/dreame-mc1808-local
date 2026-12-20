from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity

from .const import DOMAIN
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


class Mc1808WaterTankSensor(Mc1808Entity, BinarySensorEntity):
    _attr_name = "Water tank"
    _attr_icon = "mdi:water"

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_water_tank"

    @property
    def is_on(self) -> bool:
        try:
            return int(self.coordinator.data.get("water_box")) == 1
        except (TypeError, ValueError):
            return False


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Mc1808WaterTankSensor(coordinator)])
