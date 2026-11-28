"""Camera platform for QVCloud (Qualvision / VIDOS LAN)."""
from __future__ import annotations

from homeassistant.components import ffmpeg
from homeassistant.components.camera import Camera as CameraEntity
from homeassistant.components.camera import CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .bridge import QVCloudBridge
from .const import CONF_DEVICE_ID, CONF_HOST, DATA_BRIDGE, DOMAIN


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

    async def stream_source(self) -> str | None:
        """Return the local RTSP URL produced by the background bridge."""
        return self._bridge.rtsp_url

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return a still frame grabbed from the local RTSP stream via ffmpeg.

        This integration has no separate snapshot API of its own; a still
        image (e.g. for dashboard thumbnails) is pulled from the same local
        stream the camera entity already uses.
        """
        if self._bridge.rtsp_url is None:
            return None
        return await ffmpeg.async_get_image(
            self.hass, self._bridge.rtsp_url, width=width, height=height
        )

    @property
    def available(self) -> bool:
        return self._bridge.rtsp_url is not None
