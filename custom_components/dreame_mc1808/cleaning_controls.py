from __future__ import annotations

import re
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.text import TextEntity, TextMode
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity


_SEPARATOR_RE = re.compile(r"[,;\s]+")


def parse_room_ids(value: str) -> list[int] | None:
    """Parse an ordered list of positive room IDs."""
    parts = [part for part in _SEPARATOR_RE.split(value.strip()) if part]
    if not parts:
        return None

    try:
        room_ids = [int(part) for part in parts]
    except ValueError:
        return None

    if any(room_id <= 0 for room_id in room_ids) or len(set(room_ids)) != len(room_ids):
        return None
    return room_ids


def parse_zone_coordinates(value: str) -> tuple[int, int, int, int] | None:
    """Parse x1,y1,x2,y2 from a simple text value."""
    parts = [part for part in _SEPARATOR_RE.split(value.strip()) if part]
    if len(parts) != 4:
        return None

    try:
        coords = tuple(int(part) for part in parts)
    except ValueError:
        return None

    if coords[0] == coords[2] or coords[1] == coords[3]:
        return None
    return coords[0], coords[1], coords[2], coords[3]


def _current_fan_speed(coordinator: Mc1808Coordinator) -> int:
    try:
        return max(0, min(3, int(coordinator.data.get("cleaning_mode", 1))))
    except (TypeError, ValueError):
        return 1


def _current_water_level(coordinator: Mc1808Coordinator) -> int:
    try:
        return max(1, min(3, int(coordinator.data.get("water_level", 3))))
    except (TypeError, ValueError):
        return 3


class Mc1808RoomIdsText(Mc1808Entity, RestoreEntity, TextEntity):
    _attr_name = "Room IDs"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:format-list-numbered"
    _attr_mode = TextMode.TEXT
    _attr_native_max = 255

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_room_ids"
        self._value = ""

    @property
    def native_value(self) -> str:
        return self._value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snapshot = self.coordinator.direct_map.snapshot
        rooms = snapshot.rooms if snapshot else []
        return {
            "format": "1,2,3",
            "available_room_ids": [room["id"] for room in rooms if isinstance(room, dict) and "id" in room],
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            self._value = last_state.state if last_state.state not in ("unknown", "unavailable") else ""

    async def async_set_value(self, value: str) -> None:
        if parse_room_ids(value) is None:
            raise ValueError("Enter room IDs separated by commas, for example: 1,2,3")
        self._value = value.strip()
        self.async_write_ha_state()


class Mc1808ZoneCoordinatesText(Mc1808Entity, RestoreEntity, TextEntity):
    _attr_name = "Zone coordinates"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:vector-rectangle"
    _attr_mode = TextMode.TEXT
    _attr_native_max = 255

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_zone_coordinates"
        self._value = ""

    @property
    def native_value(self) -> str:
        return self._value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"format": "x1,y1,x2,y2"}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            self._value = last_state.state if last_state.state not in ("unknown", "unavailable") else ""

    async def async_set_value(self, value: str) -> None:
        if parse_zone_coordinates(value) is None:
            raise ValueError("Enter four coordinates, for example: 100,200,600,700")
        self._value = value.strip()
        self.async_write_ha_state()


class _BaseRepeatsNumber(Mc1808Entity, RestoreEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 1
    _attr_native_max_value = 5
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: Mc1808Coordinator, key: str, name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_{key}"
        self._attr_name = name
        self._value = 1.0

    @property
    def native_value(self) -> float:
        return self._value

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            try:
                self._value = float(last_state.state)
            except (TypeError, ValueError):
                self._value = 1.0

    async def async_set_native_value(self, value: float) -> None:
        self._value = float(max(1, min(5, round(value))))
        self.async_write_ha_state()


class Mc1808RoomRepeatsNumber(_BaseRepeatsNumber):
    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator, "room_repeats", "Room repeats")


class Mc1808ZoneRepeatsNumber(_BaseRepeatsNumber):
    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator, "zone_repeats", "Zone repeats")


def _state_by_unique_id(hass: Any, domain: str, unique_id: str) -> str | None:
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(domain, DOMAIN, unique_id)
    if entity_id is None:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable", ""):
        return None
    return state.state


class _BaseCleanButton(Mc1808Entity, ButtonEntity):
    def __init__(self, coordinator: Mc1808Coordinator, key: str, name: str, icon: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_{key}"
        self._attr_name = name
        self._attr_icon = icon

    def _value(self, suffix: str) -> str | None:
        return _state_by_unique_id(
            self.hass, "text", f"{self.coordinator.device_uid}_{suffix}"
        )

    def _number_value(self, suffix: str) -> int:
        state_value = _state_by_unique_id(
            self.hass, "number", f"{self.coordinator.device_uid}_{suffix}"
        )
        if state_value is None:
            return 1
        try:
            return max(1, min(5, int(float(state_value))))
        except (TypeError, ValueError):
            return 1


class Mc1808CleanRoomsButton(_BaseCleanButton):
    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator, "clean_rooms", "Clean rooms", "mdi:floor-plan")

    def _room_ids(self) -> list[int] | None:
        return parse_room_ids(self._value("room_ids") or "")

    async def async_press(self) -> None:
        room_ids = self._room_ids()
        if room_ids is None:
            raise ValueError("Set Room IDs before starting room cleaning")
        await self.coordinator.async_clean_rooms(
            room_ids=room_ids,
            repeats=self._number_value("room_repeats"),
            fan_speed=_current_fan_speed(self.coordinator),
            water_level=_current_water_level(self.coordinator),
        )


class Mc1808CleanZoneButton(_BaseCleanButton):
    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator, "clean_zone", "Clean zone", "mdi:vector-square")

    def _coordinates(self) -> tuple[int, int, int, int] | None:
        return parse_zone_coordinates(self._value("zone_coordinates") or "")

    async def async_press(self) -> None:
        coordinates = self._coordinates()
        if coordinates is None:
            raise ValueError("Set Zone coordinates before starting zone cleaning")
        await self.coordinator.async_clean_zone(
            *coordinates,
            repeats=self._number_value("zone_repeats"),
            fan_speed=_current_fan_speed(self.coordinator),
            water_level=_current_water_level(self.coordinator),
        )
