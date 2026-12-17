from __future__ import annotations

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
from .const import (
    SIID_AUDIO, SIID_BATTERY, SIID_CLEAN, SIID_DND, SIID_FILTER,
    SIID_MAIN_BRUSH, SIID_SIDE_BRUSH, SIID_TIME, SIID_VACUUM, SIID_WARNING,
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
    "clean_area": (SIID_CLEAN, 4),
    "total_clean_time": (SIID_CLEAN, 13),
    "total_clean_times": (SIID_CLEAN, 14),
    "total_clean_area": (SIID_CLEAN, 15),
    "task_done": (SIID_CLEAN, 18),
    "task_status": (SIID_CLEAN, 21),
    "water_level": (SIID_CLEAN, 20),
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
    "warn_code": (SIID_WARNING, 1),
    "volume": (SIID_AUDIO, 1),
    "voice_package": (SIID_AUDIO, 3),
    "timezone": (SIID_TIME, 1),
}

REQUIRED_PROPERTIES = ("battery", "status", "fault")
MAP_POLL_INTERVAL = timedelta(seconds=60)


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
        self.direct_map = DirectDreameMap(
            hass,
            client.cloud_device_id(),
            cloud_username,
            cloud_password,
            cloud_server,
        )
        self._map_unsub = None
        super().__init__(
            hass,
            logger=logging.getLogger(__name__),
            name="Dreame MC1808",
            update_interval=timedelta(seconds=poll_interval),
        )

        self._map_unsub = async_track_time_interval(
            hass, self._async_periodic_map_refresh, MAP_POLL_INTERVAL
        )

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={("dreame_mc1808", self.client.host)},
            name="Dreame MC1808",
            manufacturer="Dreame / Xiaomi",
            model="dreame.vacuum.mc1808",
        )

    async def async_initialize_map(self) -> None:
        await self.direct_map.async_initialize()
        if self.direct_map.snapshot is None:
            try:
                await self.async_refresh_map()
            except Exception as err:  # noqa: BLE001
                self.logger.debug("Initial direct map refresh failed: %s", err)

    @callback
    def _async_start_cloud_reauth(self, err: XiaomiCloudReauthRequired) -> None:
        """Ask the user to log in to Xiaomi Cloud again (captcha / e-mail code / password)."""
        self.direct_map.last_error = str(err)
        if self._entry is None or self._reauth_started:
            return
        self._reauth_started = True
        self.logger.warning(
            "Xiaomi Cloud login needs your attention (%s). Open Settings > Devices & services "
            "and re-authenticate the Dreame MC1808 integration to restore the live map.",
            err.reason,
        )
        self._entry.async_start_reauth(self.hass)

    async def async_refresh_map(self) -> None:
        try:
            snapshot = await self.direct_map.async_refresh()
        except XiaomiCloudReauthRequired as err:
            self._async_start_cloud_reauth(err)
            raise
        data = dict(self.data or {})
        data["map_last_update"] = snapshot.fetched_at.isoformat()
        self.async_set_updated_data(data)

    async def _async_periodic_map_refresh(self, _now) -> None:
        # One cloud map request per minute is intentionally conservative.
        try:
            await self.async_refresh_map()
        except Exception as err:  # noqa: BLE001
            self.logger.debug("Periodic direct map refresh failed: %s", err)

    async def async_will_remove_from_hass(self) -> None:
        if self._map_unsub:
            self._map_unsub()
            self._map_unsub = None

    async def _async_update_data(self) -> dict[str, Any]:
        previous = dict(self.data or {})
        data = dict(previous)
        success_count = 0

        for name, (siid, piid) in PROPERTIES.items():
            try:
                data[name] = await self.hass.async_add_executor_job(
                    self.client.get_property, siid, piid
                )
                success_count += 1
            except Exception as err:  # noqa: BLE001
                self.logger.debug(
                    "MC1808 property %s/%s (%s) failed: %s", siid, piid, name, err
                )

        if not any(key not in previous for key in REQUIRED_PROPERTIES) and success_count:
            return data
        if success_count == 0 or any(key not in data for key in REQUIRED_PROPERTIES):
            raise UpdateFailed("Unable to read required MC1808 properties")
        return data
