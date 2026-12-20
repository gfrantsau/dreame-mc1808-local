from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.entity import EntityCategory

from .const import CLEAN_MODES, DOMAIN, SIID_CLEAN, WATER_LEVELS
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


class Mc1808WaterSelect(Mc1808Entity, SelectEntity):
    _attr_name = "Water level"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(WATER_LEVELS.values())

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_water_level"

    @property
    def current_option(self) -> str | None:
        try:
            return WATER_LEVELS.get(int(self.coordinator.data.get("water_level")))
        except (TypeError, ValueError):
            return None

    async def async_select_option(self, option: str) -> None:
        reverse = {v: k for k, v in WATER_LEVELS.items()}
        if option not in reverse:
            raise ValueError(f"Unsupported water level: {option}")
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 20, reverse[option])
        await self.coordinator.async_request_refresh()


class Mc1808CleaningModeSelect(Mc1808Entity, SelectEntity):
    _attr_name = "Cleaning mode"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(CLEAN_MODES.values())

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_cleaning_mode"

    @property
    def current_option(self) -> str | None:
        try:
            return CLEAN_MODES.get(int(self.coordinator.data.get("cleaning_mode")))
        except (TypeError, ValueError):
            return None

    async def async_select_option(self, option: str) -> None:
        reverse = {v: k for k, v in CLEAN_MODES.items()}
        if option not in reverse:
            raise ValueError(f"Unsupported cleaning mode: {option}")
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 6, reverse[option])
        await self.coordinator.async_request_refresh()


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Mc1808WaterSelect(coordinator), Mc1808CleaningModeSelect(coordinator)])
