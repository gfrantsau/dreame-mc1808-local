from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN, SIID_DND
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


def _parse_time(value: object) -> time | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parts = [int(part) for part in value.split(":")]
    except ValueError:
        return None
    if len(parts) == 2:
        hour, minute = parts
        second = 0
    elif len(parts) == 3:
        hour, minute, second = parts
    else:
        return None
    try:
        return time(hour, minute, second)
    except ValueError:
        return None


class Mc1808DndTime(Mc1808Entity, TimeEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock-outline"

    def __init__(self, coordinator: Mc1808Coordinator, key: str, name: str, piid: int) -> None:
        super().__init__(coordinator)
        self._key = key
        self._piid = piid
        self._attr_name = name
        self._attr_unique_id = f"{coordinator.client.host}_{key}"

    @property
    def native_value(self) -> time | None:
        return _parse_time(self.coordinator.data.get(self._key))

    async def async_set_value(self, value: time) -> None:
        value_text = value.strftime("%H:%M:%S")
        await self.hass.async_add_executor_job(
            self.coordinator.client.set_property, SIID_DND, self._piid, value_text
        )
        await self.coordinator.async_request_refresh()


async def async_setup_entry(hass: object, entry: ConfigEntry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        Mc1808DndTime(coordinator, "dnd_start_time", "DND start time", 2),
        Mc1808DndTime(coordinator, "dnd_stop_time", "DND stop time", 3),
    ])
