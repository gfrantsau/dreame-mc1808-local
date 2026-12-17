from __future__ import annotations

from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MODEL, NAME
from .coordinator import Mc1808Coordinator


class Mc1808Entity(CoordinatorEntity[Mc1808Coordinator]):
    """Shared entity implementation."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.client.host)},
            name=NAME,
            manufacturer="Dreame / Xiaomi",
            model=MODEL,
        )
