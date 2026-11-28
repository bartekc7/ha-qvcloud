"""Camera platform for QVCloud (Qualvision / VIDOS LAN)."""
from __future__ import annotations

from homeassistant.components.camera import Camera as CameraEntity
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

    Video only: this integration intentionally does not expose door/gate
    control, even though the underlying library supports it on some
    devices. See README.md for why.
    """

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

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

    @property
    def available(self) -> bool:
        return self._bridge.rtsp_url is not None
