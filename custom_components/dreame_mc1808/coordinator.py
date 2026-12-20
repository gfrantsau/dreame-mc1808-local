from __future__ import annotations

import json
import time
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import Mc1808Client
from .cloud_auth import XiaomiCloudReauthRequired
from .cloud_map import DirectDreameMap
from .map import request_map
from .const import (
    CLEAN_MODE_FAST_MAPPING, CLEAN_MODE_ROOM, CLEAN_MODE_ZONE, DOMAIN, MODEL, NAME,
    SIID_AUDIO, SIID_BATTERY, SIID_CLEAN, SIID_DND, SIID_FILTER,
    SIID_MAIN_BRUSH, SIID_SIDE_BRUSH, SIID_TIME, SIID_VACUUM,
    VACUUM_AIID_START,
)

PROPERTIES: dict[str, tuple[int, int]] = {
    "battery": (SIID_BATTERY, 1),
    "charging_state": (SIID_BATTERY, 2),
    "status": (SIID_VACUUM, 2),
    "fault": (SIID_VACUUM, 1),
    "operating_mode": (SIID_CLEAN, 1),
    "cleaning_mode": (SIID_CLEAN, 6),
    "clean_time": (SIID_CLEAN, 2),
    "schedule": (SIID_CLEAN, 5),
    "clean_area": (SIID_CLEAN, 3),
    "total_clean_time": (SIID_CLEAN, 13),
    "total_clean_times": (SIID_CLEAN, 14),
    "total_clean_area": (SIID_CLEAN, 15),
    "task_done": (SIID_CLEAN, 18),
    "water_level": (SIID_CLEAN, 20),
    "water_box": (SIID_CLEAN, 9),
    "clean_status": (SIID_CLEAN, 22),
    "save_map_status": (SIID_CLEAN, 23),
    "life_main_brush": (SIID_MAIN_BRUSH, 2),
    "life_side_brush": (SIID_SIDE_BRUSH, 2),
    "life_filter": (SIID_FILTER, 1),
    "main_brush_left_time": (SIID_MAIN_BRUSH, 1),
    "side_brush_left_time": (SIID_SIDE_BRUSH, 1),
    "filter_left_time": (SIID_FILTER, 2),
    "dnd_enable": (SIID_DND, 1),
    "dnd_start_time": (SIID_DND, 2),
    "dnd_stop_time": (SIID_DND, 3),
    "volume": (SIID_AUDIO, 1),
    "voice_package": (SIID_AUDIO, 3),
    "timezone": (SIID_TIME, 1),
}

REQUIRED_PROPERTIES = ("battery", "status", "fault")
MAP_POLL_INTERVAL = timedelta(seconds=60)
# While the robot is moving, poll the cloud map much more often so the
# position marker tracks near-real-time (the cloud object is the only
# source of coordinates on this model).
MAP_FAST_INTERVAL = timedelta(seconds=3)
# The movement trail must be built from fresh vacuum frames, not repeated downloads
# of the same cloud object. Keep fresh-frame requests on the live 3-second cadence.
MAP_REQUEST_INTERVAL = MAP_FAST_INTERVAL
CACHE_PERSIST_INTERVAL = timedelta(seconds=15)
STATUS_FAST_INTERVAL = timedelta(seconds=3)
MOVING_STATUSES = (1, 5)  # cleaning, returning
STATUS_PROPERTIES = {
    "battery": (SIID_BATTERY, 1),
    "status": (SIID_VACUUM, 2),
    "charging_state": (SIID_BATTERY, 2),
    "clean_area": (SIID_CLEAN, 3),
    "clean_time": (SIID_CLEAN, 2),
    "water_box": (SIID_CLEAN, 9),
    "clean_status": (SIID_CLEAN, 22),
    "operating_mode": (SIID_CLEAN, 1),
}


class Mc1808Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self,
        hass: HomeAssistant,
        client: Mc1808Client,
        poll_interval: int,
        cloud_username: str,
        cloud_password: str,
        cloud_server: str = "ru",
        entry: ConfigEntry | None = None,
    ) -> None:
        self.client = client
        self.last_map_request = None
        self._entry = entry
        self._reauth_started = False
        self._last_map_fetch = 0.0
        self._last_map_request = 0.0
        self._map_object_name: str | None = None
        self._last_cache_persist = 0.0
        self.device_uid = client.cloud_device_id()
        self.direct_map = DirectDreameMap(
            hass, self.device_uid, cloud_username, cloud_password, cloud_server
        )
        self._map_unsub = None
        self._fast_unsub = None
        self._status_fast_unsub = None
        self._movement_session_active = False
        self._movement_trail_recording_active = False
        self._last_status_seen: int | None = None
        super().__init__(
            hass,
            logger=logging.getLogger(__name__),
            name=NAME,
            update_interval=timedelta(seconds=poll_interval),
            config_entry=entry,
        )
        self._map_unsub = async_track_time_interval(
            hass, self._async_periodic_map_refresh, MAP_POLL_INTERVAL
        )
        self._fast_unsub = async_track_time_interval(
            hass, self._async_fast_map_refresh, MAP_FAST_INTERVAL
        )
        self._status_fast_unsub = async_track_time_interval(
            hass, self._async_fast_status_refresh, STATUS_FAST_INTERVAL
        )

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_uid)},
            name=NAME,
            manufacturer="Dreame / Xiaomi",
            model=MODEL,
        )

    def _movement_state(self) -> dict[str, Any]:
        return {
            "movement_trail": [list(point) for point in self.direct_map.movement_trail],
            "movement_trail_session": self.direct_map.movement_trail_session,
        }

    def _publish_movement_state(self) -> None:
        self.async_set_updated_data({**(self.data or {}), **self._movement_state()})

    async def async_record_movement_position(
        self, position: Any, *, force_persist: bool = False
    ) -> bool:
        changed = self.direct_map.append_movement_position(position)
        if not changed:
            return False
        now = time.monotonic()
        if force_persist or now - self._last_cache_persist >= CACHE_PERSIST_INTERVAL.total_seconds():
            await self.direct_map.async_persist_cache()
            self._last_cache_persist = now
        self._publish_movement_state()
        return True

    async def async_initialize_map(self) -> None:
        await self.direct_map.async_initialize()
        self._publish_movement_state()
        if self.direct_map.snapshot is None:
            try:
                await self.async_refresh_map()
            except Exception as err:  # noqa: BLE001
                self.logger.debug("Initial direct map refresh failed: %s", err)

    @callback
    def _async_start_cloud_reauth(self, err: XiaomiCloudReauthRequired) -> None:
        self.direct_map.last_error = str(err)
        if self._entry is None or self._reauth_started:
            return
        self._reauth_started = True
        self.logger.warning(
            "Xiaomi Cloud login needs your attention (%s). Re-authenticate the integration.",
            err.reason,
        )
        self._entry.async_start_reauth(self.hass)

    async def async_refresh_map(
        self, object_name: str | None = None, *, persist_cache: bool = True
    ) -> None:
        if object_name:
            self._map_object_name = object_name
        object_name = object_name or self._map_object_name
        try:
            snapshot = await self.direct_map.async_refresh(
                object_name=object_name, persist_cache=persist_cache
            )
        except XiaomiCloudReauthRequired as err:
            self._async_start_cloud_reauth(err)
            raise
        self._last_map_fetch = time.monotonic()
        if self._movement_trail_recording_active and snapshot.vacuum_position is not None:
            await self.async_record_movement_position(snapshot.vacuum_position)
        data = dict(self.data or {})
        data["map_last_update"] = snapshot.fetched_at.isoformat()
        data.update(self._movement_state())
        self.async_set_updated_data(data)

    async def _async_periodic_map_refresh(self, _now) -> None:
        try:
            await self.async_refresh_map()
        except Exception as err:  # noqa: BLE001
            self.logger.debug("Periodic direct map refresh failed: %s", err)

    async def _async_fast_map_refresh(self, _now) -> None:
        data = self.data or {}
        status = data.get("status")
        operating_mode = data.get("operating_mode")
        try:
            fast_mapping = int(operating_mode) == CLEAN_MODE_FAST_MAPPING
        except (TypeError, ValueError):
            fast_mapping = False
        if status not in MOVING_STATUSES and not fast_mapping:
            return
        if not self._movement_session_active and not fast_mapping:
            return
        now = time.monotonic()
        if now - self._last_map_fetch < MAP_FAST_INTERVAL.total_seconds() - 1:
            return

        if (
            self._map_object_name is None
            or now - self._last_map_request >= MAP_REQUEST_INTERVAL.total_seconds()
        ):
            try:
                object_name, robot_time = await self.hass.async_add_executor_job(
                    request_map, self.client
                )
                self._last_map_request = now
                self.last_map_request = robot_time
                if object_name:
                    self._map_object_name = object_name
                if robot_time is not None and self.data is not None:
                    data = dict(self.data)
                    data["map_robot_time"] = robot_time
                    self.async_set_updated_data(data)
            except Exception as err:  # noqa: BLE001
                self.logger.debug("Live map request failed: %s", err)

        try:
            await self.async_refresh_map(
                object_name=self._map_object_name,
                persist_cache=False,
            )
        except Exception as err:  # noqa: BLE001
            self.logger.debug("Fast map refresh failed: %s", err)

    async def async_start_map_regeneration(self) -> None:
        """Start the robot's built-in fast-mapping mode to recreate a deleted map."""
        self._map_object_name = None
        self._last_map_request = 0.0
        self._movement_session_active = False
        self._movement_trail_recording_active = False
        await self.hass.async_add_executor_job(
            self.client.call_action,
            SIID_CLEAN,
            VACUUM_AIID_START,
            [{"piid": 1, "value": CLEAN_MODE_FAST_MAPPING}],
        )
        await self.async_request_refresh()


    async def async_start_map_regeneration(self) -> None:
        """Start the robot's built-in fast-mapping mode to recreate a deleted map."""
        self._map_object_name = None
        self._last_map_request = 0.0
        self._movement_session_active = False
        self._movement_trail_recording_active = False
        await self.hass.async_add_executor_job(
            self.client.call_action,
            SIID_CLEAN,
            VACUUM_AIID_START,
            [{"piid": 1, "value": CLEAN_MODE_FAST_MAPPING}],
        )
        await self.async_request_refresh()


    async def async_clean_rooms(self, room_ids, repeats=1, fan_speed=1, water_level=3) -> None:
        selections = [[int(r), int(repeats), int(fan_speed), int(water_level), 1] for r in room_ids]
        payload = json.dumps({"selects": selections}, separators=(",", ":"))
        await self.hass.async_add_executor_job(
            self.client.call_action, SIID_CLEAN, VACUUM_AIID_START,
            [{"piid": 1, "value": CLEAN_MODE_ROOM}, {"piid": 21, "value": payload}],
        )
        await self.async_begin_movement_session()
        await self.async_request_refresh()

    async def async_clean_zone(self, x1, y1, x2, y2, repeats=1, fan_speed=1, water_level=3) -> None:
        payload = json.dumps(
            {"areas": [[int(x1), int(y1), int(x2), int(y2), int(repeats), int(fan_speed), int(water_level)]]},
            separators=(",", ":"),
        )
        await self.hass.async_add_executor_job(
            self.client.call_action, SIID_CLEAN, VACUUM_AIID_START,
            [{"piid": 1, "value": CLEAN_MODE_ZONE}, {"piid": 21, "value": payload}],
        )
        await self.async_begin_movement_session()
        await self.async_request_refresh()

    async def _async_fast_status_refresh(self, _now) -> None:
        try:
            fresh = await self.hass.async_add_executor_job(
                self.client.get_properties, STATUS_PROPERTIES
            )
            if not fresh:
                return
            next_status = fresh.get("status")
            charging = fresh.get("charging_state")
            try:
                fast_mapping = int(fresh.get("operating_mode")) == CLEAN_MODE_FAST_MAPPING
            except (TypeError, ValueError):
                fast_mapping = False
            previous_status = self._last_status_seen
            self._last_status_seen = next_status if isinstance(next_status, int) else previous_status

            if next_status == 5:
                # Returning to the dock is part of the task lifecycle, but it is
                # never part of the cleaning trail.
                self._movement_trail_recording_active = False
            elif next_status == 1:
                if fast_mapping:
                    # Fast mapping is map regeneration, not a cleaning session.
                    # Never create/reset the movement-trail session while mapping.
                    self._movement_session_active = False
                    self._movement_trail_recording_active = False
                else:
                    if not self._movement_session_active:
                        if previous_status in (3, 4) and self.direct_map.movement_trail_session:
                            self._movement_session_active = True
                        elif previous_status is None and self.direct_map.movement_trail_session:
                            self._movement_session_active = True
                        else:
                            await self.async_begin_movement_session()

                if not fast_mapping and not self._movement_trail_recording_active and self._is_direct_cleaning(fresh):
                    self._movement_trail_recording_active = True
                    if (
                        self.direct_map.snapshot is not None
                        and self.direct_map.snapshot.vacuum_position is not None
                    ):
                        await self.async_record_movement_position(
                            self.direct_map.snapshot.vacuum_position,
                            force_persist=True,
                        )
            elif next_status in (6,) or charging == 1:
                await self.async_finish_movement_session()

            self.async_set_updated_data({
                **(self.data or {}),
                **fresh,
                **self._movement_state(),
            })
        except Exception as err:  # noqa: BLE001
            self.logger.debug("Fast status refresh failed: %s", err)

    @staticmethod
    def _is_direct_cleaning(data: dict[str, Any]) -> bool:
        """Return True only after the current cleaning task has real progress."""
        try:
            status = int(data.get("status"))
        except (TypeError, ValueError):
            return False
        if status != 1:
            return False

        for key in ("clean_area", "clean_status"):
            try:
                if float(data.get(key, 0) or 0) > 0:
                    return True
            except (TypeError, ValueError):
                continue
        return False

    async def async_begin_movement_session(self) -> None:
        self._movement_session_active = True
        self._movement_trail_recording_active = False
        self._map_object_name = None
        self._last_map_request = 0.0
        await self.direct_map.async_reset_movement_trail()
        self._last_cache_persist = time.monotonic()
        self._publish_movement_state()

    async def async_finish_movement_session(self) -> None:
        if not self._movement_session_active:
            return
        # Do not record the final position here: by the time the vacuum reports
        # charging/returning, that position may already be on the dock. The
        # trail must end at the last position recorded while actually cleaning.
        self._movement_trail_recording_active = False
        self._movement_session_active = False
        snapshot = self.direct_map.snapshot
        if (
            snapshot is not None
            and hasattr(snapshot, "raw_map")
            and hasattr(snapshot, "image")
            and hasattr(snapshot, "fetched_at")
        ):
            await self.direct_map.async_persist_cache()
            self._last_cache_persist = time.monotonic()
        self._publish_movement_state()

    async def async_will_remove_from_hass(self) -> None:
        for unsub in (self._map_unsub, self._fast_unsub, self._status_fast_unsub):
            if unsub:
                unsub()
        self._map_unsub = None
        self._fast_unsub = None
        self.direct_map.cloud.detach()
        await self.async_shutdown()

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            fresh = await self.hass.async_add_executor_job(self.client.get_properties, PROPERTIES)
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Unable to read MC1808 properties: {err}") from err
        missing = [key for key in REQUIRED_PROPERTIES if key not in fresh]
        if missing:
            raise UpdateFailed(f"Unable to read required MC1808 properties: {', '.join(missing)}")
        return {**(self.data or {}), **fresh}