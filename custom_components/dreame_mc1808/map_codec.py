from __future__ import annotations

import base64
import zlib


def decode_raw_map(raw_map: str | bytes) -> bytes:
    """Decode the MC1808 cloud-map envelope into the binary Dreame payload."""
    if isinstance(raw_map, str):
        raw_bytes = raw_map.encode("ascii")
    else:
        raw_bytes = raw_map
    first = base64.b64decode(raw_bytes)
    second = base64.urlsafe_b64decode(first)
    return zlib.decompress(second)
