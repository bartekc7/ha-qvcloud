"""Loopback TCP proxy that wakes the camera session when a viewer connects."""

from __future__ import annotations

import logging
import select
import socket
import threading
from collections.abc import Callable

_LOGGER = logging.getLogger(__name__)
CHUNK = 65536


class LazyProxy:
    """Listen on a stable local port and forward to an upstream that may be down.

    ``client_opened`` is called for every accepted connection and must return a
    callable ``wait_ready(timeout) -> bool``; the proxy closes the viewer if the
    upstream does not become ready in time. ``client_closed`` is called once
    the connection ends.
    """

    def __init__(
        self,
        port: int,
        upstream_port: int,
        *,
        client_opened: Callable[[], None],
        client_closed: Callable[[], None],
        wait_ready: Callable[[float], bool],
        ready_timeout: float,
        stop: threading.Event,
    ) -> None:
        self._upstream_port = upstream_port
        self._opened = client_opened
        self._closed = client_closed
        self._wait_ready = wait_ready
        self._ready_timeout = ready_timeout
        self._stop = stop
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", port))
        self._listener.listen(8)
        self._listener.settimeout(1)
        self._thread = threading.Thread(
            target=self._accept_loop, name="qvcloud-proxy", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        try:
            self._listener.close()
        except OSError:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(
                target=self._handle, args=(client,), name="qvcloud-viewer", daemon=True
            ).start()

    def _handle(self, client: socket.socket) -> None:
        upstream: socket.socket | None = None
        self._opened()
        try:
            if not self._wait_ready(self._ready_timeout):
                return
            upstream = socket.create_connection(
                ("127.0.0.1", self._upstream_port), timeout=5
            )
            client.settimeout(30)
            upstream.settimeout(30)
            self._pump(client, upstream)
        except OSError as err:
            _LOGGER.debug("QVCloud viewer connection ended (%s)", type(err).__name__)
        finally:
            for sock in (client, upstream):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self._closed()

    def _pump(self, a: socket.socket, b: socket.socket) -> None:
        while not self._stop.is_set():
            readable, _, _ = select.select([a, b], [], [], 1)
            for sock in readable:
                data = sock.recv(CHUNK)
                if not data:
                    return
                (b if sock is a else a).sendall(data)
