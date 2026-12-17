from __future__ import annotations

import json
from typing import Any

from homeassistant.components.vacuum import StateVacuumEntity, VacuumActivity, VacuumEntityFeature
from homeassistant.helpers import entity_platform
import voluptuous as vol

from .const import (
    BATTERY_AIID_HOME, CLEAN_MODE_FAST_MAPPING, CLEAN_MODE_ROOM, CLEAN_MODE_SPOT,
    CLEAN_MODE_WHOLE, CLEAN_MODE_ZONE, DOMAIN, FAN_SPEEDS, IDENTIFY_AIID,
    REMOTE_AIID_EXIT, REMOTE_AIID_START, REMOTE_AIID_STOP, SIID_AUDIO,
    SIID_BATTERY, SIID_CLEAN, SIID_DND, SIID_IDENTIFY, SIID_MAP, SIID_REMOTE,
    SIID_VACUUM, VACUUM_AIID_START, VACUUM_AIID_STOP,
)
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity
from .map import request_map, update_map

MIOT_COMMAND_SCHEMA = vol.Schema({
    vol.Required("command"): str,
    vol.Optional("params", default={}): object,
})
ROOM_CLEAN_SCHEMA = vol.Schema({
    vol.Required("room_ids"): [vol.Coerce(int)],
    vol.Optional("repeats", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=5)),
    vol.Optional("fan_speed", default=1): vol.All(vol.Coerce(int), vol.In([0,1,2,3])),
    vol.Optional("water_level", default=3): vol.All(vol.Coerce(int), vol.In([1,2,3])),
})
ZONE_CLEAN_SCHEMA = vol.Schema({
    vol.Required("x1"): vol.Coerce(int),
    vol.Required("y1"): vol.Coerce(int),
    vol.Required("x2"): vol.Coerce(int),
    vol.Required("y2"): vol.Coerce(int),
    vol.Optional("repeats", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=5)),
    vol.Optional("fan_speed", default=1): vol.All(vol.Coerce(int), vol.In([0,1,2,3])),
    vol.Optional("water_level", default=3): vol.All(vol.Coerce(int), vol.In([1,2,3])),
})
WHOLE_CLEAN_SCHEMA = vol.Schema({
    vol.Optional("fan_speed"): vol.All(vol.Coerce(int), vol.In([0,1,2,3])),
    vol.Optional("water_level"): vol.All(vol.Coerce(int), vol.In([1,2,3])),
})
REMOTE_MOVE_SCHEMA = vol.Schema({
    vol.Required("velocity"): vol.All(vol.Coerce(int), vol.Range(min=-300, max=300)),
    vol.Required("rotation"): vol.All(vol.Coerce(int), vol.Range(min=-120, max=120)),
})
REMOTE_START_SCHEMA = vol.Schema({
    vol.Required("angle"): vol.Coerce(str),
    vol.Required("speed"): vol.Coerce(str),
})
DND_SCHEMA = vol.Schema({
    vol.Required("enabled"): bool,
    vol.Optional("start_time"): str,
    vol.Optional("stop_time"): str,
})
MAP_UPDATE_SCHEMA = vol.Schema({vol.Required("data"): str})


class Mc1808Vacuum(Mc1808Entity, StateVacuumEntity):
    _attr_name = "Vacuum"
    _attr_icon = "mdi:robot-vacuum"
    _attr_supported_features = (
        VacuumEntityFeature.STATE | VacuumEntityFeature.START | VacuumEntityFeature.PAUSE |
        VacuumEntityFeature.STOP | VacuumEntityFeature.RETURN_HOME | VacuumEntityFeature.LOCATE |
        VacuumEntityFeature.FAN_SPEED | VacuumEntityFeature.SEND_COMMAND
    )
    _attr_fan_speed_list = list(FAN_SPEEDS.values())

    def __init__(self, coordinator: Mc1808Coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.client.host}_vacuum"

    @property
    def activity(self) -> VacuumActivity | None:
        try:
            fault = int(self.coordinator.data.get("fault", 0))
        except (TypeError, ValueError):
            fault = 0
        if fault not in (0,):
            return VacuumActivity.ERROR
        try:
            status = int(self.coordinator.data.get("status"))
        except (TypeError, ValueError):
            return None
        return {
            1: VacuumActivity.CLEANING, 2: VacuumActivity.IDLE, 3: VacuumActivity.PAUSED,
            4: VacuumActivity.ERROR, 5: VacuumActivity.RETURNING, 6: VacuumActivity.DOCKED,
        }.get(status)

    @property
    def fan_speed(self) -> str | None:
        try:
            return FAN_SPEEDS.get(int(self.coordinator.data.get("cleaning_mode")))
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "model": self.coordinator.client.model,
            "charging_state": self.coordinator.data.get("charging_state"),
            "fault": self.coordinator.data.get("fault"),
            "warn_code": self.coordinator.data.get("warn_code"),
            "water_level": self.coordinator.data.get("water_level"),
            "clean_status": self.coordinator.data.get("clean_status"),
            "task_done": self.coordinator.data.get("task_done"),
            "operating_mode": self.coordinator.data.get("operating_mode"),
        }

    async def _call(self, siid: int, aiid: int, params: list[Any] | None = None) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.call_action, siid, aiid, params or [])
        await self.coordinator.async_request_refresh()

    async def async_start(self, **kwargs: Any) -> None:
        # The MC1808's documented working whole-house start is clean.start-clean
        # with work-mode 2. This is also the reference implementation used by
        # the dedicated 1C integration.
        await self._call(SIID_CLEAN, VACUUM_AIID_START, [{"piid": 1, "value": CLEAN_MODE_WHOLE}])

    async def async_pause(self) -> None:
        await self._call(SIID_CLEAN, VACUUM_AIID_STOP)

    async def async_stop(self, **kwargs: Any) -> None:
        await self._call(SIID_CLEAN, VACUUM_AIID_STOP)

    async def async_return_to_base(self, **kwargs: Any) -> None:
        await self._call(SIID_BATTERY, BATTERY_AIID_HOME)

    async def async_locate(self, **kwargs: Any) -> None:
        await self._call(SIID_IDENTIFY, IDENTIFY_AIID)

    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        reverse = {v: k for k, v in FAN_SPEEDS.items()}
        if fan_speed not in reverse:
            raise ValueError(f"Unsupported fan speed: {fan_speed}")
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 6, reverse[fan_speed])
        await self.coordinator.async_request_refresh()

    async def async_send_command(self, command: str, params: Any | None = None, **kwargs: Any) -> None:
        params = params or {}
        if command == "set_water_level":
            value = params.get("water_level", params) if isinstance(params, dict) else params
            await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 20, int(value))
        elif command == "set_cleaning_mode":
            value = params.get("mode", params) if isinstance(params, dict) else params
            await self.hass.async_add_executor_job(self.coordinator.client.set_property, SIID_CLEAN, 6, int(value))
        elif command == "remote_control_move":
            await self.async_remote_move(int(params.get("velocity", 0)), int(params.get("rotation", 0)))
            return
        elif command == "remote_control_start":
            await self.async_remote_start(str(params.get("angle", "0")), str(params.get("speed", "0")))
            return
        elif command == "remote_control_stop":
            await self._call(SIID_REMOTE, REMOTE_AIID_STOP)
            return
        elif command == "remote_control_exit":
            await self._call(SIID_REMOTE, REMOTE_AIID_EXIT)
            return
        elif command == "set_dnd":
            await self.async_set_dnd(bool(params.get("enabled", True)), params.get("start_time"), params.get("stop_time"))
            return
        elif command == "play_sound":
            await self._call(SIID_AUDIO, 3)
            return
        elif command == "set_voice":
            await self._call(SIID_AUDIO, 2)
            return
        elif command == "request_map":
            await self.hass.async_add_executor_job(request_map, self.coordinator.client)
        elif command == "clean_rooms":
            await self.async_clean_rooms(**params)
            return
        elif command == "clean_zone":
            await self.async_clean_zone(**params)
            return
        elif command == "get_property":
            await self.hass.async_add_executor_job(self.coordinator.client.get_property, int(params[0]), int(params[1]))
        elif command == "set_property":
            await self.hass.async_add_executor_job(self.coordinator.client.set_property, int(params[0]), int(params[1]), params[2])
        elif command == "call_action":
            await self.hass.async_add_executor_job(self.coordinator.client.call_action, int(params[0]), int(params[1]), list(params[2]))
        elif command == "raw":
            await self.hass.async_add_executor_job(self.coordinator.client.raw, str(params[0]), list(params[1]))
        else:
            raise ValueError(f"Unknown command: {command}")
        await self.coordinator.async_request_refresh()

    async def async_remote_start(self, angle: str, speed: str) -> None:
        await self._call(SIID_REMOTE, REMOTE_AIID_START, [{"piid": 1, "value": angle}, {"piid": 2, "value": speed}])

    async def async_remote_move(self, velocity: int, rotation: int) -> None:
        # MC1808 maps velocity -> remote speed and rotation -> remote degree;
        # both inputs are transported as strings.
        await self.async_remote_start(str(rotation), str(velocity))

    async def async_remote_stop(self) -> None:
        await self._call(SIID_REMOTE, REMOTE_AIID_STOP)

    async def async_remote_exit(self) -> None:
        await self._call(SIID_REMOTE, REMOTE_AIID_EXIT)

    async def async_set_dnd(self, enabled: bool, start_time: str | None = None, stop_time: str | None = None) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.set_property, 20, 1, enabled)
        if start_time is not None:
            await self.hass.async_add_executor_job(self.coordinator.client.set_property, 20, 2, start_time)
        if stop_time is not None:
            await self.hass.async_add_executor_job(self.coordinator.client.set_property, 20, 3, stop_time)
        await self.coordinator.async_request_refresh()

    async def async_clean_rooms(self, room_ids: list[int], repeats: int = 1, fan_speed: int = 1, water_level: int = 3) -> None:
        if not room_ids:
            raise ValueError("At least one room_id is required")
        selections = [
            [int(room_id), int(repeats), int(fan_speed), int(water_level), 1]
            for room_id in room_ids
        ]
        payload = json.dumps({"selects": selections}, separators=(",", ":"))
        await self._call(SIID_CLEAN, VACUUM_AIID_START, [
            {"piid": 1, "value": CLEAN_MODE_ROOM},
            {"piid": 21, "value": payload},
        ])

    async def async_clean_zone(self, x1: int, y1: int, x2: int, y2: int, repeats: int = 1, fan_speed: int = 1, water_level: int = 3) -> None:
        # This JSON shape is the documented MC1808 service_call schema used by
        # the Xiaomi vacuum map card. Keep it minified because the device is
        # sensitive to piid 21 being a JSON string, not an object.
        payload = json.dumps({"areas": [[[int(x1), int(y1), int(x2), int(y2)], int(repeats), int(fan_speed), int(water_level)]]}, separators=(",", ":"))
        await self._call(SIID_CLEAN, VACUUM_AIID_START, [
            {"piid": 1, "value": CLEAN_MODE_ZONE},
            {"piid": 21, "value": payload},
        ])

    async def async_start_clean_mode(self, mode: int) -> None:
        if mode not in {CLEAN_MODE_WHOLE, CLEAN_MODE_SPOT, CLEAN_MODE_FAST_MAPPING}:
            raise ValueError("Supported direct modes: 2 whole, 20 spot, 21 fast mapping")
        await self._call(SIID_CLEAN, VACUUM_AIID_START, [{"piid": 1, "value": int(mode)}])

    async def async_play_sound(self) -> None:
        await self._call(SIID_AUDIO, 3)

    async def async_set_voice(self) -> None:
        await self._call(SIID_AUDIO, 2)

    async def async_update_map(self, data: str) -> None:
        await self.hass.async_add_executor_job(update_map, self.coordinator.client, data)
        await self.coordinator.async_request_refresh()


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Mc1808Vacuum(coordinator)])
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service("remote_control_start", {
        vol.Required("angle"): vol.Coerce(str),
        vol.Required("speed"): vol.Coerce(str),
    }, "async_remote_start")
    platform.async_register_entity_service("remote_control_move", {
        vol.Required("velocity"): vol.All(vol.Coerce(int), vol.Range(min=-300, max=300)),
        vol.Required("rotation"): vol.All(vol.Coerce(int), vol.Range(min=-120, max=120)),
    }, "async_remote_move")
    platform.async_register_entity_service("remote_control_stop", {}, "async_remote_stop")
    platform.async_register_entity_service("remote_control_exit", {}, "async_remote_exit")
    platform.async_register_entity_service("set_dnd", {
        vol.Required("enabled"): bool,
        vol.Optional("start_time"): str,
        vol.Optional("stop_time"): str,
    }, "async_set_dnd")
    platform.async_register_entity_service("play_sound", {}, "async_play_sound")
    platform.async_register_entity_service("set_voice", {}, "async_set_voice")
    platform.async_register_entity_service("clean_rooms", {
        vol.Required("room_ids"): [vol.Coerce(int)],
        vol.Optional("repeats", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=5)),
        vol.Optional("fan_speed", default=1): vol.All(vol.Coerce(int), vol.In([0, 1, 2, 3])),
        vol.Optional("water_level", default=3): vol.All(vol.Coerce(int), vol.In([1, 2, 3])),
    }, "async_clean_rooms")
    platform.async_register_entity_service("clean_zone", {
        vol.Required("x1"): vol.Coerce(int),
        vol.Required("y1"): vol.Coerce(int),
        vol.Required("x2"): vol.Coerce(int),
        vol.Required("y2"): vol.Coerce(int),
        vol.Optional("repeats", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=5)),
        vol.Optional("fan_speed", default=1): vol.All(vol.Coerce(int), vol.In([0, 1, 2, 3])),
        vol.Optional("water_level", default=3): vol.All(vol.Coerce(int), vol.In([1, 2, 3])),
    }, "async_clean_zone")
    platform.async_register_entity_service("update_map", {
        vol.Required("data"): str,
    }, "async_update_map")
