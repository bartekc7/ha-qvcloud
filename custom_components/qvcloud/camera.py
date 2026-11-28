"""Camera platform for QVCloud (Qualvision / VIDOS LAN)."""

from __future__ import annotations

import asyncio
import logging
import time

from homeassistant.components import ffmpeg
from homeassistant.components.camera import Camera as CameraEntity
from homeassistant.components.camera import CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .bridge import QVCloudBridge
from .const import CONF_DEVICE_ID, CONF_HOST, DATA_BRIDGE, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Reuse a recent still for this long instead of grabbing a fresh one from
# the LAN stream on every single thumbnail poll. Dashboard cards, the area
# view and history can all request a snapshot for the same camera within
# the same second; without this, each one opens its own ffmpeg read against
# the stream, multiplying load exactly when the LAN link is least able to
# take it. Mirrors the approach used by related Qualvision-OEM integrations
# (e.g. homeassistant-allo-wt7).
SNAPSHOT_CACHE_TTL = 5.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the single camera entity for this config entry."""
    bridge: QVCloudBridge = hass.data[DOMAIN][entry.entry_id][DATA_BRIDGE]
    async_add_entities([QVCloudCamera(entry, bridge)])


class QVCloudCamera(CameraEntity):
    """A camera entity backed by a local quii_helper RTSP bridge.

    This entity is video only; the optional gate/door-unlock button is a
    separate, opt-in entity (see button.py and README.md).
    """

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, entry: ConfigEntry, bridge: QVCloudBridge) -> None:
        super().__init__()
        self._entry = entry
        self._bridge = bridge
        self._attr_unique_id = entry.data[CONF_DEVICE_ID]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_DEVICE_ID])},
            name=entry.title,
            manufacturer="Qualvision (OEM)",
            model="VIDOS / Qualvision LAN camera",
            configuration_url=f"http://{entry.options.get(CONF_HOST, entry.data[CONF_HOST])}",
        )
        # Serializes snapshot grabs so a slow/stalled LAN read never overlaps
        # with another one for this same entity (dashboard thumbnails and
        # area/history cards can all request a snapshot at once).
        self._image_lock = asyncio.Lock()
        self._snapshot: bytes | None = None
        self._snapshot_at: float = 0.0

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{DOMAIN}_stream_{self._entry.entry_id}",
                self.async_write_ha_state,
            )
        )

    async def stream_source(self) -> str | None:
        """Return the local RTSP URL produced by the background bridge."""
        return self._bridge.stream_url

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return a still frame, grabbed from the local RTSP stream via ffmpeg.

        This integration has no separate device-side snapshot API of its own;
        a still image (e.g. for dashboard thumbnails) is pulled from the same
        local stream the camera entity already uses. The result is cached
        briefly (see SNAPSHOT_CACHE_TTL) and reused on grab failure, since
        asking HA to scale a slightly stale still is far better than a 500.
        """
        now = time.monotonic()
        if self._snapshot is not None and (now - self._snapshot_at) < (
            SNAPSHOT_CACHE_TTL
        ):
            return self._snapshot
        if not self._bridge.available:
            return self._snapshot
        async with self._image_lock:
            # Someone else may have refreshed it while we waited for the lock.
            now = time.monotonic()
            if self._snapshot is not None and (now - self._snapshot_at) < (
                SNAPSHOT_CACHE_TTL
            ):
                return self._snapshot
            # Re-check: the bridge may have gone down while we waited for
            # the lock (e.g. a concurrent grab was mid-reconnect-stall).
            if not self._bridge.available:
                return self._snapshot
            try:
                image = await ffmpeg.async_get_image(
                    self.hass, self._bridge.stream_url
                )
            except Exception:  # noqa: BLE001 - never 500 the dashboard
                _LOGGER.warning(
                    "QVCloud snapshot grab failed (LAN stream likely stalled);"
                    " serving last cached still",
                    exc_info=True,
                )
                return self._snapshot
            if image:
                self._snapshot = image
                self._snapshot_at = now
            return self._snapshot

    @property
    def available(self) -> bool:
        return self._bridge.available
