from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import PERCENTAGE, UnitOfArea, UnitOfTime
from homeassistant.helpers.entity import EntityCategory

from .const import CHARGING_STATES, CLEAN_MODES, DOMAIN, FAULT_CODES, STATUS_NAMES, TASK_STATUS, WARNING_CODES, WATER_LEVELS, WORK_MODES
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


@dataclass(frozen=True)
class SensorSpec:
    key: str
    name: str
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    category: EntityCategory | None = None


SENSORS = (
    SensorSpec("battery", "Battery", PERCENTAGE, SensorDeviceClass.BATTERY),
    SensorSpec("charging_state", "Charging state"),
    SensorSpec("status", "Status"),
    SensorSpec("operating_mode", "Operating mode"),
    SensorSpec("cleaning_mode", "Cleaning mode"),
    SensorSpec("clean_time", "Cleaning time", UnitOfTime.MINUTES),
    SensorSpec("clean_area", "Cleaning area", UnitOfArea.SQUARE_METERS, SensorDeviceClass.AREA),
    SensorSpec("total_clean_time", "Total cleaning time", UnitOfTime.MINUTES),
    SensorSpec("total_clean_times", "Total cleaning count"),
    SensorSpec("total_clean_area", "Total cleaning area", UnitOfArea.SQUARE_METERS, SensorDeviceClass.AREA),
    SensorSpec("clean_status", "Cleaning progress", PERCENTAGE),
    SensorSpec("life_main_brush", "Main brush life", PERCENTAGE),
    SensorSpec("life_side_brush", "Side brush life", PERCENTAGE),
    SensorSpec("life_filter", "Filter life", PERCENTAGE),
    SensorSpec("main_brush_left_time", "Main brush remaining time", UnitOfTime.HOURS),
    SensorSpec("side_brush_left_time", "Side brush remaining time", UnitOfTime.HOURS),
    SensorSpec("filter_left_time", "Filter remaining time", UnitOfTime.HOURS),
    SensorSpec("task_status", "Task status"),
    SensorSpec("fault", "Fault code", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("warn_code", "Warning code", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("task_done", "Task done", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("save_map_status", "Save map mode", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("voice_package", "Voice package", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("timezone", "Time zone", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("map_source", "Map source", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("map_error", "Map error", category=EntityCategory.DIAGNOSTIC),
    SensorSpec("map_last_update", "Map last update", device_class=SensorDeviceClass.TIMESTAMP, category=EntityCategory.DIAGNOSTIC),
    SensorSpec("map_room_count", "Map room count", category=EntityCategory.DIAGNOSTIC),
)


class Mc1808Sensor(Mc1808Entity, SensorEntity):
    def __init__(self, coordinator: Mc1808Coordinator, spec: SensorSpec) -> None:
        super().__init__(coordinator)
        self._spec = spec
        self._attr_name = spec.name
        self._attr_unique_id = f"{coordinator.client.host}_{spec.key}"
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = spec.device_class
        self._attr_entity_category = spec.category

    @property
    def native_value(self) -> Any:
        value = self.coordinator.data.get(self._spec.key)
        key = self._spec.key
        try:
            code = int(value)
        except (TypeError, ValueError):
            code = None
        if key == "charging_state" and code is not None:
            return CHARGING_STATES.get(code, code)
        if key == "status" and code is not None:
            return STATUS_NAMES.get(code, code)
        if key == "operating_mode" and code is not None:
            return WORK_MODES.get(code, code)
        if key == "cleaning_mode" and code is not None:
            return CLEAN_MODES.get(code, code)
        if key == "task_status" and code is not None:
            # Task status is not consistently exposed by every firmware build;
            # if the property is missing, we simply expose no value.
            return TASK_STATUS.get(code, code)
        if key == "fault" and code is not None:
            return code
        if key == "warn_code" and code is not None:
            return code
        if key == "map_source":
            snapshot = self.coordinator.direct_map.snapshot
            return snapshot.source if snapshot else "unavailable"
        if key == "map_error":
            return self.coordinator.direct_map.last_error or "OK"
        if key == "map_last_update":
            snapshot = self.coordinator.direct_map.snapshot
            if snapshot:
                return snapshot.fetched_at
            raw = self.coordinator.data.get("map_last_update")
            if isinstance(raw, str):
                try:
                    return datetime.fromisoformat(raw)
                except ValueError:
                    return None
            return None
        if key == "map_room_count":
            snapshot = self.coordinator.direct_map.snapshot
            return len(snapshot.rooms) if snapshot else 0
        if key == "clean_area" and value in (None, ""):
            try:
                if int(self.coordinator.data.get("status")) not in (1, 3, 4):
                    return 0
            except (TypeError, ValueError):
                pass
            return None
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        key = self._spec.key
        value = self.coordinator.data.get(key)
        if key == "fault":
            return {"description": FAULT_CODES.get(int(value), "Unknown") if str(value).isdigit() else None}
        if key == "warn_code":
            return {"description": WARNING_CODES.get(int(value), "Unknown") if str(value).isdigit() else None}
        return {}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(Mc1808Sensor(coordinator, spec) for spec in SENSORS)
