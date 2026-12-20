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
_POSITION_STORE_VERSION = 1
_MOVEMENT_TRAIL_MAX_POINTS = 2400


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
        self.position_store = Store(
            hass, _POSITION_STORE_VERSION, f"dreame_mc1808.robot_position.{self.device_id}"
        )
        self.snapshot: MapSnapshot | None = None
        self.last_error: str | None = None
        self.last_robot_position: dict[str, int | float] | None = None
        self.last_robot_position_updated_at: datetime | None = None
        self.last_robot_map_position: dict[str, int | float] | None = None
        self.last_robot_map_position_updated_at: datetime | None = None
        self.movement_trail: list[list[int]] = []
        self.movement_trail_session: str | None = None
        self._stable_charger: dict[str, Any] | list[Any] | None = None

    async def async_initialize(self) -> None:
        position_cached = await self.position_store.async_load()
        if isinstance(position_cached, dict):
            position = self._normalize_position(position_cached.get("position"))
            if position is not None:
                self.last_robot_position = position
                updated_at = position_cached.get("updated_at")
                if isinstance(updated_at, str):
                    try:
                        self.last_robot_position_updated_at = datetime.fromisoformat(updated_at)
                    except ValueError:
                        self.last_robot_position_updated_at = None
            map_position = self._normalize_position(position_cached.get("map_position"))
            if map_position is not None:
                self.last_robot_map_position = map_position
                map_updated_at = position_cached.get("map_updated_at")
                if isinstance(map_updated_at, str):
                    try:
                        self.last_robot_map_position_updated_at = datetime.fromisoformat(map_updated_at)
                    except ValueError:
                        self.last_robot_map_position_updated_at = None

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
            cached_position = self._normalize_position(cached.get("vacuum_position"))
            cached_map_position = self._normalize_position(cached.get("last_robot_map_position"))
            if self.last_robot_position is None and cached_position is not None:
                self.last_robot_position = cached_position
                self.last_robot_position_updated_at = fetched_at
            if self.last_robot_map_position is None and cached_map_position is not None:
                self.last_robot_map_position = cached_map_position
                self.last_robot_map_position_updated_at = fetched_at
            if (
                self.last_robot_position is not None
                and self.last_robot_map_position is None
            ):
                derived_map_position = self._vacuum_to_map_position(
                    self.last_robot_position,
                    calibration_points,
                )
                if derived_map_position is not None:
                    self.last_robot_map_position = derived_map_position
                    self.last_robot_map_position_updated_at = self.last_robot_position_updated_at or fetched_at
            if cached_position is not None and (
                self.last_robot_position is not None
                or self.last_robot_map_position is not None
            ):
                await self._async_persist_last_robot_position()

            self.snapshot = MapSnapshot(
                image=image,
                raw_map=raw,
                fetched_at=fetched_at,
                source="cache",
                rooms=cached.get("rooms", []),
                vacuum_position=cached_position,
                charger=cached.get("charger"),
                map_name=cached.get("map_name"),
                calibration_points=calibration_points,
            )
            self.movement_trail = self._normalize_trail(cached.get("movement_trail"))
            self._stable_charger = self.snapshot.charger
            session = cached.get("movement_trail_session")
            self.movement_trail_session = str(session) if session else None
        except Exception:
            self.snapshot = None

    async def async_test_authentication(self) -> None:
        await self.cloud.async_authenticate(force=True)

    @property
    def reauth_reason(self) -> str | None:
        return self.cloud.reauth_reason

    async def async_refresh(
        self, object_name: str | None = None, *, persist_cache: bool = True
    ) -> MapSnapshot:
        try:
            raw = await self.cloud.async_get_map("0", object_name=object_name)
            snapshot = await self.hass.async_add_executor_job(self._parse_raw_map, raw)
        except Exception as err:  # noqa: BLE001
            self.last_error = str(err)
            raise

        if snapshot.charger is not None and self._stable_charger is None:
            self._stable_charger = snapshot.charger
        elif self._stable_charger is not None:
            snapshot.charger = self._stable_charger

        position = self._normalize_position(snapshot.vacuum_position)
        if position is not None:
            snapshot.vacuum_position = position
            map_position = self._vacuum_to_map_position(
                position,
                snapshot.calibration_points,
            )
            state_changed = False
            if position != self.last_robot_position:
                self.last_robot_position = position
                self.last_robot_position_updated_at = snapshot.fetched_at
                state_changed = True
            if map_position is not None and map_position != self.last_robot_map_position:
                self.last_robot_map_position = map_position
                self.last_robot_map_position_updated_at = snapshot.fetched_at
                state_changed = True
            elif map_position is not None and self.last_robot_map_position_updated_at is None:
                self.last_robot_map_position_updated_at = snapshot.fetched_at
                state_changed = True
            if state_changed:
                await self._async_persist_last_robot_position()

        self.snapshot = snapshot
        self.last_error = None
        if persist_cache:
            await self.async_persist_cache()
        return snapshot

    async def async_refresh_position(self, object_name: str | None = None) -> dict[str, int | float] | None:
        try:
            raw = await self.cloud.async_get_map("0", object_name=object_name)
            snapshot = await self.hass.async_add_executor_job(self._parse_raw_map, raw)
        except Exception as err:  # noqa: BLE001
            self.last_error = str(err)
            raise

        position = self._normalize_position(snapshot.vacuum_position)
        if position is None or self.snapshot is None:
            return position

        self.snapshot.vacuum_position = position
        if snapshot.charger is not None and self.snapshot.charger is None:
            self.snapshot.charger = snapshot.charger

        if position != self.last_robot_position:
            self.last_robot_position = position
            self.last_robot_position_updated_at = datetime.now(timezone.utc)
            await self._async_persist_last_robot_position()

        self.last_error = None
        return position

    async def async_persist_cache(self) -> None:
        if self.snapshot is None:
            return
        await self.store.async_save(self._cache_payload())

    async def _async_persist_last_robot_position(self) -> None:
        if self.last_robot_position is None:
            return
        await self.position_store.async_save({
            "position": self.last_robot_position,
            "updated_at": (
                self.last_robot_position_updated_at.isoformat()
                if self.last_robot_position_updated_at is not None
                else None
            ),
            "map_position": self.last_robot_map_position,
            "map_updated_at": (
                self.last_robot_map_position_updated_at.isoformat()
                if self.last_robot_map_position_updated_at is not None
                else None
            ),
        })

    async def async_reset_movement_trail(self, start_position: Any | None = None) -> None:
        """Start a new canonical trail session and optionally record its first real point."""
        self.movement_trail = []
        self.movement_trail_session = datetime.now(timezone.utc).isoformat()
        if start_position is not None:
            self.append_movement_position(start_position)
        await self.async_persist_cache()

    def append_movement_position(self, position: Any) -> bool:
        if isinstance(position, dict):
            x = position.get("x")
            y = position.get("y")
        elif isinstance(position, (list, tuple)) and len(position) >= 2:
            x, y = position[0], position[1]
        else:
            return False
        try:
            point = [int(round(float(x))), int(round(float(y)))]
        except (TypeError, ValueError):
            return False
        if self.movement_trail and self.movement_trail[-1] == point:
            return False
        self.movement_trail.append(point)
        if len(self.movement_trail) > _MOVEMENT_TRAIL_MAX_POINTS:
            del self.movement_trail[:len(self.movement_trail) - _MOVEMENT_TRAIL_MAX_POINTS]
        return True

    async def async_record_movement_position(self, position: Any) -> bool:
        changed = self.append_movement_position(position)
        if changed:
            await self.async_persist_cache()
        return changed

    def _cache_payload(self) -> dict[str, Any]:
        if self.snapshot is None:
            return {}
        return {
            "raw_map": base64.b64encode(self.snapshot.raw_map).decode(),
            "image": base64.b64encode(self.snapshot.image).decode(),
            "fetched_at": self.snapshot.fetched_at.isoformat(),
            "rooms": self.snapshot.rooms,
            "vacuum_position": self.snapshot.vacuum_position,
            "charger": self.snapshot.charger,
            "map_name": self.snapshot.map_name,
            "calibration_points": self.snapshot.calibration_points,
            "movement_trail": self.movement_trail,
            "movement_trail_session": self.movement_trail_session,
            "last_robot_position": self.last_robot_position,
            "last_robot_position_updated_at": (
                self.last_robot_position_updated_at.isoformat()
                if self.last_robot_position_updated_at is not None
                else None
            ),
            "last_robot_map_position": self.last_robot_map_position,
            "last_robot_map_position_updated_at": (
                self.last_robot_map_position_updated_at.isoformat()
                if self.last_robot_map_position_updated_at is not None
                else None
            ),
        }

    @staticmethod
    def _vacuum_to_map_position(
        position: dict[str, int | float] | list[Any] | tuple[Any, ...] | None,
        calibration_points: list[dict[str, dict[str, float | int]]],
    ) -> dict[str, float] | None:
        normalized = DirectDreameMap._normalize_position(position)
        if normalized is None or not isinstance(calibration_points, list) or len(calibration_points) < 3:
            return None

        try:
            points = []
            for point in calibration_points[:3]:
                vacuum = DirectDreameMap._normalize_position(point.get("vacuum"))
                mapped = DirectDreameMap._normalize_position(point.get("map"))
                if vacuum is None or mapped is None:
                    return None
                points.append((vacuum, mapped))

            (v0, m0), (v1, m1), (v2, m2) = points
            dv1x = v1["x"] - v0["x"]
            dv1y = v1["y"] - v0["y"]
            dv2x = v2["x"] - v0["x"]
            dv2y = v2["y"] - v0["y"]
            dm1x = m1["x"] - m0["x"]
            dm1y = m1["y"] - m0["y"]
            dm2x = m2["x"] - m0["x"]
            dm2y = m2["y"] - m0["y"]
            det = dv1x * dv2y - dv2x * dv1y
            if abs(det) < 1e-9:
                return None

            a = (dm1x * dv2y - dm2x * dv1y) / det
            b = (-dm1x * dv2x + dm2x * dv1x) / det
            c = (dm1y * dv2y - dm2y * dv1y) / det
            d = (-dm1y * dv2x + dm2y * dv1x) / det
            tx = m0["x"] - (a * v0["x"] + b * v0["y"])
            ty = m0["y"] - (c * v0["x"] + d * v0["y"])
            x = a * normalized["x"] + b * normalized["y"] + tx
            y = c * normalized["x"] + d * normalized["y"] + ty
            if not (x == x and y == y):
                return None
            return {"x": x, "y": y}
        except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError):
            return None

    @staticmethod
    def _normalize_position(value: Any) -> dict[str, int | float] | None:
        if isinstance(value, dict):
            x = value.get("x")
            y = value.get("y")
        elif isinstance(value, (list, tuple)) and len(value) >= 2:
            x, y = value[0], value[1]
        else:
            return None
        try:
            x_value = float(x)
            y_value = float(y)
        except (TypeError, ValueError):
            return None
        if not (x_value == x_value and y_value == y_value):
            return None
        return {"x": x_value, "y": y_value}

    @staticmethod
    def _normalize_trail(value: Any) -> list[list[int]]:
        if not isinstance(value, list):
            return []
        result: list[list[int]] = []
        for point in value:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                continue
            try:
                result.append([int(round(float(point[0]))), int(round(float(point[1])))])
            except (TypeError, ValueError):
                continue
        if len(result) > _MOVEMENT_TRAIL_MAX_POINTS:
            result = result[-_MOVEMENT_TRAIL_MAX_POINTS:]
        return result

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
