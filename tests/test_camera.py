#!/usr/bin/env python3
"""Camera player files, the start order of the older camera, the browser environment and blocked permissions."""

from __future__ import annotations

import json
import pathlib
import sys
import unittest
import urllib.request
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.modules.setdefault("orca", None)  # Debian has a screen reader with the same module name

from anycubic_orca_plugin import cloud, web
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
