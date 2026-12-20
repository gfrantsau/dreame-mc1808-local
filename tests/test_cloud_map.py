from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from conftest import FakeHass, _Store, XiaomiSim
from dreame_mc1808 import cloud_map


def run(coro):
    return asyncio.run(coro)


def make_map():
    hass = FakeHass(XiaomiSim("ok"))
    direct_map = cloud_map.DirectDreameMap(hass, "555", "u@x.y", "pw", "ru")
    direct_map.cloud.async_get_map = lambda *args, **kwargs: asyncio.sleep(0, result=b"raw")
    return direct_map


def snapshot(position, calibration_points=None):
    return cloud_map.MapSnapshot(
        image=b"png",
        raw_map=b"raw",
        fetched_at=datetime.now(timezone.utc),
        source="direct_cloud",
        rooms=[],
        vacuum_position=position,
        charger=None,
        map_name="0",
        calibration_points=calibration_points or [
            {"vacuum": {"x": 0, "y": 0}, "map": {"x": 0, "y": 0}},
            {"vacuum": {"x": 100, "y": 0}, "map": {"x": 10, "y": 20}},
            {"vacuum": {"x": 0, "y": 100}, "map": {"x": 30, "y": 40}},
        ],
    )


def test_last_robot_map_position_persists_across_restart(monkeypatch):
    _Store._data.clear()
    direct_map = make_map()
    monkeypatch.setattr(
        direct_map,
        "_parse_raw_map",
        lambda raw: snapshot({"x": 100.0, "y": 100.0}),
    )

    run(direct_map.async_refresh(persist_cache=False))

    assert direct_map.last_robot_position == {"x": 100.0, "y": 100.0}
    assert direct_map.last_robot_map_position == {"x": 40.0, "y": 50.0}
    stored = _Store._data["dreame_mc1808.robot_position.555"]
    assert stored["map_position"] == {"x": 40.0, "y": 50.0}

    restarted = make_map()
    run(restarted.async_initialize())

    assert restarted.last_robot_map_position == {"x": 40.0, "y": 50.0}
    assert restarted.last_robot_map_position_updated_at is not None


def test_last_robot_map_position_updates_when_map_transform_changes(monkeypatch):
    _Store._data.clear()
    direct_map = make_map()

    monkeypatch.setattr(
        direct_map,
        "_parse_raw_map",
        lambda raw: snapshot({"x": 100.0, "y": 100.0}),
    )
    run(direct_map.async_refresh(persist_cache=False))
    first = direct_map.last_robot_map_position

    monkeypatch.setattr(
        direct_map,
        "_parse_raw_map",
        lambda raw: snapshot(
            {"x": 100.0, "y": 100.0},
            calibration_points=[
                {"vacuum": {"x": 0, "y": 0}, "map": {"x": 100, "y": 200}},
                {"vacuum": {"x": 100, "y": 0}, "map": {"x": 110, "y": 220}},
                {"vacuum": {"x": 0, "y": 100}, "map": {"x": 130, "y": 240}},
            ],
        ),
    )
    run(direct_map.async_refresh(persist_cache=False))

    assert first == {"x": 40.0, "y": 50.0}
    assert direct_map.last_robot_map_position == {"x": 140.0, "y": 250.0}


def test_vacuum_to_map_position_rejects_degenerate_calibration():
    assert cloud_map.DirectDreameMap._vacuum_to_map_position(
        {"x": 10, "y": 20},
        [
            {"vacuum": {"x": 0, "y": 0}, "map": {"x": 0, "y": 0}},
            {"vacuum": {"x": 1, "y": 1}, "map": {"x": 10, "y": 10}},
            {"vacuum": {"x": 2, "y": 2}, "map": {"x": 20, "y": 20}},
        ],
    ) is None


def test_last_robot_position_persists_across_restart_and_position_loss(monkeypatch):
    _Store._data.clear()
    direct_map = make_map()
    monkeypatch.setattr(
        direct_map,
        "_parse_raw_map",
        lambda raw: snapshot({"x": 123.0, "y": 456.0}),
    )

    run(direct_map.async_refresh(persist_cache=False))

    assert direct_map.last_robot_position == {"x": 123.0, "y": 456.0}
    assert _Store._data["dreame_mc1808.robot_position.555"]["position"] == {
        "x": 123.0,
        "y": 456.0,
    }

    restarted = make_map()
    run(restarted.async_initialize())

    assert restarted.last_robot_position == {"x": 123.0, "y": 456.0}
    assert restarted.last_robot_position_updated_at is not None

    monkeypatch.setattr(restarted, "_parse_raw_map", lambda raw: snapshot(None))
    run(restarted.async_refresh(persist_cache=False))

    assert restarted.snapshot is not None
    assert restarted.snapshot.vacuum_position is None
    assert restarted.last_robot_position == {"x": 123.0, "y": 456.0}


def test_new_robot_position_updates_persistent_state(monkeypatch):
    _Store._data.clear()
    direct_map = make_map()
    monkeypatch.setattr(direct_map, "_parse_raw_map", lambda raw: snapshot({"x": 10, "y": 20}))

    run(direct_map.async_refresh(persist_cache=False))
    first_timestamp = direct_map.last_robot_position_updated_at

    monkeypatch.setattr(direct_map, "_parse_raw_map", lambda raw: snapshot({"x": 11, "y": 21}))
    run(direct_map.async_refresh(persist_cache=False))

    assert direct_map.last_robot_position == {"x": 11.0, "y": 21.0}
    assert direct_map.last_robot_position_updated_at != first_timestamp
