from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.helpers.entity import EntityCategory

from .cleaning_controls import Mc1808RoomRepeatsNumber, Mc1808ZoneRepeatsNumber
from .const import DOMAIN, SIID_AUDIO
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


class Mc1808Volume(Mc1808Entity, NumberEntity):
    _attr_name = "Volume"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_volume"

    @property
    def native_value(self) -> float | None:
        try:
            return float(self.coordinator.data.get("volume"))
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_AUDIO, 1, int(value))
        await self.coordinator.async_request_refresh()


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        Mc1808Volume(coordinator),
        Mc1808RoomRepeatsNumber(coordinator),
        Mc1808ZoneRepeatsNumber(coordinator),
    ])
