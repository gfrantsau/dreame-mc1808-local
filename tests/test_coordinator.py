import asyncio
import importlib
import sys
import types

import pytest

from conftest import FakeHass, XiaomiSim, _mod, cloud_auth as ca


def run(coro):
    return asyncio.run(coro)


class _DUC:
    def __init__(self, hass, logger=None, name=None, update_interval=None, config_entry=None):
        self.hass, self.logger, self.name, self.data = hass, logger, name, None
        self.config_entry = config_entry

    async def async_shutdown(self):
        pass

    def __class_getitem__(cls, item):
        return cls

    def async_set_updated_data(self, data):
        self.data = data


@pytest.fixture
def coordinator_module():
    _mod("homeassistant.helpers.entity", DeviceInfo=dict)
    _mod("homeassistant.helpers.event", async_track_time_interval=lambda hass, cb, interval: (lambda: None))
    _mod("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=_DUC, UpdateFailed=Exception)
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules.pop("dreame_mc1808.coordinator", None)
    return importlib.import_module("dreame_mc1808.coordinator")


class Entry:
    def __init__(self):
        self.reauth_calls = 0

    def async_start_reauth(self, hass):
        self.reauth_calls += 1


def build(coordinator_module, sim):
    client = types.SimpleNamespace(host="1.2.3.4", cloud_device_id=lambda: "555")
    entry = Entry()
    coord = coordinator_module.Mc1808Coordinator(FakeHass(sim), client, 10, "u@x.y", "pw", "ru", entry)
    return coord, entry


def test_fast_map_refresh_interval_is_three_seconds(coordinator_module):
    assert coordinator_module.MAP_FAST_INTERVAL.total_seconds() == 3


def test_fast_refresh_requests_fresh_map_frame(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)

    requested = []

    async def fake_refresh(object_name=None):
        requested.append(object_name)

    async def fast_executor(func, *args):
        return func(*args)

    coord.hass.async_add_executor_job = fast_executor
    coordinator_module.request_map = lambda client: ("user/device/0", 123456789)

    coord.async_refresh_map = fake_refresh
    coord.data = {"status": 1}

    run(coord._async_fast_map_refresh(None))

    assert requested == ["user/device/0"]
    assert coord.data["map_robot_time"] == 123456789


def test_fast_status_refresh_interval_is_three_seconds(coordinator_module):
    assert coordinator_module.STATUS_FAST_INTERVAL.total_seconds() == 3


def test_fast_status_refresh_updates_status_and_charging_state(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 5, "charging_state": 2}

    async def fast_executor(func, *args):
        return {"status": 6, "charging_state": 1}

    coord.hass.async_add_executor_job = fast_executor
    run(coord._async_fast_status_refresh(None))

    assert coord.data["status"] == 6
    assert coord.data["charging_state"] == 1

def test_reauth_started_once_and_error_is_not_swallowed(coordinator_module):
    sim = XiaomiSim("2fa")
    coord, entry = build(coordinator_module, sim)
    for _ in range(3):                                   # three polling cycles
        with pytest.raises(ca.XiaomiCloudReauthRequired):
            run(coord.async_refresh_map())
    assert entry.reauth_calls == 1
    assert "two_factor" in coord.direct_map.last_error
    assert sim.count("sendEmailTicket") == 0             # polling never mails the user
    assert sim.logins == 1                               # and never repeats the password login


def test_periodic_refresh_swallows_but_still_triggers_reauth(coordinator_module):
    sim = XiaomiSim("captcha")
    coord, entry = build(coordinator_module, sim)
    run(coord._async_periodic_map_refresh(None))
    assert entry.reauth_calls == 1
