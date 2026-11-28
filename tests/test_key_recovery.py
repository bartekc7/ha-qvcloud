"""Regressions for first-frame detection and authenticated key recovery."""

import asyncio
import unittest
import xml.etree.ElementTree as ET
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from quii_helper.protocols.tcp.live.session import LanTcpConnectError

from custom_components import qvcloud
from custom_components.qvcloud import bridge, cloud, config_flow

OLD = "a" * 32
NEW = "b" * 32
PROFILE = {
    "account": "test-account",
    "password": "test-password",
    "cloud_client_uuid": "test-client",
}
DATA = {
    "device_id": "test-device",
    "stream_key": OLD,
    "auth_code": "test-code",
    "host": "192.0.2.1",
    "port": 34567,
    "channel": 1,
    "stream_quality": "low",
}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.save = Mock()
        self.state = Mock()
        self.worker = bridge.QVCloudBridge(
            {**DATA, "key_recovery": PROFILE}, 0, self.state, self.save
        )

    def test_silent_connection_recovers_and_only_saves_after_ready(self):
        attempts = []

        def camera(data, key, status):
            status("Connected")
            attempts.append(key)
            self.save.assert_not_called()
            session = SimpleNamespace(
                url="rtsp://localhost/test",
                ready=key == NEW,
                stats={"h264": {"access_units": 0}},
                wait=lambda **kw: self.worker._stop.set(),
            )
            return Mock(serve_rtsp=Mock(return_value=nullcontext(session)))

        with (
            patch.object(bridge, "_camera", camera),
            patch.object(bridge, "FIRST_FRAME_TIMEOUT", 0),
            patch.object(bridge, "fetch_stream_key", return_value=NEW) as fetch,
        ):
            self.worker._run()
        self.assertEqual(attempts, [OLD, NEW])
        self.save.assert_called_once_with(NEW)
        fetch.assert_called_once_with(PROFILE, DATA["device_id"])
        self.assertIsNone(self.worker.rtsp_url)

    def test_failed_candidate_preserves_old_key_and_throttles(self):
        attempts = []

        def reject(key):
            attempts.append(key)
            raise bridge.KeyCheckNeeded()

        with (
            patch.object(bridge, "fetch_stream_key", return_value=NEW) as fetch,
            patch.object(self.worker, "_serve", side_effect=reject),
            patch.object(
                self.worker._stop,
                "wait",
                side_effect=lambda *_: self.worker._stop.set(),
            ),
        ):
            self.worker._run()
        self.assertEqual(attempts, [OLD, NEW])
        self.assertEqual(self.worker._key, OLD)
        self.save.assert_not_called()
        fetch.assert_called_once()

    def test_verified_fresh_key_at_registration_requires_media(self):
        with (
            patch.object(
                bridge.QVCloudBridge,
                "_serve",
                side_effect=[bridge.KeyCheckNeeded, None],
            ) as serve,
            patch.object(bridge, "fetch_stream_key", return_value=NEW),
        ):
            self.assertEqual(bridge.probe_lan_key(DATA, PROFILE), NEW)
            self.assertEqual([c.args[0] for c in serve.call_args_list], [OLD, NEW])

    def test_healthy_stream_avoids_cloud(self):
        session = SimpleNamespace(
            ready=True,
            url="rtsp://localhost/test",
            wait=lambda **kw: self.worker._stop.set(),
        )
        camera = Mock(serve_rtsp=Mock(return_value=nullcontext(session)))
        with (
            patch.object(bridge, "_camera", return_value=camera),
            patch.object(bridge, "fetch_stream_key") as fetch,
        ):
            self.worker._run()
        fetch.assert_not_called()
        self.save.assert_not_called()

    def test_missing_account_and_unreachable_host_stay_local(self):
        with patch.object(bridge, "fetch_stream_key") as fetch:
            with (
                patch.object(
                    self.worker, "_serve", side_effect=LanTcpConnectError("offline")
                ),
                patch.object(
                    self.worker._stop,
                    "wait",
                    side_effect=lambda *_: self.worker._stop.set(),
                ),
            ):
                self.worker._run()
            self.worker = bridge.QVCloudBridge(DATA, 0, self.state, self.save)
            self.assertIsNone(self.worker._replacement())
            fetch.assert_not_called()

    def test_cloud_failure_and_unchanged_key_preserve_saved_key(self):
        for response in (OSError, OLD):
            with self.subTest(response=response):
                self.worker._next_lookup = 0
                with patch.object(
                    bridge,
                    "fetch_stream_key",
                    side_effect=OSError if response is OSError else None,
                    return_value=response,
                ):
                    self.assertIsNone(self.worker._replacement())
                    self.assertEqual(self.worker._key, OLD)
                    self.save.assert_not_called()


class ProblemFlagTests(unittest.TestCase):
    def test_rejected_session_without_new_key_raises_and_clears_a_problem(self):
        events = []
        worker = bridge.QVCloudBridge(
            DATA, 0, Mock(), Mock(), problem_changed=events.append
        )
        with (
            patch.object(worker, "_serve", side_effect=bridge.KeyCheckNeeded),
            patch.object(
                worker._stop, "wait", side_effect=lambda *_: worker._stop.set()
            ),
        ):
            worker._run()
        self.assertEqual(events, [True])

        session = SimpleNamespace(
            ready=True,
            url="rtsp://localhost/test",
            wait=lambda **kw: worker._stop.set(),
        )
        worker._stop.clear()
        camera = Mock(serve_rtsp=Mock(return_value=nullcontext(session)))
        with patch.object(bridge, "_camera", return_value=camera):
            worker._run()
        self.assertEqual(events, [True, False])


class CloudTests(unittest.TestCase):
    def test_authenticated_read_for_existing_device(self):
        login = ET.fromstring("<r><header><session><id>sid</id></session></header></r>")
        token = ET.fromstring(
            f"<r><content><dataEncodeKey>{NEW}</dataEncodeKey></content></r>"
        )
        with patch.object(cloud, "AuthSession") as auth:
            exchange = auth.return_value.exchange
            exchange.side_effect = [login, token]
            self.assertEqual(cloud.fetch_stream_key(PROFILE, DATA["device_id"]), NEW)
            requests = [ET.fromstring(call.args[0]) for call in exchange.call_args_list]
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0].findtext(".//account"), PROFILE["account"])
        self.assertNotIn(
            PROFILE["password"], ET.tostring(requests[0], encoding="unicode")
        )
        self.assertEqual(requests[1].findtext(".//device-id"), DATA["device_id"])
        self.assertIn("sid", ET.tostring(requests[1], encoding="unicode"))

    def test_missing_session_does_not_request_key(self):
        with patch.object(cloud, "AuthSession") as auth:
            auth.return_value.exchange.return_value = ET.fromstring("<r/>")
            with self.assertRaises(ValueError):
                cloud.fetch_stream_key(PROFILE, DATA["device_id"])
            auth.return_value.exchange.assert_called_once()


class EntryTests(unittest.IsolatedAsyncioTestCase):
    async def test_save_verified_key_without_reload_or_write_after_unload(self):
        hass = SimpleNamespace(
            loop=asyncio.get_running_loop(), data={}, config_entries=Mock()
        )
        hass.config_entries.async_forward_entry_setups = AsyncMock()
        hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
        hass.config_entries.async_reload = AsyncMock()
        hass.async_add_executor_job = AsyncMock(side_effect=lambda fn: fn())
        entry = SimpleNamespace(
            entry_id="entry",
            data=DATA.copy(),
            options={},
            async_on_unload=Mock(),
            add_update_listener=Mock(),
        )
        hass.config_entries.async_update_entry.side_effect = lambda ent, data: setattr(
            ent, "data", data
        )
        with patch.object(qvcloud, "QVCloudBridge") as factory:
            await qvcloud.async_setup_entry(hass, entry)
            verified = factory.call_args.kwargs["key_verified"]
            listener = entry.add_update_listener.call_args.args[0]
            verified(NEW)
            await asyncio.sleep(0)
            self.assertEqual(entry.data["stream_key"], NEW)
            await listener(hass, entry)
            hass.config_entries.async_reload.assert_not_awaited()
            entry.options = {"host": "192.0.2.2"}
            await listener(hass, entry)
            hass.config_entries.async_reload.assert_awaited_once()
            with patch.object(qvcloud.ir, "async_delete_issue") as delete_issue:
                await qvcloud.async_unload_entry(hass, entry)
            delete_issue.assert_called_once()
            verified(OLD)
            await asyncio.sleep(0)
            self.assertEqual(entry.data["stream_key"], NEW)

    async def test_options_and_register_forms_render(self):
        entry = SimpleNamespace(data=DATA, options={})
        flow = config_flow.QVCloudOptionsFlow(entry)
        cfg = config_flow.QVCloudConfigFlow()
        cfg.hass = SimpleNamespace(
            async_add_executor_job=AsyncMock(side_effect=lambda fn: fn())
        )
        with patch.object(flow, "async_show_form", side_effect=lambda **kw: kw):
            form = await flow.async_step_init()
            fields = {str(k) for k in form["data_schema"].schema}
            self.assertNotIn("enable_key_recovery", fields)
            self.assertNotIn("port", fields)
            self.assertNotIn("gate_channel", fields)
            shown = form["data_schema"]({"host": "192.0.2.1"})
            flat = config_flow._flatten(shown)
            self.assertTrue(flat["enable_audio"])
            self.assertEqual(flat["port"], 34567)
            await flow.async_step_recovery()
        with (
            patch.object(cfg, "async_show_form", side_effect=lambda **kw: kw),
            patch.object(config_flow, "_discover_monitors", return_value=["192.0.2.5"]),
        ):
            register = await cfg.async_step_register()
            advanced = next(
                k for k in register["data_schema"].schema if str(k) == "advanced"
            ).default()
            self.assertEqual(advanced["camera_oem"], "G0108")
            self.assertEqual(advanced["camera_app_id"], 4108)
            await cfg.async_step_manual()
            lan = await cfg.async_step_lan_after_register()
            lan_input = lan["data_schema"]({})
            self.assertEqual(lan_input["host"], "192.0.2.5")
            self.assertEqual(lan_input["advanced"]["stream_quality"], "high")

    async def test_legacy_entry_is_asked_for_account_once(self):
        entry = SimpleNamespace(data=DATA, options={})
        flow = config_flow.QVCloudOptionsFlow(entry)
        settings = {"host": DATA["host"], "enable_gate_button": False}
        with (
            patch.object(flow, "async_show_form", side_effect=lambda **kw: kw),
            patch.object(flow, "async_create_entry", side_effect=lambda **kw: kw),
        ):
            form = await flow.async_step_init(settings)
            self.assertEqual(form["step_id"], "recovery")
            skipped = await flow.async_step_recovery({"account": ""})
            self.assertNotIn("key_recovery", skipped["data"])
            incomplete = await flow.async_step_recovery({"account": "x"})
            self.assertEqual(incomplete["errors"], {"base": "recovery_password_required"})
            result = await flow.async_step_recovery(PROFILE)
            self.assertEqual(result["data"]["key_recovery"], PROFILE)
            entry.options = result["data"]
            kept = await flow.async_step_init(settings)
            self.assertEqual(kept["data"]["key_recovery"], PROFILE)


class LazySessionTests(unittest.TestCase):
    def _bridge(self):
        worker = bridge.QVCloudBridge(DATA, 0, Mock(), Mock())
        worker._proxy = Mock()
        return worker

    def test_session_waits_for_a_viewer_and_closes_when_unwatched(self):
        worker = self._bridge()
        calls = []

        def serve(key):
            calls.append(key)
            worker._stop.set()

        with patch.object(worker, "_serve", side_effect=serve):
            thread = __import__("threading").Thread(target=worker._run)
            thread.start()
            thread.join(0.3)
            self.assertEqual(calls, [])
            worker._viewer_opened()
            thread.join(3)
        self.assertEqual(calls, [OLD])
        worker._viewer_closed()
        with patch.object(bridge, "IDLE_TIMEOUT", 0):
            self.assertTrue(worker._idle())
        worker._viewer_opened()
        with patch.object(bridge, "IDLE_TIMEOUT", 0):
            self.assertFalse(worker._idle())

    def test_stale_demand_does_not_restart_an_unwatched_session(self):
        worker = self._bridge()
        worker._viewer_opened()
        worker._viewer_closed()
        self.assertTrue(worker._demand.is_set())
        worker._clear_unwatched_demand()
        self.assertFalse(worker._demand.is_set())

    def test_failure_marks_unavailable_and_proxy_mode_retries_fast(self):
        worker = self._bridge()
        worker._viewer_opened()
        waits = []
        with (
            patch.object(worker, "_serve", side_effect=LanTcpConnectError("offline")),
            patch.object(
                worker._stop,
                "wait",
                side_effect=lambda t: (waits.append(t), worker._stop.set()),
            ),
        ):
            worker._run()
        self.assertFalse(worker.available)
        self.assertEqual(waits, [bridge.PROXY_RETRY_DELAY])


class ProxyTests(unittest.TestCase):
    def _echo_server(self):
        import socket
        import threading

        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)

        def run():
            conn, _ = server.accept()
            while data := conn.recv(1024):
                conn.sendall(data.upper())
            conn.close()

        threading.Thread(target=run, daemon=True).start()
        return server

    def test_proxy_wakes_upstream_and_forwards_bytes(self):
        import socket
        import threading

        from custom_components.qvcloud.lazy_proxy import LazyProxy

        upstream = self._echo_server()
        events = []
        stop = threading.Event()
        proxy = LazyProxy(
            bridge._free_port(),
            upstream.getsockname()[1],
            client_opened=lambda: events.append("open"),
            client_closed=lambda: events.append("close"),
            wait_ready=lambda timeout: True,
            ready_timeout=1,
            stop=stop,
        )
        port = proxy._listener.getsockname()[1]
        proxy.start()
        with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
            client.sendall(b"describe")
            self.assertEqual(client.recv(100), b"DESCRIBE")
        proxy.close()
        upstream.close()
        self.assertEqual(events[0], "open")
        self.assertIn("close", events)

    def test_proxy_drops_viewer_when_upstream_never_ready(self):
        import socket
        import threading

        from custom_components.qvcloud.lazy_proxy import LazyProxy

        closed = threading.Event()
        proxy = LazyProxy(
            bridge._free_port(),
            1,
            client_opened=lambda: None,
            client_closed=closed.set,
            wait_ready=lambda timeout: False,
            ready_timeout=1,
            stop=threading.Event(),
        )
        port = proxy._listener.getsockname()[1]
        proxy.start()
        with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
            self.assertEqual(client.recv(100), b"")
        self.assertTrue(closed.wait(2))
        proxy.close()


class DiscoveryAndGateTests(unittest.IsolatedAsyncioTestCase):
    def test_discovery_filters_candidates_and_never_raises(self):
        found = [
            SimpleNamespace(host="192.0.2.5", stream_port_open=True, is_qualvision_http=False),
            SimpleNamespace(host="192.0.2.6", stream_port_open=False, is_qualvision_http=True),
            SimpleNamespace(host="192.0.2.7", stream_port_open=False, is_qualvision_http=False),
        ]
        with (
            patch.object(config_flow, "discover_local_ips", return_value=["192.0.2.2"]),
            patch.object(config_flow, "discover_lan_devices", return_value=found),
        ):
            self.assertEqual(config_flow._discover_monitors(), ["192.0.2.5", "192.0.2.6"])
        with patch.object(config_flow, "discover_local_ips", side_effect=OSError):
            self.assertEqual(config_flow._discover_monitors(), [])

    async def test_registration_can_enable_gate_button_with_the_same_pin(self):
        cfg = config_flow.QVCloudConfigFlow()
        cfg.hass = SimpleNamespace(
            async_add_executor_job=AsyncMock(side_effect=lambda fn, *a: fn(*a))
        )
        registered = {
            "device_id": "d",
            "stream_key": OLD,
            "auth_code": "c",
            "key_recovery": PROFILE,
        }
        user_input = {
            "device_id": "d",
            "device_pin": "1234",
            "enable_gate_button": True,
            "advanced": {},
        }
        with (
            patch.object(cfg, "async_show_form", side_effect=lambda **kw: kw),
            patch.object(config_flow, "_discover_monitors", return_value=[]),
            patch.object(config_flow, "_register_device", return_value=registered),
        ):
            await cfg.async_step_register(user_input)
        self.assertEqual(cfg._registration_options["key_recovery"], PROFILE)
        self.assertTrue(cfg._registration_options["enable_gate_button"])
        self.assertEqual(cfg._registration_options["device_pin"], "1234")
