"""Behavioral tests for the config-entry and registry migrations."""
import asyncio
import importlib.util
import sys
import types

from conftest import ROOT, _mod


def _load_pkg():
    """Load the real package initializer with only the runtime dependencies stubbed."""
    class _DUC:
        def __init__(self, *a, **k):
            self.data = None

        def __class_getitem__(cls, item):
            return cls

    class _CE:
        def __init__(self, coordinator, context=None):
            self.coordinator = coordinator

        def __class_getitem__(cls, item):
            return cls

    _mod("homeassistant.helpers.entity", DeviceInfo=dict)
    _mod("homeassistant.helpers.event", async_track_time_interval=lambda *a, **k: (lambda: None))
    _mod(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=_DUC,
        UpdateFailed=Exception,
        CoordinatorEntity=_CE,
    )
    _mod(
        "homeassistant.helpers.entity_registry",
        async_get=lambda hass: hass.er,
        async_entries_for_config_entry=lambda reg, eid: reg.entities,
    )
    _mod("homeassistant.helpers.device_registry", async_get=lambda hass: hass.dr)
    _mod("homeassistant.exceptions", ConfigEntryNotReady=RuntimeError)

    # The migration helpers live in __init__.py. Keep their imports lightweight so
    # these tests exercise the real package code without loading the full platforms.
    client = types.ModuleType("dreame_mc1808.client")
    client.Mc1808Client = object
    coordinator = types.ModuleType("dreame_mc1808.coordinator")
    coordinator.Mc1808Coordinator = object
    sys.modules["dreame_mc1808.client"] = client
    sys.modules["dreame_mc1808.coordinator"] = coordinator
    sys.modules.pop("dreame_mc1808", None)

    spec = importlib.util.spec_from_file_location(
        "dreame_mc1808",
        ROOT / "__init__.py",
        submodule_search_locations=[str(ROOT)],
    )
    assert spec and spec.loader
    pkg = importlib.util.module_from_spec(spec)
    sys.modules["dreame_mc1808"] = pkg
    spec.loader.exec_module(pkg)
    return pkg


class _CE:
    def async_update_entry(self, entry, **kw):
        for key, value in kw.items():
            setattr(entry, key, value)
        return True


def test_credentials_are_consolidated_into_data_and_version_bumped():
    pkg = _load_pkg()
    hass = types.SimpleNamespace(config_entries=_CE())
    entry = types.SimpleNamespace(
        version=1, minor_version=0, unique_id=None,
        data={"host": "h", "token": "t"},
        options={"cloud_username": "u", "cloud_password": "p", "cloud_server": "ru", "poll_interval": 10},
    )
    assert asyncio.run(pkg.async_migrate_entry(hass, entry)) is True
    assert entry.version == 2 and entry.minor_version == 3
    assert entry.data["cloud_password"] == "p"
    assert "cloud_password" not in entry.options
    assert entry.options["poll_interval"] == 10


class _Ent:
    def __init__(self, entity_id, domain, unique_id):
        self.entity_id, self.domain, self.platform, self.unique_id = entity_id, domain, "dreame_mc1808", unique_id


class _ER:
    def __init__(self, entities):
        self.entities = entities

    def async_get_entity_id(self, domain, platform, uid):
        for e in self.entities:
            if e.domain == domain and e.platform == platform and e.unique_id == uid:
                return e.entity_id
        return None

    def async_update_entity(self, entity_id, new_unique_id):
        for e in self.entities:
            if e.entity_id == entity_id:
                e.unique_id = new_unique_id


class _Dev:
    def __init__(self, identifiers):
        self.id, self.identifiers = "dev1", identifiers


class _DR:
    def __init__(self, device):
        self.device = device

    def async_get_device(self, identifiers):
        return self.device if self.device.identifiers == identifiers else None

    def async_update_device(self, device_id, new_identifiers):
        self.device.identifiers = new_identifiers


def test_registry_is_rekeyed_from_ip_to_did():
    pkg = _load_pkg()
    entities = [_Ent("vacuum.bot", "vacuum", "1.2.3.4_vacuum"),
                _Ent("sensor.bot_battery", "sensor", "1.2.3.4_battery")]
    device = _Dev({("dreame_mc1808", "1.2.3.4")})
    entry = types.SimpleNamespace(entry_id="e1", unique_id="dreame.vacuum.mc1808:1.2.3.4")
    hass = types.SimpleNamespace(er=_ER(entities), dr=_DR(device), config_entries=_CE())
    pkg._async_migrate_registry(hass, entry, "1.2.3.4", "555")
    assert entities[0].unique_id == "555_vacuum"
    assert entities[1].unique_id == "555_battery"
    assert device.identifiers == {("dreame_mc1808", "555")}
    assert entry.unique_id == "dreame.vacuum.mc1808:555"


class _DRScoped:
    """Device registry exposing the config-entry-scoped Home Assistant API."""

    def __init__(self, device):
        self.device = device
        self.calls = []

    def async_get_device_by_identifier(self, identifier, config_entry_id):
        self.calls.append((identifier, config_entry_id))
        return self.device if self.device and identifier in self.device.identifiers else None

    def async_update_device(self, device_id, new_identifiers):
        self.device.identifiers = new_identifiers


def test_registry_migration_uses_config_entry_scoped_device_lookup():
    pkg = _load_pkg()
    entities = [_Ent("vacuum.bot", "vacuum", "1.2.3.4_vacuum")]
    device = _Dev({("dreame_mc1808", "1.2.3.4")})
    dev_reg = _DRScoped(device)
    entry = types.SimpleNamespace(entry_id="entry-123", unique_id="dreame.vacuum.mc1808:1.2.3.4")
    hass = types.SimpleNamespace(er=_ER(entities), dr=dev_reg, config_entries=_CE())

    pkg._async_migrate_registry(hass, entry, "1.2.3.4", "555")

    assert dev_reg.calls == [
        (("dreame_mc1808", "1.2.3.4"), "entry-123"),
        (("dreame_mc1808", "555"), "entry-123"),
    ]
    assert device.identifiers == {("dreame_mc1808", "555")}
    assert entry.unique_id == "dreame.vacuum.mc1808:555"

