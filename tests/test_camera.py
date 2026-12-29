#!/usr/bin/env python3
"""Camera player files, the start order of the older camera, the browser environment and blocked permissions."""

from __future__ import annotations

import json
import pathlib
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.modules.setdefault("orca", None)  # Debian has a screen reader with the same module name

from anycubic_orca_plugin import cloud, web, workbench_page
from anycubic_orca_plugin.camera_player import CAMERA_PLAYER_HTML, PLAYER_SCRIPTS
from anycubic_orca_plugin.cloud import AnycubicCloudClient, AnycubicCloudSession
from anycubic_orca_plugin.cloud_live import CloudLiveLink
from anycubic_orca_plugin.printer_agent import AnycubicPrinterAgent, CameraSnapshotServer
from anycubic_orca_plugin.protocol import AnycubicLanSession


class PlayerTest(unittest.TestCase):
    def test_player_loads_its_libraries_from_the_plugin(self):
        self.assertNotRegex(CAMERA_PLAYER_HTML, r"https://[^`'\"]*\.js")
        server = CameraSnapshotServer(port=0)
        server.start()
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for path, start in (("/js/agora.js", b"AgoraWebSDK_N-v4.22.0"), ("/js/flv.js", b"flvjs")):
                self.assertIn(path, CAMERA_PLAYER_HTML)
                self.assertIn(path, PLAYER_SCRIPTS)
                with opener.open(f"http://127.0.0.1:{server.bound_port}{path}", timeout=5) as res:
                    self.assertIn("javascript", res.headers["Content-Type"])
                    self.assertIn(start, res.read()[:2000])
        finally:
            server.stop()


class CameraInBrowserTest(unittest.TestCase):
    """Linux: OrcaSlicer's web view has no WebRTC, so the player runs in the user's own browser."""

    def setUp(self):
        self.agent = AnycubicPrinterAgent()
        self.server = self.agent._snapshot_server = CameraSnapshotServer(port=0)
        self.server.on_camera_request = self.agent.get_cloud_camera
        self.server.on_print_status = self.agent.get_print_status
        self.client = mock.Mock()
        self.client.get_camera_credentials.return_value = {"provider": "aws_kvs", "region": "x"}
        self.session = mock.Mock(printer_id=7)
        self.session.public_telemetry.return_value = {}
        for name, value in (("get_cloud_client", self.client), ("get_cloud_session", self.session),
                            ("get_cloud_state", {"printer_id": 7})):
            patcher = mock.patch.object(self.agent, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.server.stop)

    def ask(self, question, origin=None):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        own = f"http://127.0.0.1:{self.server.bound_port}"
        request = urllib.request.Request(f"{own}/camera", data=question.encode(), headers={"Origin": origin or own})
        with opener.open(request, timeout=5) as res:
            self.assertIsNone(res.headers["Access-Control-Allow-Origin"])
            return json.loads(res.read())

    def test_camera_is_on_from_play_to_stop(self):
        self.server.start()
        self.assertEqual(self.ask("start"), {"printer": 0})
        self.client.get_camera_credentials.assert_not_called()
        url = self.agent.set_browser_camera(True)
        self.assertEqual(url, f"http://127.0.0.1:{self.server.bound_port}/player.html")
        self.assertEqual(self.ask("state")["printer"], 7)
        self.client.get_camera_credentials.assert_not_called()
        for _ in range(2):  # any number of tabs and browsers
            self.assertEqual(self.ask("start")["creds"]["provider"], "aws_kvs")
        self.client.get_camera_credentials.assert_called_with(7)
        self.session.start_camera.assert_called_with()
        self.agent.set_browser_camera(False)
        self.assertEqual(self.ask("start"), {"printer": 0})

    def test_page_shows_the_print_status(self):
        self.agent.set_browser_camera(True)
        self.session.public_telemetry.return_value = {"connected": True, "state": "printing", "nozzle_temp": 220.0, "files": {}}
        shown = self.ask("state")["print"]
        self.assertEqual((shown["state"], shown["nozzle_temp"]), ("printing", 220.0))
        self.assertNotIn("files", shown)
        self.session.public_telemetry.return_value = {"connected": False, "state": "idle"}
        self.assertEqual(self.ask("state")["print"], {})
        self.session.printer_id = 9  # another printer is connected
        self.assertEqual(self.ask("state")["print"], {})

    def test_camera_follows_the_selected_printer(self):
        self.agent._remember_cloud_printer(8, "B")
        self.assertEqual(self.server.browser_camera, 0)
        self.agent.set_browser_camera(True)
        self.agent._remember_cloud_printer(8, "B")
        self.assertEqual(self.server.browser_camera, 8)

    def test_browser_always_gets_the_same_address(self):
        # OrcaSlicer on Linux remembers the permission only for the whole address
        with mock.patch("anycubic_orca_plugin.printer_agent.open_url_in_browser") as opened:
            self.agent.open_camera_in_browser()
            self.agent.open_camera_in_browser()
        self.assertEqual([c.args[0] for c in opened.call_args_list], [f"http://127.0.0.1:{self.server.bound_port}/player.html"] * 2)

    def test_error_from_the_cloud_is_shown(self):
        self.agent.set_browser_camera(True)
        self.client.get_camera_credentials.side_effect = cloud.AnycubicCloudError("printer offline")
        self.assertEqual(self.ask("start"), {"printer": 7, "error": "printer offline"})

    def test_other_websites_get_nothing(self):
        self.agent.set_browser_camera(True)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.ask("start", "https://example.com")
        self.assertEqual(caught.exception.code, 404)
        self.client.get_camera_credentials.assert_not_called()

    def test_page_tells_to_click_again_after_the_permission(self):
        page = workbench_page.AnycubicWorkbenchPage()
        done, posted = threading.Event(), []
        page.post_message = lambda msg: (posted.append(msg), done.set())
        with mock.patch.object(workbench_page, "get_active_agent", return_value=self.agent), \
                mock.patch("anycubic_orca_plugin.printer_agent.open_url_in_browser", side_effect=PermissionError):
            page.on_message({"action": "camera_browser"})
            self.assertTrue(done.wait(5))
        self.assertIn("click the button again", posted[0]["message"])

    def test_unused_connection_does_not_block_the_server(self):
        self.server.start()
        with socket.create_connection(("127.0.0.1", self.server.bound_port)):
            self.assertEqual(self.ask("state"), {"printer": 0})

    def test_workbench_offers_the_browser_only_without_webrtc(self):
        page = workbench_page.AnycubicWorkbenchPage()
        posted = []
        page.post_message = posted.append
        self.agent.get_session = lambda: None
        with mock.patch.object(workbench_page, "get_active_agent", return_value=self.agent):
            page.on_message({"action": "camera_play", "webrtc": False})
            self.assertTrue(posted[0]["url"].endswith("/player.html"))
            self.assertEqual(self.server.browser_camera, 7)
            page.on_message({"action": "camera_stop"})
            self.assertEqual(self.server.browser_camera, 0)
            page.on_message({"action": "camera_play", "webrtc": False, "auto": True})  # from the Device tab
            self.assertEqual((posted.pop()["url"], self.server.browser_camera), ("", 0))
            self.client.get_camera_credentials.assert_not_called()
            page.on_message({"action": "camera_play", "webrtc": True})
            end = time.monotonic() + 5
            while len(posted) < 2 and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual((posted[1]["type"], posted[1]["mode"]), ("camera_stream_config", "cloud_webrtc"))


class StartOrderTest(unittest.TestCase):
    def test_start_order_goes_to_the_printer(self):
        link = CloudLiveLink("t", lambda: "a@b", "20021", "KEY", mock.Mock(), mock.Mock(), mock.Mock())
        self.assertFalse(link.start_camera())
        link._client, link.connected = mock.Mock(), True
        link._client.publish.return_value.rc = 0
        session = AnycubicCloudSession(AnycubicCloudClient("t"), 7)
        self.assertFalse(session.start_camera())
        session._live = link
        self.assertTrue(session.start_camera())
        topic, body = link._client.publish.call_args.args
        self.assertEqual(topic, "anycubic/anycubicCloud/v1/web/printer/20021/KEY/video")
        self.assertEqual((json.loads(body)["type"], json.loads(body)["action"]), ("video", "startCapture"))


class BrowserTest(unittest.TestCase):
    def test_browser_does_not_get_the_files_of_the_appimage(self):
        env = {"APPDIR": "/tmp/.mount_x", "APPIMAGE": "/home/u/Orca.AppImage", "HOME": "/home/u", "EMPTY": "",
               "LD_LIBRARY_PATH": "/tmp/.mount_x/lib:/tmp/.mount_x/bin", "PATH": "/tmp/.mount_x/bin:/usr/bin",
               "XDG_DATA_DIRS": "/tmp/.mount_x/share:/usr/share", "GST_PLUGIN_SYSTEM_PATH": "", "OTHER": "/tmp/.mount_xy/a"}
        with mock.patch.object(cloud.sys, "platform", "linux"), mock.patch.dict(cloud.os.environ, env, clear=True):
            got = cloud.browser_env()
        self.assertEqual(got, {"HOME": "/home/u", "EMPTY": "", "PATH": "/usr/bin", "XDG_DATA_DIRS": "/usr/share",
                               "OTHER": "/tmp/.mount_xy/a"})
        with mock.patch.object(cloud.sys, "platform", "linux"), mock.patch.dict(cloud.os.environ, {"HOME": "/h"}, clear=True):
            self.assertIsNone(cloud.browser_env())


class PermissionTest(unittest.TestCase):
    def test_tries_get_rarer_and_end(self):
        gate, now = web.PermissionGate(), [0.0]
        with mock.patch.object(web.time, "monotonic", side_effect=lambda: now[0]):
            self.assertTrue(gate.ready())
            for wait in gate.WAITS:
                gate.denied()
                self.assertFalse(gate.ready())
                now[0] += wait
                self.assertTrue(gate.ready())
            gate.denied()
            now[0] += 1e6
            self.assertTrue(gate.closed)
            self.assertFalse(gate.ready())
            gate.allowed()
            self.assertTrue(gate.ready())

    def test_lan_connection_stops_asking(self):
        messages = []
        session = AnycubicLanSession("10.0.0.1", on_connect_cb=lambda ok, dev, msg: messages.append(msg))
        with mock.patch.object(web.PermissionGate, "WAITS", (0.0, 0.0)), \
                mock.patch("anycubic_orca_plugin.protocol.fetch_lan_credentials", side_effect=PermissionError) as fetch, \
                mock.patch.object(session._stop_event, "wait", side_effect=lambda t=None: session._stop_event.set() or True):
            session._run_loop()
        self.assertEqual(fetch.call_count, 3)
        self.assertIn("click Connect", messages[-1])

    def test_cloud_requests_in_the_background_stop_asking(self):
        client = AnycubicCloudClient("t")
        session = AnycubicCloudSession(client, 7)
        waits = []

        def wait(seconds=None):
            waits.append(seconds)
            if len(waits) > 6:
                session._stop.set()
            return session._stop.is_set()

        with mock.patch.object(web.PermissionGate, "WAITS", (0.0, 0.0)), \
                mock.patch.object(session._stop, "wait", side_effect=wait), \
                mock.patch.object(web, "http_open", side_effect=PermissionError) as opened:
            session._loop()
            self.assertEqual(opened.call_count, 3)
            agent = AnycubicPrinterAgent()
            agent._cached_cloud_printers = []
            agent._discovery_stop = mock.Mock()
            agent._discovery_stop.is_set.side_effect = [False, True]
            with mock.patch("anycubic_orca_plugin.printer_agent.discover_printers_ssdp", return_value=[]), \
                    mock.patch.object(agent, "get_cloud_client", return_value=client):
                agent._discovery_worker()
            self.assertEqual(opened.call_count, 3)
        with mock.patch.object(web, "http_open", return_value=web.Response(200, {}, b'{"code":1,"data":[]}')):
            client.request("GET", "/x")  # the user clicked and it worked
        self.assertTrue(client.gate.ready())


if __name__ == "__main__":
    unittest.main()
