from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .client import Mc1808Client
from .const import (
    CONF_CLOUD_PASSWORD, CONF_CLOUD_SERVER, CONF_CLOUD_USERNAME,
    CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL, DOMAIN, MODEL,
)
from .coordinator import Mc1808Coordinator

PLATFORMS = [
    Platform.VACUUM, Platform.BUTTON, Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SELECT, Platform.SWITCH,
    Platform.TEXT, Platform.TIME, Platform.SENSOR, Platform.IMAGE,
]

_CLOUD_KEYS = (CONF_CLOUD_USERNAME, CONF_CLOUD_PASSWORD, CONF_CLOUD_SERVER)


async def async_setup(hass: HomeAssistant, config) -> bool:
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """v1 -> v2 and minor < 3: credentials live only in entry.data."""
    if entry.version > 2:
        return False
    data = dict(entry.data)
    options = dict(entry.options)
    for key in _CLOUD_KEYS:
        if key in options:
            data[key] = options.pop(key)
    hass.config_entries.async_update_entry(
        entry, data=data, options=options, version=2, minor_version=3
    )
    return True


@callback
def _async_migrate_registry(hass: HomeAssistant, entry: ConfigEntry, old_base: str, new_base: str) -> None:
    """Re-key entities/device from the IP to the stable miio did (no orphaned entities)."""
    if old_base == new_base:
        return
    ent_reg = er.async_get(hass)
    prefix = f"{old_base}_"
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        uid = entity.unique_id
        if uid == old_base:
            new_uid = new_base
        elif uid.startswith(prefix):
            new_uid = new_base + "_" + uid[len(prefix):]
        else:
            continue
        if ent_reg.async_get_entity_id(entity.domain, entity.platform, new_uid) is None:
            ent_reg.async_update_entity(entity.entity_id, new_unique_id=new_uid)

    dev_reg = dr.async_get(hass)
    get_device_by_identifier = getattr(dev_reg, "async_get_device_by_identifier", None)
    if get_device_by_identifier is not None:
        # Home Assistant 2026.8+: identifiers are unique only within a config entry.
        device = get_device_by_identifier((DOMAIN, old_base), entry.entry_id)
        new_device = get_device_by_identifier((DOMAIN, new_base), entry.entry_id)
    else:
        # Keep compatibility with the integration's Home Assistant 2024.12 minimum.
        device = dev_reg.async_get_device(identifiers={(DOMAIN, old_base)})
        new_device = dev_reg.async_get_device(identifiers={(DOMAIN, new_base)})
    if device is not None and new_device is None:
        dev_reg.async_update_device(device.id, new_identifiers={(DOMAIN, new_base)})

    if entry.unique_id == f"{MODEL}:{old_base}":
        hass.config_entries.async_update_entry(entry, unique_id=f"{MODEL}:{new_base}")


@callback
def _async_remove_deprecated_entities(
    hass: HomeAssistant, entry: ConfigEntry, device_uid: str
) -> None:
    """Remove entities that are no longer part of the public integration UI."""
    ent_reg = er.async_get(hass)
    deprecated_unique_ids = {
        f"{device_uid}_voice_package_text",
        f"{device_uid}_warn_code",
        f"{device_uid}_set_voice",
        f"{device_uid}_clean_status",
    }
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity.unique_id in deprecated_unique_ids:
            ent_reg.async_remove(entity.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    host = entry.data.get("host")
    token = entry.data.get("token")
    if not host or not token:
        raise ConfigEntryNotReady("Missing host/token in config entry")
    client = Mc1808Client(host, token)
    try:
        info = await hass.async_add_executor_job(client.info)
    except Exception as err:  # noqa: BLE001
        raise ConfigEntryNotReady("Unable to connect to Dreame MC1808") from err
    model = getattr(info, "model", None)
    if model and model != MODEL:
        raise ConfigEntryNotReady(f"Unsupported model: {model}")

    device_uid = await hass.async_add_executor_job(client.cloud_device_id)
    _async_migrate_registry(hass, entry, str(host), device_uid)
    _async_remove_deprecated_entities(hass, entry, device_uid)

    poll_interval = int(entry.options.get(CONF_POLL_INTERVAL, entry.data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)))
    # Credentials are stored only in entry.data (options hold behavioural settings).
    cloud_username = str(entry.data.get(CONF_CLOUD_USERNAME, ""))
    cloud_password = str(entry.data.get(CONF_CLOUD_PASSWORD, ""))
    cloud_server = str(entry.data.get(CONF_CLOUD_SERVER, "ru"))
    coordinator = Mc1808Coordinator(
        hass, client, poll_interval, cloud_username, cloud_password, cloud_server, entry
    )
    # first_refresh raises ConfigEntryNotReady itself on UpdateFailed; do not mask it.
    await coordinator.async_config_entry_first_refresh()
    # Cloud map init must not block local control; it handles its own errors.
    await coordinator.async_initialize_map()

    hass.data[DOMAIN][entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if coordinator:
            await coordinator.async_will_remove_from_hass()
    return unloaded
