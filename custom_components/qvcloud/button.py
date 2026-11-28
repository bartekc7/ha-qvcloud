"""Button platform for QVCloud (Qualvision / VIDOS LAN) - opens a door lock.

Opt-in only, disabled by default. Enable it in the integration's options
(after setup, "Configure") by providing the device's admin PIN. See
README.md for the disclaimer and
https://github.com/bartekc7/dom-smart-home/blob/main/docs/vidos_protokol.md#71-otwieranie-furtki--potwierdzone-fizycznie
for the reverse-engineered command this reproduces (`set.device.opendoor`
local CGI call), confirmed physically working on one VIDOS M11W-X monitor
(channel 1, lock 1). Other channels, locks or Qualvision-OEM devices are
unconfirmed and may behave differently or not at all.
"""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_PIN,
    CONF_ENABLE_GATE_BUTTON,
    CONF_GATE_CHANNEL,
    CONF_GATE_LOCK_NUMBER,
    CONF_HOST,
    DEFAULT_GATE_CHANNEL,
    DEFAULT_GATE_LOCK_NUMBER,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the gate-unlock button, only if explicitly enabled in options."""
    if not entry.options.get(CONF_ENABLE_GATE_BUTTON, False):
        return
    async_add_entities([QVCloudOpenGateButton(entry)])


class QVCloudOpenGateButton(ButtonEntity):
    """Sends one local door-open command.

    Acceptance by the device does not confirm physical movement. This is
    never retried automatically: repeating an unconfirmed command blindly
    could have unexpected effects on the gate.
    """

    _attr_has_entity_name = True
    _attr_name = "Open gate"
    _attr_icon = "mdi:gate"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_open_gate"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_DEVICE_ID])},
        )

    async def async_press(self) -> None:
        try:
            accepted = await self.hass.async_add_executor_job(
                _open_door, self._entry
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Opening the gate failed")
            raise HomeAssistantError(f"Could not open the gate: {err}") from err
        if not accepted:
            raise HomeAssistantError("The device did not accept the open command")


def _open_door(entry: ConfigEntry) -> bool:
    """Send one `set.device.opendoor` CGI command. Executor-only, no retry."""
    from quii_helper import Camera, load_config

    pin = entry.options[CONF_DEVICE_PIN]
    channel = entry.options.get(CONF_GATE_CHANNEL, DEFAULT_GATE_CHANNEL)
    lock_number = entry.options.get(CONF_GATE_LOCK_NUMBER, DEFAULT_GATE_LOCK_NUMBER)

    config = load_config(
        env={
            "CAMERA_DEVICE_HOST": entry.options.get(CONF_HOST, entry.data[CONF_HOST]),
            "CAMERA_CONNECTION_MODE": "lan",
        }
    )
    camera = Camera(config=config, connection_mode="lan")
    result = camera.open_door(
        channel=channel,
        lock_number=lock_number,
        auth_code=pin,
        unlock_password=pin,
        password_mode="sha256",
        port=80,
        scheme="http",
    )
    return bool(result.accepted)
