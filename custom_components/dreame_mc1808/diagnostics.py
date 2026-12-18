from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry

from .const import CONF_POLL_INTERVAL, CONF_TOKEN, DOMAIN
from .coordinator import PROPERTIES


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    snapshot = coordinator.direct_map.snapshot
    return {
        "config": {
            "host": entry.data.get("host"),
            "poll_interval": entry.options.get(CONF_POLL_INTERVAL, entry.data.get(CONF_POLL_INTERVAL)),
            "token_configured": bool(entry.data.get(CONF_TOKEN)),
        },
        "device": {
            "model": coordinator.client.model,
            "device_id": coordinator.device_uid,
            "properties": sorted(PROPERTIES),
        },
        "state": dict(coordinator.data or {}),
        "map": {
            "available": snapshot is not None,
            "last_error": coordinator.direct_map.last_error,
            "room_count": len(snapshot.rooms) if snapshot else 0,
            "fetched_at": snapshot.fetched_at.isoformat() if snapshot else None,
        },
    }
