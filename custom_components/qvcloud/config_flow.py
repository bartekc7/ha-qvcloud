"""Set up LAN playback and stream-key recovery credentials for QVCloud."""

from __future__ import annotations

import logging
import uuid
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult, section
from homeassistant.helpers import selector

from quii_helper.network import discover_lan_devices, discover_local_ips

from .bridge import probe_lan_key
from .cloud import AuthSession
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
    CONF_KEY_RECOVERY,
    CONF_PORT,
    CONF_STREAM_KEY,
    CONF_STREAM_QUALITY,
    DEFAULT_CAMERA_APP_ID,
    DEFAULT_CAMERA_CLIENT_TYPE,
    DEFAULT_CAMERA_OEM,
    DEFAULT_CHANNEL,
    DEFAULT_CLOUD_AUTH_URL,
    DEFAULT_DEVICE_NAME,
    DEFAULT_ENABLE_AUDIO,
    DEFAULT_GATE_CHANNEL,
    DEFAULT_GATE_LOCK_NUMBER,
    DEFAULT_PORT,
    DEFAULT_STREAM_QUALITY,
    DOMAIN,
    STREAM_QUALITY_HIGH,
    STREAM_QUALITY_LOW,
)

_LOGGER = logging.getLogger(__name__)

ADVANCED = "advanced"


def _advanced(fields: dict) -> dict:
    """Wrap rarely changed fields in a collapsed "Advanced" section."""
    # The frontend shows the section's own default instead of the inner
    # field defaults, so the inner defaults must be repeated here.
    defaults = {
        str(key): key.default()
        for key in fields
        if key.default is not vol.UNDEFINED
    }
    return {
        vol.Required(ADVANCED, default=defaults): section(
            vol.Schema(fields), {"collapsed": True}
        )
    }


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    flat = {k: v for k, v in user_input.items() if k != ADVANCED}
    flat.update(user_input.get(ADVANCED, {}))
    return flat


def _discover_monitors() -> list[str]:
    """Return LAN hosts that look like Qualvision monitors; never raises."""
    try:
        found = discover_lan_devices(
            local_ips=discover_local_ips(), require_qualvision=False
        )
    except Exception:  # noqa: BLE001 - discovery is only a convenience
        return []
    return [d.host for d in found if d.stream_port_open or d.is_qualvision_http]


def _lan_fields(hosts: list[str]) -> dict:
    host_type: Any = str
    host_key = vol.Required(CONF_HOST)
    if hosts:
        host_key = vol.Required(CONF_HOST, default=hosts[0])
        host_type = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=hosts,
                custom_value=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    return {
        host_key: host_type,
        **_advanced(
            {
                vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                vol.Required(CONF_CHANNEL, default=DEFAULT_CHANNEL): int,
                vol.Required(
                    CONF_STREAM_QUALITY, default=DEFAULT_STREAM_QUALITY
                ): vol.In([STREAM_QUALITY_HIGH, STREAM_QUALITY_LOW]),
            }
        ),
    }


PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


class QVCloudConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for QVCloud Camera."""

    VERSION = 1

    def __init__(self) -> None:
        self._registration_result: dict[str, Any] = {}
        self._registration_options: dict[str, Any] = {}
        self._hosts: list[str] | None = None

    async def _monitor_hosts(self) -> list[str]:
        if self._hosts is None:
            self._hosts = await self.hass.async_add_executor_job(_discover_monitors)
        return self._hosts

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
            user_input = _flatten(user_input)
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            try:
                await self.hass.async_add_executor_job(probe_lan_key, user_input)
            except Exception:  # noqa: BLE001
                _LOGGER.warning("LAN video probe failed")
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
                **_lan_fields(await self._monitor_hosts()),
            }
        )
        return self.async_show_form(step_id="manual", data_schema=schema, errors=errors)

    # ------------------------------------------------------------------
    # Path 2: one-time, no-login device registration, then LAN settings
    # ------------------------------------------------------------------
    async def async_step_register(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _flatten(user_input)
            client_uuid = user_input.get(CONF_CLOUD_CLIENT_UUID) or uuid.uuid4().hex
            register_input = {**user_input, CONF_CLOUD_CLIENT_UUID: client_uuid}
            try:
                credentials = await self.hass.async_add_executor_job(
                    _register_device, register_input
                )
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Device registration was not confirmed")
                errors["base"] = "register_failed"
            else:
                self._registration_result = credentials
                profile = self._registration_result.pop(CONF_KEY_RECOVERY, None)
                self._registration_options = (
                    {CONF_KEY_RECOVERY: profile} if profile else {}
                )
                if user_input.get(CONF_ENABLE_GATE_BUTTON):
                    self._registration_options.update(
                        {
                            CONF_ENABLE_GATE_BUTTON: True,
                            CONF_DEVICE_PIN: user_input[CONF_DEVICE_PIN],
                        }
                    )
                return await self.async_step_lan_after_register()

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): str,
                vol.Required(CONF_DEVICE_PIN): PASSWORD,
                vol.Required(CONF_ENABLE_GATE_BUTTON, default=False): bool,
                **_advanced(
                    {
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
                ),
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
            user_input = _flatten(user_input)
            entry_data = {**self._registration_result, **user_input}
            await self.async_set_unique_id(entry_data[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            try:
                entry_data[CONF_STREAM_KEY] = await self.hass.async_add_executor_job(
                    probe_lan_key,
                    entry_data,
                    self._registration_options.get(CONF_KEY_RECOVERY),
                )
            except Exception:  # noqa: BLE001
                _LOGGER.warning("LAN video probe failed")
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"Qualvision/VIDOS ({user_input[CONF_HOST]})",
                    data=entry_data,
                    options=self._registration_options,
                )

        schema = vol.Schema(_lan_fields(await self._monitor_hosts()))
        return self.async_show_form(
            step_id="lan_after_register", data_schema=schema, errors=errors
        )

    async def async_step_reconfigure(self, user_input=None) -> FlowResult:
        """Replace a legacy key locally, retaining the same config entry."""
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        errors = {}
        if user_input is not None:
            data = {**entry.data, **entry.options, **user_input}
            try:
                await self.hass.async_add_executor_job(probe_lan_key, data)
            except Exception:  # noqa: BLE001 - show a localised form error
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, **user_input}
                )
                return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({vol.Required(CONF_STREAM_KEY): PASSWORD}),
            errors=errors,
        )


class QVCloudOptionsFlow(config_entries.OptionsFlow):
    """Allow changing the LAN host/port/channel/stream quality after setup.

    Useful e.g. when the device gets a new IP address, without re-running
    the whole config flow and its one-time registration/credential step.
    """

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry
        self._pending_options = {}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _flatten(user_input)
            if user_input.get(CONF_ENABLE_GATE_BUTTON) and not user_input.get(
                CONF_DEVICE_PIN
            ):
                errors["base"] = "gate_button_needs_pin"
            else:
                self._pending_options = dict(user_input)
                profile = self._config_entry.options.get(CONF_KEY_RECOVERY)
                if not profile:
                    return await self.async_step_recovery()
                return self.async_create_entry(
                    title="",
                    data={**self._pending_options, CONF_KEY_RECOVERY: profile},
                )

        current_data = self._config_entry.data
        current_options = self._config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST,
                    default=current_options.get(CONF_HOST, current_data[CONF_HOST]),
                ): str,
                **_advanced(
                    {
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
                            default=current_options.get(CONF_ENABLE_AUDIO, DEFAULT_ENABLE_AUDIO),
                        ): bool,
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
                ),
                vol.Required(
                    CONF_ENABLE_GATE_BUTTON,
                    default=current_options.get(CONF_ENABLE_GATE_BUTTON, False),
                ): bool,
                vol.Optional(
                    CONF_DEVICE_PIN,
                    default=current_options.get(CONF_DEVICE_PIN, ""),
                ): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)

    async def async_step_recovery(self, user_input=None) -> FlowResult:
        """Attach an already registered technical account; no new registration.

        Shown only while the entry has no account yet. Leaving the account
        empty saves the other options without key recovery.
        """
        errors = {}
        if user_input is not None:
            account = (user_input.get("account") or "").strip()
            if not account:
                return self.async_create_entry(title="", data=self._pending_options)
            if user_input.get("password") and user_input.get(CONF_CLOUD_CLIENT_UUID):
                return self.async_create_entry(
                    title="",
                    data={
                        **self._pending_options,
                        CONF_KEY_RECOVERY: {**user_input, "account": account},
                    },
                )
            errors["base"] = "recovery_password_required"
        return self.async_show_form(
            step_id="recovery",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Optional("account", default=""): str,
                    vol.Optional("password"): PASSWORD,
                    vol.Optional(CONF_CLOUD_CLIENT_UUID, default=""): str,
                }
            ),
        )


def _register_device(data: dict) -> dict[str, Any]:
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
    import uuid as uuid_mod
    import xml.etree.ElementTree as ET

    from quii_helper.cloud.http.xml import build_userauth_xml

    def digest(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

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

    root = AuthSession(base_url).exchange(xml_body)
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
        CONF_KEY_RECOVERY: {
            "account": account,
            "password": account_password,
            CONF_CLOUD_CLIENT_UUID: client_uuid,
            CONF_CLOUD_AUTH_URL: base_url,
            CONF_CAMERA_OEM: oem,
            CONF_CAMERA_APP_ID: app_id,
            CONF_CAMERA_CLIENT_TYPE: client_type,
        },
    }
