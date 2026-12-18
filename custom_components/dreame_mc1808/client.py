from __future__ import annotations

from typing import Any

from miio import MiotDevice

from .const import MODEL


class Mc1808PropertyError(RuntimeError):
    """Raised when a local MIoT property cannot be read."""


class Mc1808Client:
    """Synchronous local MIoT client for the MC1808."""

    def __init__(self, host: str, token: str, timeout: int = 5) -> None:
        self.host = host
        self._device = MiotDevice(
            ip=host,
            token=token,
            model=MODEL,
            mapping={},
            timeout=timeout,
        )

    def info(self) -> Any:
        return self._device.info(skip_cache=True)

    @property
    def model(self) -> str:
        return self._device.model

    @property
    def device_id(self) -> int | None:
        return getattr(self._device, "device_id", None)

    def cloud_device_id(self) -> str:
        """Return the id used to key the Xiaomi Cloud session/map storage.

        ``device_id`` performs a blocking UDP handshake when the device has not been
        contacted yet, so call this from an executor (config flows) - after the first
        ``info()`` it is a cheap cached read. Falls back to the host.
        """
        try:
            did = self.device_id
        except Exception:  # noqa: BLE001
            did = None
        return str(did or self.host)

    def get_property(self, siid: int, piid: int) -> Any:
        response = self._device.get_property_by(siid, piid)
        if not isinstance(response, list) or not response:
            raise Mc1808PropertyError(
                f"Unexpected MIoT response for {siid}/{piid}: {response!r}"
            )
        item = response[0]
        if not isinstance(item, dict):
            raise Mc1808PropertyError(
                f"Unexpected MIoT item for {siid}/{piid}: {item!r}"
            )
        code = item.get("code", 0)
        if code != 0:
            raise Mc1808PropertyError(
                f"MIoT property {siid}/{piid} returned code {code}: {item!r}"
            )
        if "value" not in item:
            raise Mc1808PropertyError(
                f"MIoT property {siid}/{piid} has no value: {item!r}"
            )
        return item["value"]

    def get_properties(self, properties: dict[str, tuple[int, int]]) -> dict[str, Any]:
        """Batch-read properties (<=15 per UDP request) instead of one call each."""
        payload = [{"did": name, "siid": s, "piid": p} for name, (s, p) in properties.items()]
        result = self._device.get_properties(payload, property_getter="get_properties", max_properties=15)
        out: dict[str, Any] = {}
        for item in result:
            if isinstance(item, dict) and item.get("code", 0) == 0 and "value" in item:
                did = item.get("did")
                if did in properties:
                    out[did] = item["value"]
        return out

    def set_property(self, siid: int, piid: int, value: Any) -> Any:
        return self._device.set_property_by(siid, piid, value)

    def call_action(self, siid: int, aiid: int, params: list[Any] | None = None) -> Any:
        return self._device.call_action_by(siid, aiid, params or [])

    def raw(self, command: str, parameters: list[Any] | None = None) -> Any:
        return self._device.send(command, parameters or [])
