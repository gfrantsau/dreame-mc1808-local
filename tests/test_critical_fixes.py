"""Behavioral guards for the pause/stop and cleaning-payload bugs."""
import asyncio
import importlib
import json
import sys
import types
from pathlib import Path

from conftest import _mod, FakeHass, XiaomiSim


def run(coro):
    return asyncio.run(coro)


class _CoordinatorEntity:
    def __init__(self, coordinator, context=None):
        self.coordinator = coordinator

    def __class_getitem__(cls, item):
        return cls

    @property
    def available(self):
        return True

    def async_write_ha_state(self):
        pass

    async def async_added_to_hass(self):
        pass

    async def async_will_remove_from_hass(self):
        pass


class _DUC:
    def __init__(self, hass, logger=None, name=None, update_interval=None, config_entry=None):
        self.hass, self.data = hass, None

    def __class_getitem__(cls, item):
        return cls

    async def async_request_refresh(self):
        pass

    async def async_shutdown(self):
        pass

    def async_set_updated_data(self, data):
        self.data = data


def _setup():
    _mod("homeassistant.helpers.entity", DeviceInfo=dict)
    _mod("homeassistant.helpers.event",
         async_track_time_interval=lambda *a, **k: (lambda: None),
         async_call_later=lambda *a, **k: (lambda: None))
    _mod("homeassistant.helpers.update_coordinator",
         DataUpdateCoordinator=_DUC, UpdateFailed=Exception, CoordinatorEntity=_CoordinatorEntity)
    _mod("homeassistant.components.vacuum",
         StateVacuumEntity=object,
         VacuumActivity=types.SimpleNamespace(CLEANING="cleaning", IDLE="idle", PAUSED="paused",
                                              RETURNING="returning", DOCKED="docked", ERROR="error"),
         VacuumEntityFeature=types.SimpleNamespace(STATE=1, START=2, PAUSE=4, STOP=8, RETURN_HOME=16,
                                                   LOCATE=32, FAN_SPEED=64, SEND_COMMAND=128))
    _mod("homeassistant.helpers.entity_platform", async_get_current_platform=lambda: None)
    for name in ("dreame_mc1808.coordinator", "dreame_mc1808.entity", "dreame_mc1808.vacuum"):
        sys.modules.pop(name, None)
    coord_mod = importlib.import_module("dreame_mc1808.coordinator")
    vac_mod = importlib.import_module("dreame_mc1808.vacuum")
    return coord_mod, vac_mod


class CapturingClient:
    def __init__(self):
        self.host = "1.2.3.4"
        self.calls = []

    def cloud_device_id(self):
        return "555"

    def call_action(self, siid, aiid, params=None):
        self.calls.append((siid, aiid, params or []))

    def get_properties(self, properties):
        return {name: 0 for name in properties}


def _coordinator(coord_mod):
    client = CapturingClient()
    return coord_mod.Mc1808Coordinator(FakeHass(XiaomiSim()), client, 10, "u@x.y", "pw", "ru", None), client



def test_remote_control_ignores_known_miio_decode_error():
    coord_mod, vac_mod = _setup()

    class RemoteErrorClient(CapturingClient):
        def call_action(self, siid, aiid, params=None):
            self.calls.append((siid, aiid, params or []))
            if siid == vac_mod.SIID_REMOTE:
                raise UnboundLocalError(
                    "cannot access local variable 'decoded' where it is not associated with a value"
                )

    client = RemoteErrorClient()
    coord = coord_mod.Mc1808Coordinator(
        FakeHass(XiaomiSim()), client, 10, "u@x.y", "pw", "ru", None
    )
    vac = vac_mod.Mc1808Vacuum(coord)
    vac.hass = coord.hass

    run(vac.async_remote_start("0", "0"))

    assert client.calls == [(vac_mod.SIID_REMOTE, vac_mod.REMOTE_AIID_START, [
        {"piid": 1, "value": "0"},
        {"piid": 2, "value": "0"},
    ])]



def test_remote_control_ignores_miio_bytes_type_error():
    coord_mod, vac_mod = _setup()

    class RemoteTypeErrorClient(CapturingClient):
        def call_action(self, siid, aiid, params=None):
            self.calls.append((siid, aiid, params or []))
            if siid == vac_mod.SIID_REMOTE:
                raise TypeError("byte indices must be integers or slices, not str")

    client = RemoteTypeErrorClient()
    coord = coord_mod.Mc1808Coordinator(
        FakeHass(XiaomiSim()), client, 10, "u@x.y", "pw", "ru", None
    )
    vac = vac_mod.Mc1808Vacuum(coord)
    vac.hass = coord.hass

    run(vac.async_remote_move(200, 0))

    assert client.calls == [(vac_mod.SIID_REMOTE, vac_mod.REMOTE_AIID_START, [
        {"piid": 1, "value": "0"},
        {"piid": 2, "value": "200"},
    ])]



def test_non_remote_unbound_local_error_is_not_suppressed():
    coord_mod, vac_mod = _setup()

    class BrokenClient(CapturingClient):
        def call_action(self, siid, aiid, params=None):
            raise UnboundLocalError(
                "cannot access local variable 'decoded' where it is not associated with a value"
            )

    client = BrokenClient()
    coord = coord_mod.Mc1808Coordinator(
        FakeHass(XiaomiSim()), client, 10, "u@x.y", "pw", "ru", None
    )
    vac = vac_mod.Mc1808Vacuum(coord)
    vac.hass = coord.hass

    try:
        run(vac.async_stop())
    except UnboundLocalError:
        pass
    else:
        raise AssertionError("Non-remote UnboundLocalError must propagate")


def test_pause_uses_vacuum_stop_sweeping_and_stop_uses_clean_stop():
    coord_mod, vac_mod = _setup()
    coord, client = _coordinator(coord_mod)
    vac = vac_mod.Mc1808Vacuum(coord)
    vac.hass = coord.hass
    run(vac.async_pause())
    run(vac.async_stop())
    assert client.calls[0][:2] == (3, 2)     # pause = 3.2 stop-sweeping
    assert client.calls[1][:2] == (18, 2)    # stop  = 18.2 stop-clean


def test_charging_state_overrides_stale_returning_status():
    coord_mod, vac_mod = _setup()
    coord, _ = _coordinator(coord_mod)
    coord.data = {"status": 5, "charging_state": 1, "fault": 0}
    vac = vac_mod.Mc1808Vacuum(coord)
    assert vac.activity == "docked"


def test_zone_payload_is_flat_and_room_payload_uses_selects():
    coord_mod, _ = _setup()
    coord, client = _coordinator(coord_mod)
    run(coord.async_clean_zone(100, 200, 600, 700, repeats=2, fan_speed=1, water_level=3))
    siid, aiid, params = client.calls[-1]
    assert (siid, aiid) == (18, 1)
    payload = json.loads(params[1]["value"])
    assert payload == {"areas": [[100, 200, 600, 700, 2, 1, 3]]}
    assert params[0]["value"] == 19          # CLEAN_MODE_ZONE

    run(coord.async_clean_rooms([4, 6], repeats=1, fan_speed=2, water_level=3))
    payload = json.loads(client.calls[-1][2][1]["value"])
    assert payload == {"selects": [[4, 1, 2, 3, 1], [6, 1, 2, 3, 1]]}


def test_vacuum_source_has_no_removed_movement_session_api():
    source = (Path(__file__).parents[1] / "custom_components" / "dreame_mc1808" / "vacuum.py").read_text()
    assert "async_begin_movement_session" not in source
    assert "async_finish_movement_session" not in source
