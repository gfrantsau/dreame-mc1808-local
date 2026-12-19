from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO

from PIL import ImageChops, Image
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .cloud_auth import XiaomiCloudClient
from .const import MODEL

_STORE_VERSION = 2


@dataclass(slots=True)
class MapSnapshot:
    image: bytes
    raw_map: bytes
    fetched_at: datetime
    source: str
    rooms: list[dict[str, Any]]
    vacuum_position: dict[str, Any] | None
    charger: dict[str, Any] | None
    map_name: str | None
    calibration_points: list[dict[str, dict[str, float | int]]]


class DirectDreameMap:
    """Direct Xiaomi Cloud map transport + Dreame parser + persistent cache."""

    def __init__(
        self,
        hass: HomeAssistant,
        device_id: str,
        username: str,
        password: str,
        server: str = "ru",
        model: str = MODEL,
    ) -> None:
        self.hass = hass
        self.device_id = str(device_id)
        self.model = model
        self.cloud = XiaomiCloudClient(hass, self.device_id, username, password, server)
        self.store = Store(hass, _STORE_VERSION, f"dreame_mc1808.map_cache.{self.device_id}")
        self.snapshot: MapSnapshot | None = None
        self.last_error: str | None = None

    async def async_initialize(self) -> None:
        cached = await self.store.async_load()
        if not isinstance(cached, dict):
            return
        try:
            calibration_points = cached.get("calibration_points")
            if not isinstance(calibration_points, list) or not calibration_points:
                # The cache predates the tight-image/calibration format. Force a fresh map fetch.
                return
            raw = base64.b64decode(cached["raw_map"])
            image = base64.b64decode(cached["image"])
            fetched_at = datetime.fromisoformat(cached["fetched_at"])
            self.snapshot = MapSnapshot(
                image=image,
                raw_map=raw,
                fetched_at=fetched_at,
                source="cache",
                rooms=cached.get("rooms", []),
                vacuum_position=cached.get("vacuum_position"),
                charger=cached.get("charger"),
                map_name=cached.get("map_name"),
                calibration_points=calibration_points,
            )
        except Exception:
            self.snapshot = None

    async def async_test_authentication(self) -> None:
        await self.cloud.async_authenticate(force=True)

    @property
    def reauth_reason(self) -> str | None:
        return self.cloud.reauth_reason

    async def async_refresh(self, object_name: str | None = None) -> MapSnapshot:
        try:
            raw = await self.cloud.async_get_map("0", object_name=object_name)
            snapshot = await self.hass.async_add_executor_job(self._parse_raw_map, raw)
        except Exception as err:  # noqa: BLE001
            self.last_error = str(err)
            raise

        self.snapshot = snapshot
        self.last_error = None
        await self.store.async_save(
            {
                "raw_map": base64.b64encode(raw).decode(),
                "image": base64.b64encode(snapshot.image).decode(),
                "fetched_at": snapshot.fetched_at.isoformat(),
                "rooms": snapshot.rooms,
                "vacuum_position": snapshot.vacuum_position,
                "charger": snapshot.charger,
                "map_name": snapshot.map_name,
                "calibration_points": snapshot.calibration_points,
            }
        )
        return snapshot

    def _parse_raw_map(self, raw: bytes) -> MapSnapshot:
        from vacuum_map_parser_base.config.color import ColorsPalette, SupportedColor
        from vacuum_map_parser_base.config.drawable import Drawable
        from vacuum_map_parser_base.config.image_config import ImageConfig
        from vacuum_map_parser_base.config.size import Sizes
        from vacuum_map_parser_dreame.map_data_parser import DreameMapDataParser

        drawables: list[Any] = []
        for name in (
            "CHARGER",
            "CLEANED_AREA",
            "NO_GO_ZONES",
            "NO_MOPPING_ZONES",
            "OBSTACLES",
            "PATH",
            "PREDICTED_PATH",
            "VACUUM_POSITION",
            "VIRTUAL_WALLS",
            "ZONES",
            "ROOM_NAMES",
        ):
            value = getattr(Drawable, name, None)
            if value is not None:
                drawables.append(value)

        parser = DreameMapDataParser(
            ColorsPalette(),
            Sizes(),
            drawables,
            ImageConfig(),
            [],
            self.model,
        )
        unpacked = parser.unpack_map(raw, enc_key=None)
        parsed = parser.parse(unpacked)
        image = parsed.image.data.convert("RGBA")

        # The Dreame parser returns a full canvas whose MAP_OUTSIDE color may
        # occupy most of the image. Crop that empty canvas here once, so every
        # Home Assistant image consumer receives a tight map image.
        outside = ColorsPalette().get_color(SupportedColor.MAP_OUTSIDE)
        if len(outside) == 3:
            outside = (*outside, 255)
        background = Image.new("RGBA", image.size, tuple(outside))
        diff = ImageChops.difference(image, background)
        bbox = diff.getbbox()
        crop_left = crop_top = 0

        if bbox:
            pad = max(8, int(max(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.02))
            crop_left = max(0, bbox[0] - pad)
            crop_top = max(0, bbox[1] - pad)
            crop_right = min(image.width, bbox[2] + pad)
            crop_bottom = min(image.height, bbox[3] + pad)
            image = image.crop((crop_left, crop_top, crop_right, crop_bottom))

        with BytesIO() as buffer:
            image.save(buffer, format="PNG")
            image_bytes = buffer.getvalue()

        calibration_points: list[dict[str, dict[str, float | int]]] = []
        try:
            raw_calibration = parsed.calibration() or []
            for point in raw_calibration:
                calibration_points.append({
                    "vacuum": {
                        "x": point["vacuum"]["x"],
                        "y": point["vacuum"]["y"],
                    },
                    "map": {
                        "x": point["map"]["x"] - crop_left,
                        "y": point["map"]["y"] - crop_top,
                    },
                })
        except Exception:
            calibration_points = []

        rooms: list[dict[str, Any]] = []
        for key, room in (getattr(parsed, "rooms", {}) or {}).items():
            data = self._jsonable(room)
            if isinstance(data, dict):
                data.setdefault("id", int(key) if str(key).isdigit() else key)
                rooms.append(data)

        return MapSnapshot(
            image=image_bytes,
            raw_map=raw,
            fetched_at=datetime.now(timezone.utc),
            source="direct_cloud",
            rooms=rooms,
            vacuum_position=self._jsonable(getattr(parsed, "vacuum_position", None)),
            charger=self._jsonable(getattr(parsed, "charger", None)),
            map_name=getattr(parsed, "map_name", "0"),
            calibration_points=calibration_points,
        )

    @staticmethod
    def _jsonable(value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            return {str(k): DirectDreameMap._jsonable(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [DirectDreameMap._jsonable(v) for v in value]
        if hasattr(value, "__dict__"):
            return {
                str(k): DirectDreameMap._jsonable(v)
                for k, v in vars(value).items()
                if not str(k).startswith("_")
            }
        return str(value)
