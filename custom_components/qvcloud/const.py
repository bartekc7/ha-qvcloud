"""Constants for the QVCloud Camera integration."""
from __future__ import annotations

DOMAIN = "qvcloud"

# --- Config entry keys -------------------------------------------------
CONF_DEVICE_ID = "device_id"
CONF_STREAM_KEY = "stream_key"
CONF_AUTH_CODE = "auth_code"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_CHANNEL = "channel"
CONF_STREAM_QUALITY = "stream_quality"
CONF_LOCAL_RTSP_PORT = "local_rtsp_port"

CONF_KEY_RECOVERY = "key_recovery"
CONF_ENABLE_RECOVERY = "enable_key_recovery"

# Vendor identity and registration settings.
# This is the device's own "no-login free register" flow: it needs only
# the device's admin PIN and its device/user ID, not a vendor-app account.
CONF_DEVICE_PIN = "device_pin"
CONF_DEVICE_NAME = "device_name"
CONF_CLOUD_CLIENT_UUID = "cloud_client_uuid"
CONF_CLOUD_AUTH_URL = "cloud_auth_url"
CONF_CAMERA_OEM = "camera_oem"
CONF_CAMERA_APP_ID = "camera_app_id"
CONF_CAMERA_CLIENT_TYPE = "camera_client_type"

# Gate/door-lock button, opt-in via options (off by default). Separate from
# registration: this PIN is stored (in the config entry's *options*, not
# its data) only when the user explicitly turns this feature on, because
# opening the door requires it on every call.
CONF_ENABLE_GATE_BUTTON = "enable_gate_button"
CONF_GATE_CHANNEL = "gate_channel"
CONF_GATE_LOCK_NUMBER = "gate_lock_number"

# Audio in the RTSP stream, opt-in via options (off by default). The
# underlying library's G.711 audio support is experimental and untested on
# VIDOS hardware - see README.md.
CONF_ENABLE_AUDIO = "enable_audio"

STREAM_QUALITY_HIGH = "high"
STREAM_QUALITY_LOW = "low"

DEFAULT_PORT = 34567
DEFAULT_CHANNEL = 1
DEFAULT_STREAM_QUALITY = STREAM_QUALITY_LOW
DEFAULT_LOCAL_RTSP_BASE_PORT = 8554

# Defaults observed on a VIDOS M11W-X monitor (Qualvision OEM "G0108").
# These are reused as sensible starting values for the cloud-bootstrap
# form; other Qualvision-OEM apps use different values and must override
# them. They are NOT secret and were found by inspecting the public
# VIDOS X mobile app, documented in this project's README.
DEFAULT_CAMERA_OEM = "G0108"
DEFAULT_CAMERA_APP_ID = 4108
DEFAULT_CAMERA_CLIENT_TYPE = 3
DEFAULT_CLOUD_AUTH_URL = "https://r7-19-sec.qvcloud.net"
DEFAULT_DEVICE_NAME = "Home Assistant"

# Confirmed physically only on one VIDOS M11W-X; see docs/vidos_protokol.md
# section 7.1 in https://github.com/bartekc7/dom-smart-home. Other channels,
# locks or OEM devices are unconfirmed.
DEFAULT_GATE_CHANNEL = 1
DEFAULT_GATE_LOCK_NUMBER = 1

DATA_BRIDGE = "bridge"
DATA_NEXT_PORT = "next_local_rtsp_port"
DATA_ENTRY_PORTS = "entry_local_rtsp_ports"
