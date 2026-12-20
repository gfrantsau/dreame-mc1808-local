from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN, SIID_CLEAN, SIID_DND
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


class Mc1808DndSwitch(Mc1808Entity, SwitchEntity):
    _attr_name = "Do not disturb"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_dnd"

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get("dnd_enable")
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_DND, 1, True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_DND, 1, False)
        await self.coordinator.async_request_refresh()


class Mc1808SaveMapSwitch(Mc1808Entity, SwitchEntity):
    _attr_name = "Save map mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_save_map_status"

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get("save_map_status")
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 23, 1)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 23, 0)
        await self.coordinator.async_request_refresh()


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Mc1808DndSwitch(coordinator), Mc1808SaveMapSwitch(coordinator)])
