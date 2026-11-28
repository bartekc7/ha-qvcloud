"""Background RTSP bridge for one QVCloud (Qualvision/VIDOS) camera.

This wraps ``quii_helper``'s LAN session in a dedicated background thread,
because ``Camera.serve_rtsp(...).wait()`` blocks until the stream stops or
fails. It must never run on Home Assistant's shared executor pool, which is
sized for short-lived jobs.

This integration only ever opens ``connection_mode="lan"`` sessions here.
Cloud/P2P calls (used once, during config flow bootstrap) live in
``config_flow.py`` and are never part of normal runtime operation.
"""
from __future__ import annotations

import logging
import threading

from quii_helper import Camera, load_config

from .const import (
    CONF_AUTH_CODE,
    CONF_CHANNEL,
    CONF_DEVICE_ID,
    CONF_ENABLE_AUDIO,
    CONF_HOST,
    CONF_PORT,
    CONF_STREAM_KEY,
    CONF_STREAM_QUALITY,
)

_LOGGER = logging.getLogger(__name__)

_MIN_RETRY_SECONDS = 5
_MAX_RETRY_SECONDS = 60


class QVCloudBridge:
    """Owns one quii_helper LAN session and republishes it as local RTSP."""

    def __init__(self, entry_data: dict, local_rtsp_port: int) -> None:
        self._entry_data = entry_data
        self._local_rtsp_port = local_rtsp_port
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._start_error: Exception | None = None
        self.rtsp_url: str | None = None

    @property
    def local_rtsp_port(self) -> int:
        return self._local_rtsp_port

    def start(self) -> None:
        """Start the background bridge thread. Call from the executor."""
        self._thread = threading.Thread(
            target=self._run,
            name=f"qvcloud-bridge-{self._entry_data.get(CONF_DEVICE_ID, '?')}",
            daemon=True,
        )
        self._thread.start()
        # Give the bridge a bounded time to either come up or fail fast,
        # so config/setup can surface a clear error instead of silently
        # leaving a dead camera entity behind.
        self._ready_event.wait(timeout=20)
        if self._start_error is not None:
            raise self._start_error

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        data = self._entry_data
        env = {
            "CAMERA_CONNECTION_MODE": "lan",
            "CAMERA_DEVICE_HOST": data[CONF_HOST],
            "CAMERA_STREAM_PORT": str(data[CONF_PORT]),
            "CAMERA_CHANNEL": str(data[CONF_CHANNEL]),
            "CAMERA_STREAM": data[CONF_STREAM_QUALITY],
        }
        backoff = _MIN_RETRY_SECONDS
        while not self._stop_event.is_set():
            try:
                config = load_config(env=env)
                camera = Camera(
                    config=config,
                    connection_mode="lan",
                    device_id=data[CONF_DEVICE_ID],
                    stream_key=data[CONF_STREAM_KEY],
                    auth_code=data[CONF_AUTH_CODE],
                    status=lambda message: _LOGGER.debug(
                        "qvcloud bridge: %s", message
                    ),
                )
                with camera.serve_rtsp(
                    host="127.0.0.1",
                    port=self._local_rtsp_port,
                    reconnect=True,
                    audio=bool(data.get(CONF_ENABLE_AUDIO, False)),
                ) as session:
                    self.rtsp_url = (
                        f"rtsp://127.0.0.1:{self._local_rtsp_port}/live"
                    )
                    self._ready_event.set()
                    backoff = _MIN_RETRY_SECONDS
                    while not self._stop_event.is_set():
                        # session.wait(timeout=...) waits for completion and
                        # re-raises a background producer failure; a
                        # timeout alone just returns so we can re-check
                        # stop_event.
                        session.wait(timeout=1)
            except Exception as err:  # noqa: BLE001 - surfaced to setup/caller
                if not self._ready_event.is_set():
                    # Never came up even once: fail fast so config/setup
                    # can surface a clear error instead of retrying
                    # forever on a setup that will never work.
                    _LOGGER.exception("QVCloud LAN bridge failed to start")
                    self._start_error = err
                    self._ready_event.set()
                    return
                if self._stop_event.is_set():
                    return
                # quii_helper's own reconnect (inside serve_rtsp) is
                # exhausted at this point. Keep retrying the whole
                # session here with backoff instead of leaving the
                # camera permanently unavailable until HA restarts.
                self.rtsp_url = None
                _LOGGER.error(
                    "QVCloud LAN bridge lost connection, retrying in %ss: %s",
                    backoff,
                    err,
                )
                self._stop_event.wait(backoff)
                backoff = min(backoff * 2, _MAX_RETRY_SECONDS)
