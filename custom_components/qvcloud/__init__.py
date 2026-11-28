"""The QVCloud Camera (Qualvision / VIDOS LAN) integration.

See README.md for scope, limitations and the disclaimer about this being an
unofficial, reverse-engineered client. This integration never contacts the
vendor cloud during normal operation: cloud bootstrap happens once, inside
the config flow, and only when the user explicitly chooses that path.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .bridge import QVCloudBridge
from .const import (
    DATA_BRIDGE,
    DATA_ENTRY_PORTS,
    DATA_NEXT_PORT,
    DEFAULT_LOCAL_RTSP_BASE_PORT,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.CAMERA, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a QVCloud camera from a config entry."""
    domain_data = hass.data.setdefault(DOMAIN, {})

    # Each config entry keeps the same local RTSP port across reloads
    # (e.g. every options-flow save reloads the entry). Without this, a
    # fresh port was handed out every reload and nothing ever freed the
    # old one, leaving Home Assistant's own stream workers pointed at
    # abandoned local ports from a previous bridge instance.
    entry_ports: dict[str, int] = domain_data.setdefault(DATA_ENTRY_PORTS, {})
    local_port = entry_ports.get(entry.entry_id)
    if local_port is None:
        local_port = domain_data.get(DATA_NEXT_PORT, DEFAULT_LOCAL_RTSP_BASE_PORT)
        domain_data[DATA_NEXT_PORT] = local_port + 1
        entry_ports[entry.entry_id] = local_port

    # Options override data for the settings the options flow can change
    # (host/port/channel/stream quality), e.g. after the device gets a new
    # IP address, without re-running the whole config flow.
    bridge_data = {**entry.data, **entry.options}
    bridge = QVCloudBridge(bridge_data, local_rtsp_port=local_port)
    try:
        await hass.async_add_executor_job(bridge.start)
    except Exception as err:  # noqa: BLE001 - surfaced as a setup failure
        _LOGGER.error("Could not start QVCloud LAN bridge: %s", err)
        raise

    domain_data[entry.entry_id] = {DATA_BRIDGE: bridge}

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options change (e.g. the gate button toggle)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry and stop its background bridge."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry_data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if entry_data is not None:
            bridge: QVCloudBridge = entry_data[DATA_BRIDGE]
            await hass.async_add_executor_job(bridge.stop)
    return unload_ok
