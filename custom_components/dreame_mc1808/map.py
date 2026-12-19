from __future__ import annotations

import json
import time
from typing import Any

from .client import Mc1808Client
from .const import MAP_AIID_REQ, MAP_AIID_UPDATE, MAP_REQUEST_FRAME, SIID_MAP
from .map_codec import decode_raw_map


def request_map(client: Mc1808Client) -> tuple[str | None, int | None]:
    payload = json.dumps(
        {
            "req_type": 1,
            "frame_type": "I",
            "force_type": 1,
            "time": int(time.time() * 1000),
        },
        separators=(",", ":"),
    )
    result = client.call_action(
        SIID_MAP,
        MAP_AIID_REQ,
        [{"piid": 2, "value": payload}],
    )
    if not isinstance(result, dict):
        return None, None

    out = result.get("out")
    if not isinstance(out, list):
        return None, None

    object_name = None
    robot_time = None
    for item in out:
        if not isinstance(item, dict):
            continue
        piid = item.get("piid")
        value = item.get("value")
        if piid == 3 and isinstance(value, str) and value:
            object_name = value
        elif piid == 5:
            try:
                robot_time = int(value)
            except (TypeError, ValueError):
                robot_time = None

    return object_name, robot_time


def update_map(client: Mc1808Client, data: str) -> Any:
    return client.call_action(SIID_MAP, MAP_AIID_UPDATE, [{"piid": 4, "value": data}])


def extract_map_payload(diagnostics: dict[str, Any]) -> bytes:
    raw = diagnostics.get("data", {}).get("device_data", {}).get("map_data_raw")
    if not raw:
        raise ValueError("map_data_raw is not present")
    return decode_raw_map(raw)
