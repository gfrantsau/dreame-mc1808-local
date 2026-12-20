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
    def is_on(self) -> bool | None:
        try:
            value = int(self.coordinator.data.get("water_box"))
        except (TypeError, ValueError):
            return None
        if value not in (0, 1):
            return None
        return value == 1


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Mc1808WaterTankSensor(coordinator)])
