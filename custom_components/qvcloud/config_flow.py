"""Config flow for QVCloud Camera (Qualvision / VIDOS LAN).

Two setup paths are offered:

* ``manual`` - you already have a device id, stream key and auth code
  (e.g. from a previous registration, or from ``quii-helper bootstrap``).
  This never talks to the vendor cloud from inside Home Assistant.
* ``register`` - do the one-time, no-login device registration from here.
  This only needs the device's own admin PIN and its device/user ID (no
  vendor-app account), and is the *only* place this integration ever
  contacts the vendor cloud, and only when you submit this form.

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
    CONF_CLOUD_AUTH_URL,
    CONF_CLOUD_CLIENT_UUID,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_DEVICE_PIN,
    CONF_ENABLE_AUDIO,
    CONF_ENABLE_GATE_BUTTON,
    CONF_GATE_CHANNEL,
    CONF_GATE_LOCK_NUMBER,
    CONF_HOST,
    CONF_PORT,
    CONF_STREAM_KEY,
    CONF_STREAM_QUALITY,
    DEFAULT_CAMERA_APP_ID,
    DEFAULT_CAMERA_CLIENT_TYPE,
    DEFAULT_CAMERA_OEM,
    DEFAULT_CHANNEL,
    DEFAULT_CLOUD_AUTH_URL,
    DEFAULT_DEVICE_NAME,
    DEFAULT_GATE_CHANNEL,
    DEFAULT_GATE_LOCK_NUMBER,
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
        self._registration_result: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return QVCloudOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Let the user pick manual credentials or device registration."""
        return self.async_show_menu(
            step_id="user",
            menu_options=["manual", "register"],
        )

    # ------------------------------------------------------------------
    # Path 1: bring your own credentials (already registered elsewhere)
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
    # Path 2: one-time, no-login device registration, then LAN settings
    # ------------------------------------------------------------------
    async def async_step_register(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            client_uuid = user_input.get(CONF_CLOUD_CLIENT_UUID) or uuid.uuid4().hex
            register_input = {**user_input, CONF_CLOUD_CLIENT_UUID: client_uuid}
            try:
                credentials = await self.hass.async_add_executor_job(
                    _register_device, register_input
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Device registration failed")
                errors["base"] = "register_failed"
            else:
                self._registration_result = {
                    CONF_DEVICE_ID: credentials["device_id"],
                    CONF_STREAM_KEY: credentials["stream_key"],
                    CONF_AUTH_CODE: credentials["auth_code"],
                }
                return await self.async_step_lan_after_register()

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): str,
                vol.Required(CONF_DEVICE_PIN): str,
                vol.Optional(CONF_DEVICE_NAME, default=DEFAULT_DEVICE_NAME): str,
                vol.Optional(CONF_CLOUD_CLIENT_UUID, default=""): str,
                vol.Required(
                    CONF_CLOUD_AUTH_URL, default=DEFAULT_CLOUD_AUTH_URL
                ): str,
                vol.Required(CONF_CAMERA_OEM, default=DEFAULT_CAMERA_OEM): str,
                vol.Required(
                    CONF_CAMERA_APP_ID, default=DEFAULT_CAMERA_APP_ID
                ): int,
                vol.Required(
                    CONF_CAMERA_CLIENT_TYPE, default=DEFAULT_CAMERA_CLIENT_TYPE
                ): int,
            }
        )
        return self.async_show_form(
            step_id="register", data_schema=schema, errors=errors
        )

    async def async_step_lan_after_register(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            entry_data = {**self._registration_result, **user_input}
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
            step_id="lan_after_register", data_schema=schema, errors=errors
        )


class QVCloudOptionsFlow(config_entries.OptionsFlow):
    """Allow changing the LAN host/port/channel/stream quality after setup.

    Useful e.g. when the device gets a new IP address, without re-running
    the whole config flow and its one-time registration/credential step.
    """

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_ENABLE_GATE_BUTTON) and not user_input.get(
                CONF_DEVICE_PIN
            ):
                errors["base"] = "gate_button_needs_pin"
            else:
                return self.async_create_entry(title="", data=user_input)

        current_data = self._config_entry.data
        current_options = self._config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST,
                    default=current_options.get(
                        CONF_HOST, current_data[CONF_HOST]
                    ),
                ): str,
                vol.Required(
                    CONF_PORT,
                    default=current_options.get(
                        CONF_PORT, current_data.get(CONF_PORT, DEFAULT_PORT)
                    ),
                ): int,
                vol.Required(
                    CONF_CHANNEL,
                    default=current_options.get(
                        CONF_CHANNEL,
                        current_data.get(CONF_CHANNEL, DEFAULT_CHANNEL),
                    ),
                ): int,
                vol.Required(
                    CONF_STREAM_QUALITY,
                    default=current_options.get(
                        CONF_STREAM_QUALITY,
                        current_data.get(CONF_STREAM_QUALITY, DEFAULT_STREAM_QUALITY),
                    ),
                ): vol.In([STREAM_QUALITY_HIGH, STREAM_QUALITY_LOW]),
                vol.Required(
                    CONF_ENABLE_AUDIO,
                    default=current_options.get(CONF_ENABLE_AUDIO, False),
                ): bool,
                vol.Required(
                    CONF_ENABLE_GATE_BUTTON,
                    default=current_options.get(CONF_ENABLE_GATE_BUTTON, False),
                ): bool,
                vol.Optional(
                    CONF_DEVICE_PIN,
                    default=current_options.get(CONF_DEVICE_PIN, ""),
                ): str,
                vol.Required(
                    CONF_GATE_CHANNEL,
                    default=current_options.get(
                        CONF_GATE_CHANNEL, DEFAULT_GATE_CHANNEL
                    ),
                ): int,
                vol.Required(
                    CONF_GATE_LOCK_NUMBER,
                    default=current_options.get(
                        CONF_GATE_LOCK_NUMBER, DEFAULT_GATE_LOCK_NUMBER
                    ),
                ): int,
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )


def _register_device(data: dict) -> dict[str, str]:
    """Run the one-time, no-login device registration.

    This reproduces the "free register" HTTP/XML sequence used by the
    vendor app itself when no pre-existing cloud account is configured:
    a GET/POST/GET against ``auth/nologin`` on the auth host, carrying the
    device's admin PIN (hashed) and a freshly generated technical account
    password (hashed) that the server pairs with a new account. It needs
    only the device's own admin PIN and device/user ID - never a
    pre-existing vendor-app login. See ``docs/vidos_protokol.md`` in
    https://github.com/bartekc7/dom-smart-home for the reverse-engineered
    protocol details this is based on.

    Executor-only. Raises on any failure; never retries automatically,
    since a retry after an ambiguous result could register a second,
    unwanted account on the device.
    """
    import hashlib
    import http.cookiejar
    import urllib.request
    import uuid as uuid_mod
    import xml.etree.ElementTree as ET

    from quii_helper.cloud.http.xml import build_userauth_xml

    def digest(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):  # noqa: D401
            return None

    device_id = data[CONF_DEVICE_ID]
    device_name = data.get(CONF_DEVICE_NAME) or DEFAULT_DEVICE_NAME
    pin = data[CONF_DEVICE_PIN]
    client_uuid = data[CONF_CLOUD_CLIENT_UUID]
    base_url = data[CONF_CLOUD_AUTH_URL].rstrip("/")
    oem = data[CONF_CAMERA_OEM]
    app_id = int(data[CONF_CAMERA_APP_ID])
    client_type = int(data[CONF_CAMERA_CLIENT_TYPE])

    account_password = str(uuid_mod.uuid4())

    def fields(content: ET.Element) -> None:
        for tag, value in {
            "device-id": device_id,
            "device-name": device_name,
            "password": digest(account_password),
            "out-auth-code": digest(pin),
            "auth-enc-way": "sha2-256",
        }.items():
            ET.SubElement(content, tag).text = value

    xml_body = build_userauth_xml(
        "dev-bind-register",
        fields,
        client_id=client_uuid,
        oem=oem,
        app_id=app_id,
        client_type=client_type,
        seq=0,
        auth_version="",
    )

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar), _NoRedirect()
    )

    def request(direction: str, payload: bytes | None = None) -> bytes:
        url = f"{base_url}/auth/nologin;jus_duplex={direction}"
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/xml",
                "charset": "utf-8",
                "User-Agent": "okhttp/3.12.13",
            },
        )
        with opener.open(req, timeout=20) as response:
            return response.read(262144)

    request("down")
    if not any(cookie.name.lower() == "jsessionid" for cookie in jar):
        raise RuntimeError("No session cookie from registration host")

    body = request("up", xml_body)
    if not body.strip():
        body = request("down")

    root = ET.fromstring(body)
    result = root.findtext("./header/result")
    account = root.findtext("./content/account")
    stream_key = root.findtext("./content/data-encode-key")
    auth_code = root.findtext("./content/out-auth-code")

    if result != "0" or not account or not auth_code:
        raise RuntimeError("Registration not confirmed by server; not retrying")
    if len((stream_key or "").encode("utf-8")) != 32:
        raise RuntimeError("Unexpected stream key format; not retrying")

    return {
        "device_id": device_id,
        "stream_key": stream_key,
        "auth_code": auth_code,
    }
