from __future__ import annotations

import logging
import time

from homeassistant.components.button import ButtonEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util import dt as dt_util

from .cleaning_controls import Mc1808CleanRoomsButton, Mc1808CleanZoneButton
from .const import (
    AUDIO_AIID_PLAY_SOUND, BATTERY_AIID_HOME, BRUSH_RESET_AIID,
    CLEAN_AIID_STOP, DOMAIN, FILTER_RESET_AIID, IDENTIFY_AIID, SIID_AUDIO, SIID_BATTERY,
    SIID_CLEAN, SIID_FILTER, SIID_IDENTIFY, SIID_MAIN_BRUSH, SIID_SIDE_BRUSH,
    SIDE_BRUSH_RESET_AIID,
)
from .coordinator import Mc1808Coordinator
from .entity import Mc1808Entity
from .map import request_map

_LOGGER = logging.getLogger(__name__)


class BaseButton(Mc1808Entity, ButtonEntity):
    def __init__(self, coordinator: Mc1808Coordinator, key: str, name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_uid}_{key}"
        self._attr_name = name

    async def _action(self, siid: int, aiid: int, params=None, refresh: bool = True) -> None:
        await self.hass.async_add_executor_job(self.coordinator.client.call_action, siid, aiid, params or [])
        if refresh:
            await self.coordinator.async_request_refresh()


class LocateButton(BaseButton):
    def __init__(self, coordinator):
        super().__init__(coordinator, "locate_button", "Locate")

    async def async_press(self):
        await self._action(SIID_IDENTIFY, IDENTIFY_AIID, refresh=False)


class ReturnHomeButton(BaseButton):
    def __init__(self, coordinator):
        super().__init__(coordinator, "return_home_button", "Return to base")

    async def async_press(self):
        await self._action(SIID_BATTERY, BATTERY_AIID_HOME)


class ResetMainBrushButton(BaseButton):
    _attr_entity_category = EntityCategory.CONFIG
    def __init__(self, coordinator):
        super().__init__(coordinator, "reset_main_brush", "Reset main brush")

    async def async_press(self):
        await self._action(SIID_MAIN_BRUSH, BRUSH_RESET_AIID)


class ResetFilterButton(BaseButton):
    _attr_entity_category = EntityCategory.CONFIG
    def __init__(self, coordinator):
        super().__init__(coordinator, "reset_filter", "Reset filter")

    async def async_press(self):
        await self._action(SIID_FILTER, FILTER_RESET_AIID)


class ResetSideBrushButton(BaseButton):
    _attr_entity_category = EntityCategory.CONFIG
    def __init__(self, coordinator):
        super().__init__(coordinator, "reset_side_brush", "Reset side brush")

    async def async_press(self):
        await self._action(SIID_SIDE_BRUSH, SIDE_BRUSH_RESET_AIID)


class StopButton(BaseButton):
    def __init__(self, coordinator):
        super().__init__(coordinator, "stop_button", "Stop")

    async def async_press(self):
        # 18.2 stop-clean is a full stop; 3.2 would only pause.
        await self._action(SIID_CLEAN, CLEAN_AIID_STOP)


class PlaySoundButton(BaseButton):
    def __init__(self, coordinator):
        super().__init__(coordinator, "play_sound", "Play test sound")

    async def async_press(self):
        await self._action(SIID_AUDIO, AUDIO_AIID_PLAY_SOUND, refresh=False)


class RegenerateMapButton(BaseButton):
    _attr_entity_category = EntityCategory.CONFIG
    """Start the MC1808 built-in fast-mapping mode to recreate a deleted map."""

    _COOLDOWN_SECONDS = 60

    def __init__(self, coordinator):
        super().__init__(coordinator, "regenerate_map", "Regenerate map")
        self._attr_icon = "mdi:map-marker-path"
        self._last_request: float | None = None
        self._unsub_cooldown = None

    @property
    def available(self) -> bool:
        return super().available and not self._cooldown_active()

    def _cooldown_active(self) -> bool:
        return (
            self._last_request is not None
            and time.monotonic() - self._last_request < self._COOLDOWN_SECONDS
        )

    async def async_press(self):
        if self._cooldown_active():
            _LOGGER.debug("MC1808 map regeneration ignored during cooldown")
            return
        await self.coordinator.async_start_map_regeneration()
        self._last_request = time.monotonic()
        self.async_write_ha_state()
        self._unsub_cooldown = async_call_later(self.hass, self._COOLDOWN_SECONDS, self._cooldown_end)

    @callback
    def _cooldown_end(self, _now):
        self._unsub_cooldown = None
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        if self._unsub_cooldown:
            self._unsub_cooldown()
        await super().async_will_remove_from_hass()


class RequestMapButton(BaseButton):
    _attr_entity_category = EntityCategory.CONFIG
    """Ask the robot to refresh its map without blocking the service call."""

    _COOLDOWN_SECONDS = 30

    def __init__(self, coordinator):
        super().__init__(coordinator, "request_map", "Refresh map")
        self._last_request: float | None = None
        self._unsub_refresh = None
        self._unsub_cooldown = None

    @property
    def available(self) -> bool:
        return super().available and not self._cooldown_active()

    def _cooldown_active(self) -> bool:
        return (
            self._last_request is not None
            and time.monotonic() - self._last_request < self._COOLDOWN_SECONDS
        )

    async def async_press(self):
        if self._cooldown_active():
            _LOGGER.debug("MC1808 map request ignored during cooldown")
            return
        object_name, robot_time = await self.hass.async_add_executor_job(
            request_map, self.coordinator.client
        )
        if object_name:
            self.coordinator._map_object_name = object_name
        self._last_request = time.monotonic()
        self.coordinator.last_map_request = dt_util.utcnow()
        if robot_time is not None:
            self.coordinator.data = {
                **(self.coordinator.data or {}),
                "map_robot_time": robot_time,
            }
        self.async_write_ha_state()
        self._unsub_refresh = async_call_later(self.hass, 8, self._delayed_refresh)
        self._unsub_cooldown = async_call_later(self.hass, self._COOLDOWN_SECONDS, self._cooldown_end)

    @callback
    def _delayed_refresh(self, _now):
        self._unsub_refresh = None
        self.hass.async_create_task(self._safe_refresh())

    async def _safe_refresh(self):
        try:
            await self.coordinator.async_refresh_map()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Direct MC1808 map refresh failed: %s", err)

    @callback
    def _cooldown_end(self, _now):
        self._unsub_cooldown = None
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        for unsub in (self._unsub_refresh, self._unsub_cooldown):
            if unsub:
                unsub()
        await super().async_will_remove_from_hass()


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        Mc1808CleanRoomsButton(coordinator), Mc1808CleanZoneButton(coordinator),
        StopButton(coordinator), ReturnHomeButton(coordinator), LocateButton(coordinator),
        PlaySoundButton(coordinator),
        RequestMapButton(coordinator), RegenerateMapButton(coordinator),
        ResetFilterButton(coordinator), ResetMainBrushButton(coordinator), ResetSideBrushButton(coordinator),
    ])
