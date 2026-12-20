import asyncio
import importlib
import time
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

    async def async_request_refresh(self):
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
    client = types.SimpleNamespace(
        host="1.2.3.4",
        cloud_device_id=lambda: "555",
        call_action=lambda *args: None,
    )
    entry = Entry()
    coord = coordinator_module.Mc1808Coordinator(FakeHass(sim), client, 10, "u@x.y", "pw", "ru", entry)
    return coord, entry


def test_refresh_map_remembers_robot_returned_object_name(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)

    requested = []

    async def fake_direct_refresh(object_name=None, persist_cache=True):
        requested.append((object_name, persist_cache))
        return types.SimpleNamespace(
            vacuum_position=None,
            fetched_at=types.SimpleNamespace(isoformat=lambda: "2026-12-19T10:00:00+00:00"),
        )

    coord.direct_map.async_refresh = fake_direct_refresh
    run(coord.async_refresh_map(object_name="user/device/new-map", persist_cache=False))

    assert coord._map_object_name == "user/device/new-map"
    assert requested == [("user/device/new-map", False)]


def test_refresh_map_uses_the_fresh_object_name(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)

    requested = []

    def fake_request_map(client):
        return ("user/device/regenerated-map", 123456)

    async def fake_refresh(object_name=None, persist_cache=True):
        requested.append((object_name, persist_cache))
        return types.SimpleNamespace(
            vacuum_position=None,
            fetched_at=types.SimpleNamespace(isoformat=lambda: "2026-12-19T10:00:00+00:00"),
        )

    async def fast_executor(func, *args):
        return func(*args)

    coord.hass.async_add_executor_job = fast_executor
    coordinator_module.request_map = fake_request_map
    coord.direct_map.async_refresh = fake_refresh

    result = run(coord.async_refresh_map(request_fresh_frame=True, persist_cache=False))

    assert result is True
    assert requested == [("user/device/regenerated-map", False)]
    assert coord._map_object_name == "user/device/regenerated-map"
    assert coord.last_map_request == 123456


def test_fast_mapping_does_not_create_or_reset_movement_trail_session(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 1, "operating_mode": 21}
    coord.direct_map.movement_trail = [[10, 20]]
    coord.direct_map.movement_trail_session = "existing"
    coord._movement_session_active = False
    coord._movement_trail_recording_active = False
    coord.client.get_properties = lambda properties: {
        "status": 1,
        "operating_mode": 21,
        "charging_state": 2,
        "battery": 80,
        "clean_area": 0,
        "clean_time": 0,
        "clean_status": 0,
    }

    run(coord._async_fast_status_refresh(None))

    assert coord._movement_session_active is False
    assert coord._movement_trail_recording_active is False
    assert coord.direct_map.movement_trail == [[10, 20]]
    assert coord.direct_map.movement_trail_session == "existing"


def test_start_map_regeneration_uses_fast_mapping_mode(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    calls = []
    coord.client.call_action = lambda *args: calls.append(args)
    run(coord.async_start_map_regeneration())

    assert calls[-1] == (18, 1, [{"piid": 1, "value": 21}])
    assert coord._map_object_name is None


def test_fast_map_refresh_interval_is_three_seconds(coordinator_module):
    assert coordinator_module.MAP_FAST_INTERVAL.total_seconds() == 3


def test_fast_refresh_requests_a_fresh_map_frame_every_cycle(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)

    requested = []

    async def fake_refresh(**kwargs):
        requested.append(kwargs)
        return True

    coord.async_refresh_map = fake_refresh
    coord.data = {"status": 1, "charging_state": 2, "operating_mode": 2}

    run(coord._async_fast_map_refresh(None))
    coord._last_map_fetch = 0.0
    run(coord._async_fast_map_refresh(None))

    assert requested == [
        {"persist_cache": False, "request_fresh_frame": True, "skip_if_busy": True},
        {"persist_cache": False, "request_fresh_frame": True, "skip_if_busy": True},
    ]




def test_fast_status_refresh_interval_is_three_seconds(coordinator_module):
    assert coordinator_module.STATUS_FAST_INTERVAL.total_seconds() == 3


def test_fast_status_refresh_updates_water_tank_independently(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "water_box": 0}

    requested = {}

    def fake_get_properties(properties):
        requested.update(properties)
        return {
            "status": 2,
            "water_box": 1,
        }

    coord.client.get_properties = fake_get_properties
    run(coord._async_fast_status_refresh(None))

    assert requested["water_box"] == (18, 9)
    assert coord.data["water_box"] == 1


def test_manual_remote_control_is_map_tracking_even_when_status_is_idle(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 0}
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 2,
        "charging_state": 4,
        "operating_mode": 13,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == [{"request_fresh_frame": True, "persist_cache": True}]
    assert coord._map_tracking_active is True
    assert coord._map_fast_mapping_active is False


def test_manual_remote_control_gets_live_map_updates_without_creating_cleaning_trail(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 13}
    coord._movement_session_active = False
    coord._movement_trail_recording_active = False
    coord._last_map_fetch = 0.0
    called = []

    async def fake_refresh(**kwargs):
        called.append(kwargs)
        return True

    coord.async_refresh_map = fake_refresh
    run(coord._async_fast_map_refresh(None))

    assert called == [{
        "persist_cache": False,
        "request_fresh_frame": True,
        "skip_if_busy": True,
    }]
    assert coord._movement_trail_recording_active is False


def test_exiting_manual_remote_control_schedules_final_map_refresh(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 13}
    coord._map_tracking_active = True
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 2,
        "charging_state": 4,
        "operating_mode": 0,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == [{"request_fresh_frame": True, "persist_cache": False}]
    assert coord._map_tracking_active is False


def test_idle_status_does_not_schedule_map_refresh(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 2}
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 2,
        "charging_state": 4,
        "operating_mode": 2,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == []


def test_starting_cleaning_schedules_one_map_refresh(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 2}
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 1,
        "charging_state": 2,
        "operating_mode": 2,
        "clean_area": 0,
        "clean_time": 0,
        "clean_status": 0,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == [{"request_fresh_frame": True, "persist_cache": True}]


def test_pause_schedules_a_final_map_refresh(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 1, "charging_state": 2, "operating_mode": 2}
    coord._map_tracking_active = True
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 3,
        "charging_state": 2,
        "operating_mode": 2,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == [{"request_fresh_frame": True, "persist_cache": False}]


def test_returning_to_charging_schedules_a_final_map_refresh(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 5, "charging_state": 2, "operating_mode": 2}
    coord._map_tracking_active = True
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 5,
        "charging_state": 1,
        "operating_mode": 2,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == [{"request_fresh_frame": True, "persist_cache": False}]


def test_cleaning_to_returning_keeps_continuous_map_tracking(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 1, "charging_state": 2, "operating_mode": 2}
    coord._map_tracking_active = True
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 5,
        "charging_state": 2,
        "operating_mode": 2,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == []


def test_fast_mapping_end_schedules_a_final_map_refresh(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 21}
    coord._map_tracking_active = True
    coord._map_fast_mapping_active = True
    scheduled = []
    coord._schedule_map_refresh = lambda **kwargs: scheduled.append(kwargs)
    coord.client.get_properties = lambda properties: {
        "status": 2,
        "charging_state": 4,
        "operating_mode": 2,
    }

    run(coord._async_fast_status_refresh(None))

    assert scheduled == [{"request_fresh_frame": True, "persist_cache": False}]


def test_fast_map_refresh_is_not_started_while_idle(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 2, "charging_state": 4, "operating_mode": 2}
    called = []

    async def fake_refresh(**kwargs):
        called.append(kwargs)
        return True

    coord.async_refresh_map = fake_refresh
    run(coord._async_fast_map_refresh(None))

    assert called == []


def test_map_refresh_skips_when_a_background_refresh_is_busy(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    run(coord._map_refresh_lock.acquire())

    called = []

    async def fake_direct_refresh(**kwargs):
        called.append(kwargs)
        return None

    coord.direct_map.async_refresh = fake_direct_refresh
    result = run(coord.async_refresh_map(skip_if_busy=True))

    coord._map_refresh_lock.release()

    assert result is False
    assert called == []


def test_no_periodic_map_polling_remains(coordinator_module):
    assert not hasattr(coordinator_module.Mc1808Coordinator, "_async_periodic_map_refresh")
    assert not hasattr(coordinator_module, "MAP_POLL_INTERVAL")


def test_fast_status_refresh_updates_status_charging_and_battery(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 5, "charging_state": 2, "battery": 40}

    coord.client.get_properties = lambda properties: {
        "status": 6,
        "charging_state": 1,
        "battery": 39,
    }
    run(coord._async_fast_status_refresh(None))

    assert coord.data["status"] == 6
    assert coord.data["charging_state"] == 1
    assert coord.data["battery"] == 39
    assert coordinator_module.STATUS_PROPERTIES["battery"] == (2, 1)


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


def test_scheduled_map_refresh_starts_reauth_on_cloud_failure(coordinator_module):
    sim = XiaomiSim("captcha")
    coord, entry = build(coordinator_module, sim)

    async def fake_direct_refresh(**kwargs):
        raise ca.XiaomiCloudReauthRequired("captcha")

    coord.direct_map.async_refresh = fake_direct_refresh
    run(coord._async_run_scheduled_map_refresh(request_fresh_frame=False, persist_cache=True))

    assert entry.reauth_calls == 1


def test_movement_trail_is_shared_and_persistent(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)

    coord.direct_map.movement_trail = []
    coord.direct_map.movement_trail_session = None
    coord.direct_map.snapshot = types.SimpleNamespace(
        vacuum_position={"x": 1, "y": 2},
        charger={"x": 90, "y": 91},
        raw_map=b"raw",
        image=b"image",
        rooms=[],
        map_name="0",
        calibration_points=[],
        fetched_at=types.SimpleNamespace(isoformat=lambda: "2026-12-19T10:00:00+00:00"),
    )

    run(coord.async_begin_movement_session())
    session = coord.direct_map.movement_trail_session

    assert session
    assert coord.direct_map.movement_trail == []
    assert coord.data["movement_trail"] == []
    assert coord.data["movement_trail_session"] == session

    coord._movement_trail_recording_active = True
    run(coord.async_record_movement_position({"x": 100, "y": 200}))
    run(coord.async_record_movement_position({"x": 120, "y": 220}))
    assert coord.direct_map.movement_trail == [[100, 200], [120, 220]]
    assert coord.data["movement_trail"] == [[100, 200], [120, 220]]

    run(coord.async_finish_movement_session())
    assert coord._movement_session_active is False
    assert coord._movement_trail_recording_active is False
    assert coord.data["movement_trail"] == [[100, 200], [120, 220]]


def test_new_cleaning_session_resets_trail_but_pause_does_not(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)

    coord.direct_map.movement_trail = [[1, 2], [3, 4]]
    coord.direct_map.movement_trail_session = "old"
    coord._movement_session_active = False
    run(coord.async_begin_movement_session())
    assert coord.direct_map.movement_trail == []
    assert coord.direct_map.movement_trail_session != "old"


def test_fast_map_refresh_does_not_persist_full_map_every_frame(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 1}
    coord._movement_session_active = True
    coord._movement_trail_recording_active = True
    coord.direct_map.movement_trail = []
    coord.direct_map.movement_trail_session = "session-1"
    coord.direct_map.snapshot = types.SimpleNamespace(vacuum_position={"x": 1, "y": 2})

    persisted = []

    async def fake_persist():
        persisted.append(1)

    async def fake_direct_refresh(object_name=None, persist_cache=True):
        coord.direct_map.snapshot = types.SimpleNamespace(
            vacuum_position={"x": 1, "y": 2},
            charger={"x": 3, "y": 4},
            raw_map=b"raw",
            image=b"image",
            rooms=[],
            map_name="0",
            calibration_points=[],
            fetched_at=types.SimpleNamespace(
                isoformat=lambda: "2026-12-19T10:00:00+00:00"
            ),
        )
        return coord.direct_map.snapshot

    coord.direct_map.async_persist_cache = fake_persist
    coord.direct_map.async_refresh = fake_direct_refresh
    coord._last_cache_persist = time.monotonic()

    run(coord.async_refresh_map(object_name="user/device/0", persist_cache=False))
    assert persisted == []


def test_fast_map_refresh_records_shared_trail_and_publishes_it(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 1}
    coord._movement_session_active = True
    coord._movement_trail_recording_active = True

    class Snapshot:
        vacuum_position = {"x": 10, "y": 20}
        charger = {"x": 5, "y": 6}
        raw_map = b"raw"
        image = b"image"
        rooms = []
        map_name = "0"
        calibration_points = []
        fetched_at = types.SimpleNamespace(isoformat=lambda: "2026-12-19T10:00:00+00:00")

    async def fake_direct_refresh(object_name=None, persist_cache=True):
        coord.direct_map.snapshot = Snapshot()
        return coord.direct_map.snapshot

    coord.direct_map.async_refresh = fake_direct_refresh
    run(coord.async_refresh_map(object_name="user/device/0"))
    assert coord.direct_map.movement_trail[-1] == [10, 20]
    assert coord.data["movement_trail"][-1] == [10, 20]
    assert coord.data["movement_trail_session"] == coord.direct_map.movement_trail_session

def test_zone_navigation_does_not_record_trail_until_cleaning_progress(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.direct_map.snapshot = None
    coord.client.get_properties = lambda properties: {
        "status": 1,
        "charging_state": 2,
        "clean_area": 0,
        "clean_time": 0,
        "clean_status": 0,
    }

    run(coord.async_begin_movement_session())
    run(coord._async_fast_status_refresh(None))

    assert coord._movement_session_active is True
    assert coord._movement_trail_recording_active is False
    assert coord.direct_map.movement_trail == []

    coord.direct_map.snapshot = types.SimpleNamespace(
        vacuum_position={"x": 60, "y": 70},
        charger={"x": 5, "y": 6},
        raw_map=b"raw",
        image=b"image",
        rooms=[],
        map_name="0",
        calibration_points=[],
        fetched_at=types.SimpleNamespace(isoformat=lambda: "2026-12-19T10:00:00+00:00"),
    )
    coord.client.get_properties = lambda properties: {
        "status": 1,
        "charging_state": 2,
        "clean_area": 0.1,
        "clean_time": 1,
        "clean_status": 5,
    }
    run(coord._async_fast_status_refresh(None))

    assert coord._movement_trail_recording_active is True
    assert coord.direct_map.movement_trail == [[60, 70]]


def test_returning_does_not_record_trail(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord._movement_session_active = True
    coord._movement_trail_recording_active = True
    coord.direct_map.movement_trail = [[10, 20], [30, 40]]
    coord.direct_map.movement_trail_session = "session-1"
    coord.direct_map.snapshot = types.SimpleNamespace(vacuum_position={"x": 90, "y": 91})
    coord.client.get_properties = lambda properties: {
        "status": 5,
        "charging_state": 2,
        "clean_area": 12,
        "clean_time": 30,
        "clean_status": 50,
    }

    run(coord._async_fast_status_refresh(None))

    assert coord._movement_trail_recording_active is False
    assert coord.direct_map.movement_trail == [[10, 20], [30, 40]]


def test_fast_status_does_not_reset_a_paused_session(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord.data = {"status": 3, "charging_state": 2}
    coord.direct_map.movement_trail = [[1, 2], [3, 4]]
    coord.direct_map.movement_trail_session = "session-1"
    coord._movement_session_active = False
    coord._last_status_seen = 3

    coord.client.get_properties = lambda properties: {"status": 1, "charging_state": 2}
    run(coord._async_fast_status_refresh(None))

    assert coord._movement_session_active is True
    assert coord.direct_map.movement_trail == [[1, 2], [3, 4]]
    assert coord.direct_map.movement_trail_session == "session-1"


def test_finished_session_keeps_last_real_vacuum_point_not_charger(coordinator_module):
    sim = XiaomiSim("ok")
    coord, _ = build(coordinator_module, sim)
    coord._movement_session_active = True
    coord.direct_map.movement_trail = [[10, 20]]
    coord.direct_map.movement_trail_session = "session-1"
    coord.direct_map.snapshot = types.SimpleNamespace(
        vacuum_position=None,
        charger={"x": 90, "y": 91},
    )
    coord.data = {
        "movement_trail": [[10, 20]],
        "movement_trail_session": "session-1",
    }

    run(coord.async_finish_movement_session())

    assert coord._movement_session_active is False
    assert coord.direct_map.movement_trail == [[10, 20]]
    assert coord.data["movement_trail"] == [[10, 20]]
