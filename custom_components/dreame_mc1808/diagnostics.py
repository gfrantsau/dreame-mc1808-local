from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry

from .const import CONF_POLL_INTERVAL, CONF_TOKEN, DOMAIN
from .coordinator import PROPERTIES


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    return {
        "config": {
            "host": entry.data.get("host"),
            "poll_interval": entry.options.get(
                CONF_POLL_INTERVAL, entry.data.get(CONF_POLL_INTERVAL)
            ),
            "token_configured": bool(entry.data.get(CONF_TOKEN)),
        },
        "device": {
            "model": coordinator.client.model,
            "device_id": coordinator.client.device_id,
            "properties": sorted(PROPERTIES),
        },
        "state": dict(coordinator.data),
    }
