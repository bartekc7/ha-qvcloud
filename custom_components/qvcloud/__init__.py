"""Local QVCloud video with optional stream-key recovery."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .bridge import QVCloudBridge
from .const import (
    CONF_HOST,
    CONF_STREAM_KEY,
    DATA_BRIDGE,
    DATA_ENTRY_PORTS,
    DATA_NEXT_PORT,
    DEFAULT_LOCAL_RTSP_BASE_PORT,
    DOMAIN,
)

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
    active_key = entry.data[CONF_STREAM_KEY]
    options_at_start = dict(entry.options)

    @callback
    def save_key(key: str) -> None:
        nonlocal active_key
        runtime = domain_data.get(entry.entry_id)
        if (
            runtime
            and runtime[DATA_BRIDGE] is bridge
            and entry.options == options_at_start
            and entry.data[CONF_STREAM_KEY] == active_key
        ):
            active_key = key
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_STREAM_KEY: key}
            )

    issue_id = f"key_rejected_{entry.entry_id}"

    @callback
    def set_problem(active: bool) -> None:
        if active:
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="key_rejected",
                translation_placeholders={
                    "host": entry.options.get(CONF_HOST, entry.data[CONF_HOST])
                },
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, issue_id)

    async def options_changed(hass: HomeAssistant, updated: ConfigEntry) -> None:
        if (
            updated.options != options_at_start
            or updated.data[CONF_STREAM_KEY] != active_key
        ):
            await hass.config_entries.async_reload(updated.entry_id)

    bridge = QVCloudBridge(
        bridge_data,
        local_port,
        state_changed=lambda: hass.loop.call_soon_threadsafe(
            async_dispatcher_send, hass, f"{DOMAIN}_stream_{entry.entry_id}"
        ),
        key_verified=lambda key: hass.loop.call_soon_threadsafe(save_key, key),
        problem_changed=lambda active: hass.loop.call_soon_threadsafe(
            set_problem, active
        ),
    )
    domain_data[entry.entry_id] = {DATA_BRIDGE: bridge}
    entry.async_on_unload(entry.add_update_listener(options_changed))
    try:
        bridge.start()
    except OSError as err:
        domain_data.pop(entry.entry_id, None)
        raise ConfigEntryNotReady(
            f"Local RTSP port {local_port} is unavailable: {err}"
        ) from err
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry and stop its background bridge."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry_data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if entry_data is not None:
            bridge: QVCloudBridge = entry_data[DATA_BRIDGE]
            await hass.async_add_executor_job(bridge.stop)
        ir.async_delete_issue(hass, DOMAIN, f"key_rejected_{entry.entry_id}")
    return unload_ok
