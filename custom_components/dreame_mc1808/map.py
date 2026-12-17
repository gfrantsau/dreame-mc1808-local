from __future__ import annotations

from typing import Any

from .client import Mc1808Client
from .const import MAP_AIID_REQ, MAP_AIID_UPDATE, MAP_REQUEST_FRAME, SIID_MAP
from .map_codec import decode_raw_map


def request_map(client: Mc1808Client) -> Any:
    return client.call_action(SIID_MAP, MAP_AIID_REQ, [{"piid": 2, "value": MAP_REQUEST_FRAME}])


def update_map(client: Mc1808Client, data: str) -> Any:
    return client.call_action(SIID_MAP, MAP_AIID_UPDATE, [{"piid": 4, "value": data}])


def extract_map_payload(diagnostics: dict[str, Any]) -> bytes:
    raw = diagnostics.get("data", {}).get("device_data", {}).get("map_data_raw")
    if not raw:
        raise ValueError("map_data_raw is not present")
    return decode_raw_map(raw)
