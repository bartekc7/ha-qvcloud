"""Supervise a local RTSP producer and recover a rotated LAN stream key."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from quii_helper import Camera, load_config
from quii_helper.protocols.tcp.live.session import (
    LanTcpRejectedError,
    LanTcpTransportError,
)
from quii_helper.support.errors import QuiiConnectionError

from .cloud import fetch_stream_key
from .const import (
    CONF_AUTH_CODE,
    CONF_CHANNEL,
    CONF_DEVICE_ID,
    CONF_ENABLE_AUDIO,
    CONF_HOST,
    CONF_KEY_RECOVERY,
    CONF_PORT,
    CONF_STREAM_KEY,
    CONF_STREAM_QUALITY,
    DEFAULT_ENABLE_AUDIO,
)

_LOGGER = logging.getLogger(__name__)
FIRST_FRAME_TIMEOUT = 45
RECOVERY_COOLDOWN = 15 * 60


class KeyCheckNeeded(Exception):
    """A connected monitor failed to produce video or rejected the LAN session."""


def _camera(data: dict, key: str, status: Callable[[str], None]) -> Camera:
    config = load_config(
        env={
            "CAMERA_CONNECTION_MODE": "lan",
            "CAMERA_DEVICE_HOST": data[CONF_HOST],
            "CAMERA_STREAM_PORT": str(data[CONF_PORT]),
            "CAMERA_CHANNEL": str(data[CONF_CHANNEL]),
            "CAMERA_STREAM": data[CONF_STREAM_QUALITY],
        }
    )
    return Camera(
        config=config,
        connection_mode="lan",
        device_id=data[CONF_DEVICE_ID],
        stream_key=key,
        auth_code=data[CONF_AUTH_CODE],
        status=status,
    )


class QVCloudBridge:
    def __init__(
        self,
        entry_data: dict,
        local_rtsp_port: int,
        state_changed: Callable[[], None],
        key_verified: Callable[[str], None],
    ):
        self.data = entry_data
        self.port = local_rtsp_port
        self.state_changed = state_changed
        self.key_verified = key_verified
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="qvcloud-bridge", daemon=True
        )
        self.rtsp_url: str | None = None
        self._key = entry_data[CONF_STREAM_KEY]
        self._next_lookup = 0.0
        self._retry_delay = 5

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _set_url(self, url: str | None) -> None:
        if self.rtsp_url != url:
            self.rtsp_url = url
            if url is not None:
                _LOGGER.debug("QVCloud LAN: RTSP stream ready")
            self.state_changed()

    def _serve(self, key: str, *, probe_only: bool = False) -> None:
        connected = threading.Event()

        def status(message: str) -> None:
            if message == "Connected":
                connected.set()
            # Some upstream status messages include exception details or identifiers.
            if message in (
                "Connected",
                "Opening LAN preview session",
                "Receiving media packets",
            ):
                _LOGGER.debug("QVCloud LAN: %s", message)

        camera = _camera(self.data, key, status)
        try:
            with camera.serve_rtsp(
                host="127.0.0.1",
                port=self.port,
                reconnect=True,
                audio=bool(self.data.get(CONF_ENABLE_AUDIO, DEFAULT_ENABLE_AUDIO)),
            ) as session:
                deadline = time.monotonic() + FIRST_FRAME_TIMEOUT
                while not self._stop.is_set():
                    if session.ready:
                        if probe_only:
                            return
                        self._retry_delay = 5
                        if key != self._key:
                            self._key = key
                            self.key_verified(key)
                            _LOGGER.info(
                                "QVCloud verified a replacement stream key with LAN video"
                            )
                        self._set_url(session.url)
                        deadline = time.monotonic() + FIRST_FRAME_TIMEOUT
                    else:
                        self._set_url(None)
                        if time.monotonic() >= deadline:
                            if (
                                connected.is_set()
                                and not session.stats["h264"]["access_units"]
                            ):
                                raise KeyCheckNeeded()
                            raise TimeoutError("No playable LAN stream")
                    session.wait(timeout=0.5)
        except LanTcpRejectedError as err:
            raise KeyCheckNeeded() from err
        except LanTcpTransportError:
            raise
        except QuiiConnectionError as err:
            if connected.is_set():
                raise KeyCheckNeeded() from err
            raise
        finally:
            self._set_url(None)

    def _replacement(self) -> str | None:
        profile = self.data.get(CONF_KEY_RECOVERY)
        if not profile or self._stop.is_set() or time.monotonic() < self._next_lookup:
            return None
        self._next_lookup = time.monotonic() + RECOVERY_COOLDOWN
        try:
            candidate = fetch_stream_key(profile, self.data[CONF_DEVICE_ID])
        except Exception as err:  # noqa: BLE001 - keep producer retries alive and redact details
            _LOGGER.warning(
                "QVCloud key lookup failed (%s); keeping saved key", type(err).__name__
            )
            return None
        return candidate if candidate != self._key else None

    def _run(self) -> None:
        candidate = None
        while not self._stop.is_set():
            try:
                self._serve(candidate or self._key)
            except KeyCheckNeeded:
                if self._stop.is_set():
                    break
                _LOGGER.warning("QVCloud LAN session rejected or no video received")
                candidate = self._replacement()
                if candidate is not None:
                    continue
            except Exception as err:  # noqa: BLE001 - keep producer retries alive and redact details
                _LOGGER.warning(
                    "QVCloud LAN stream unavailable (%s)", type(err).__name__
                )
            candidate = None
            self._stop.wait(self._retry_delay)
            self._retry_delay = min(self._retry_delay * 2, 60)


def probe_lan_key(data: dict, profile: dict | None = None) -> str:
    """Return a LAN-verified key using an ephemeral port; called on an executor."""
    probe = QVCloudBridge(
        data, 0, state_changed=lambda: None, key_verified=lambda _: None
    )
    key = data[CONF_STREAM_KEY]
    try:
        probe._serve(key, probe_only=True)
    except KeyCheckNeeded:
        if not profile:
            raise
        replacement = fetch_stream_key(profile, data[CONF_DEVICE_ID])
        if replacement == key:
            raise
        probe._serve(replacement, probe_only=True)
        return replacement
    return key
