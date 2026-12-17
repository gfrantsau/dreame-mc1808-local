from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .client import Mc1808Client
from .const import (
    CONF_CLOUD_PASSWORD, CONF_CLOUD_SERVER, CONF_CLOUD_USERNAME,
    CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL, DOMAIN, MODEL,
)
from .coordinator import Mc1808Coordinator

PLATFORMS = [
    Platform.VACUUM, Platform.SENSOR, Platform.SELECT, Platform.NUMBER,
    Platform.SWITCH, Platform.BUTTON, Platform.IMAGE, Platform.TEXT, Platform.TIME,
]


async def async_setup(hass: HomeAssistant, config) -> bool:
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = Mc1808Client(entry.data["host"], entry.data["token"])
    try:
        info = await hass.async_add_executor_job(client.info)
    except Exception as err:  # noqa: BLE001
        raise ConfigEntryNotReady("Unable to connect to Dreame MC1808") from err

    model = getattr(info, "model", None)
    if model and model != MODEL:
        raise ConfigEntryNotReady(f"Unsupported model: {model}")

    poll_interval = int(entry.options.get(CONF_POLL_INTERVAL, entry.data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)))

    # Credentials are initially stored in config-entry data. Options flow updates
    # them in entry.options later, so prefer options but preserve the initial values.
    cloud_username = str(entry.options.get(CONF_CLOUD_USERNAME, entry.data.get(CONF_CLOUD_USERNAME, "")))
    cloud_password = str(entry.options.get(CONF_CLOUD_PASSWORD, entry.data.get(CONF_CLOUD_PASSWORD, "")))
    cloud_server = str(entry.options.get(CONF_CLOUD_SERVER, entry.data.get(CONF_CLOUD_SERVER, "ru")))
    coordinator = Mc1808Coordinator(
        hass, client, poll_interval, cloud_username, cloud_password, cloud_server, entry
    )
    try:
        await coordinator.async_config_entry_first_refresh()
        await coordinator.async_initialize_map()
    except Exception as err:  # noqa: BLE001
        raise ConfigEntryNotReady("Unable to read Dreame MC1808 state") from err

    hass.data[DOMAIN][entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
        if coordinator:
            await coordinator.async_will_remove_from_hass()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded
