"""Config flow for QVCloud Camera (Qualvision / VIDOS LAN).

Two setup paths are offered:

* ``manual`` - you already ran ``quii-helper bootstrap`` (or the Python
  ``fetch_stream_credentials()`` API) yourself and have a device id, stream
  key and auth code. This never talks to the vendor cloud from inside Home
  Assistant.
* ``cloud_bootstrap`` - do the one-time cloud registration from here. This
  is the *only* place this integration ever contacts the vendor cloud, and
  only when you submit this form.

Both paths end by testing an actual LAN connection before the entry is
created, so a wrong IP/PIN/credential shows a clear error instead of a
broken camera entity.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .bridge import QVCloudBridge
from .const import (
    CONF_AUTH_CODE,
    CONF_CAMERA_APP_ID,
    CONF_CAMERA_CLIENT_TYPE,
    CONF_CAMERA_OEM,
    CONF_CHANNEL,
    CONF_CLOUD_ACCOUNT,
    CONF_CLOUD_AUTH_URL,
    CONF_CLOUD_CLIENT_UUID,
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_SERVICE_URL,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_IP_REGION_ID,
    CONF_PORT,
    CONF_STREAM_KEY,
    CONF_STREAM_QUALITY,
    DEFAULT_CAMERA_APP_ID,
    DEFAULT_CAMERA_CLIENT_TYPE,
    DEFAULT_CAMERA_OEM,
    DEFAULT_CHANNEL,
    DEFAULT_CLOUD_AUTH_URL,
    DEFAULT_CLOUD_SERVICE_URL,
    DEFAULT_IP_REGION_ID,
    DEFAULT_PORT,
    DEFAULT_STREAM_QUALITY,
    DOMAIN,
    STREAM_QUALITY_HIGH,
    STREAM_QUALITY_LOW,
)

_LOGGER = logging.getLogger(__name__)

LAN_SCHEMA_FIELDS = {
    vol.Required(CONF_HOST): str,
    vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
    vol.Required(CONF_CHANNEL, default=DEFAULT_CHANNEL): int,
    vol.Required(CONF_STREAM_QUALITY, default=DEFAULT_STREAM_QUALITY): vol.In(
        [STREAM_QUALITY_HIGH, STREAM_QUALITY_LOW]
    ),
}


def _test_lan_connection(entry_data: dict) -> None:
    """Start and immediately stop a bridge, to validate credentials.

    Runs on the executor. Raises on failure.
    """
    # We need *a* free local port to bind the probe's RTSP listener to;
    # the real bridge started later in __init__.py picks its own.
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        free_port = sock.getsockname()[1]
    probe = QVCloudBridge(entry_data, local_rtsp_port=free_port)
    try:
        probe.start()
    finally:
        probe.stop()


class QVCloudConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for QVCloud Camera."""

    VERSION = 1

    def __init__(self) -> None:
        self._cloud_result: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return QVCloudOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Let the user pick manual credentials or cloud bootstrap."""
        return self.async_show_menu(
            step_id="user",
            menu_options=["manual", "cloud_bootstrap"],
        )

    # ------------------------------------------------------------------
    # Path 1: bring your own credentials (already bootstrapped elsewhere)
    # ------------------------------------------------------------------
    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            try:
                await self.hass.async_add_executor_job(
                    _test_lan_connection, user_input
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("LAN connection test failed")
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"Qualvision/VIDOS ({user_input[CONF_HOST]})",
                    data=user_input,
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): str,
                vol.Required(CONF_STREAM_KEY): str,
                vol.Required(CONF_AUTH_CODE): str,
                **LAN_SCHEMA_FIELDS,
            }
        )
        return self.async_show_form(
            step_id="manual", data_schema=schema, errors=errors
        )

    # ------------------------------------------------------------------
    # Path 2: one-time cloud bootstrap, then LAN settings
    # ------------------------------------------------------------------
    async def async_step_cloud_bootstrap(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            client_uuid = user_input.get(CONF_CLOUD_CLIENT_UUID) or uuid.uuid4().hex
            bootstrap_input = {**user_input, CONF_CLOUD_CLIENT_UUID: client_uuid}
            try:
                credentials = await self.hass.async_add_executor_job(
                    _fetch_cloud_credentials, bootstrap_input
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Cloud bootstrap failed")
                errors["base"] = "cloud_bootstrap_failed"
            else:
                self._cloud_result = {
                    CONF_DEVICE_ID: credentials.device_id,
                    CONF_STREAM_KEY: credentials.stream_key,
                    CONF_AUTH_CODE: credentials.auth_code,
                }
                return await self.async_step_lan_after_bootstrap()

        schema = vol.Schema(
            {
                vol.Required(CONF_CLOUD_ACCOUNT): str,
                vol.Required(CONF_CLOUD_PASSWORD): str,
                vol.Required(CONF_DEVICE_ID): str,
                vol.Optional(CONF_CLOUD_CLIENT_UUID, default=""): str,
                vol.Required(
                    CONF_CLOUD_AUTH_URL, default=DEFAULT_CLOUD_AUTH_URL
                ): str,
                vol.Required(
                    CONF_CLOUD_SERVICE_URL, default=DEFAULT_CLOUD_SERVICE_URL
                ): str,
                vol.Required(CONF_CAMERA_OEM, default=DEFAULT_CAMERA_OEM): str,
                vol.Required(
                    CONF_CAMERA_APP_ID, default=DEFAULT_CAMERA_APP_ID
                ): int,
                vol.Required(
                    CONF_CAMERA_CLIENT_TYPE, default=DEFAULT_CAMERA_CLIENT_TYPE
                ): int,
                vol.Required(CONF_IP_REGION_ID, default=DEFAULT_IP_REGION_ID): int,
            }
        )
        return self.async_show_form(
            step_id="cloud_bootstrap", data_schema=schema, errors=errors
        )

    async def async_step_lan_after_bootstrap(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            entry_data = {**self._cloud_result, **user_input}
            await self.async_set_unique_id(entry_data[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            try:
                await self.hass.async_add_executor_job(
                    _test_lan_connection, entry_data
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("LAN connection test failed")
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"Qualvision/VIDOS ({user_input[CONF_HOST]})",
                    data=entry_data,
                )

        schema = vol.Schema(LAN_SCHEMA_FIELDS)
        return self.async_show_form(
            step_id="lan_after_bootstrap", data_schema=schema, errors=errors
        )


class QVCloudOptionsFlow(config_entries.OptionsFlow):
    """Allow changing the LAN channel/stream quality after setup."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self._config_entry.data
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_CHANNEL, default=current.get(CONF_CHANNEL, DEFAULT_CHANNEL)
                ): int,
                vol.Required(
                    CONF_STREAM_QUALITY,
                    default=current.get(CONF_STREAM_QUALITY, DEFAULT_STREAM_QUALITY),
                ): vol.In([STREAM_QUALITY_HIGH, STREAM_QUALITY_LOW]),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


def _fetch_cloud_credentials(data: dict):
    """Run the one-time cloud bootstrap. Executor-only, raises on failure."""
    from quii_helper import Camera, load_config

    env = {
        "DEVICE_ID": data[CONF_DEVICE_ID],
        "CLOUD_ACCOUNT": data[CONF_CLOUD_ACCOUNT],
        "CLOUD_PASSWORD": data[CONF_CLOUD_PASSWORD],
        "CLOUD_CLIENT_UUID": data[CONF_CLOUD_CLIENT_UUID],
        "CLOUD_AUTH_URL": data[CONF_CLOUD_AUTH_URL],
        "CLOUD_SERVICE_URL": data[CONF_CLOUD_SERVICE_URL],
        "CAMERA_OEM": data[CONF_CAMERA_OEM],
        "CAMERA_APP_ID": str(data[CONF_CAMERA_APP_ID]),
        "CAMERA_CLIENT_TYPE": str(data[CONF_CAMERA_CLIENT_TYPE]),
        "IP_REGION_ID": str(data[CONF_IP_REGION_ID]),
    }
    config = load_config(env=env)
    cloud_camera = Camera(config=config, connection_mode="cloud")
    return cloud_camera.fetch_stream_credentials()
