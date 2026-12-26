"""Slots, flush volumes, temporary files, the answer of the printer and the Cloud session."""
import http.server
import io
import json
import pathlib
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
import zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.modules.setdefault("orca", None)  # Debian has a screen reader with the same module name

from anycubic_orca_plugin import cloud, print_file, web
from anycubic_orca_plugin.cloud import AnycubicCloudClient, AnycubicCloudError, AnycubicCloudSession
from anycubic_orca_plugin.printer_agent import AnycubicPrinterAgent
from anycubic_orca_plugin.protocol import AnycubicLanSession
from anycubic_orca_plugin.workbench_page import AnycubicWorkbenchPage

GCODE = (
    "; HEADER_BLOCK_START\n; HEADER_BLOCK_END\nT0\nT2\n"
    "; filament_colour = #FF0000;#00FF00;#0000FF\n; filament_type = PLA;PETG;PLA\n"
    "; flush_volumes_matrix = 0,100,200,110,0,210,120,130,0\n; flush_volumes_vector = 140,140,140,140,140,140\n"
    "; filament used [mm] = 10.0, 0.0, 20.0\n"
).encode()


def slot(n, kind="PLA", color="#FF0000", **more):
    return {"slot": n, "box_id": n // 4, "box_slot": n % 4, "source": "ace", "type": kind, "color": color, "available": True, **more}


SLOTS = [slot(0, "PLA High Speed", "#0000F0"), slot(1, "PETG", "#FF0000"), slot(2, color="#F00000"), slot(3, "?", available=False)]


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class PrintFileTest(unittest.TestCase):
    def test_flush_volumes_of_orcaslicer_reach_the_printer(self):
        out = print_file.add_paint_info(GCODE)
        header = out[:out.index(b"; HEADER_BLOCK_END")].decode().splitlines()
        info = json.loads(next(l for l in header if l.startswith("; project_info = ")).split(" = ", 1)[1])
        self.assertEqual(info["flush_volumes_matrix"], [0, 100, 200, 110, 0, 210, 120, 130, 0])
        self.assertEqual((info["flush_multiplier"], len(info["flush_volumes_vector"])), (1.0, 6))
        two_nozzles = GCODE.replace(b"130,0\n", b"130,0,0,100,200,110,0,210,120,130,0\n")
        for other in (two_nozzles, GCODE.replace(b"0,100,", b"x,100,"), GCODE.replace(b"flush_volumes_matrix", b"other")):
            out = print_file.add_paint_info(other)
            self.assertIn(b"; paint_info", out)
            self.assertNotIn(b"project_info", out)

    def test_used_filaments_also_from_3mf(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as zf:
            zf.writestr("Metadata/plate_1.gcode", GCODE)
        for content in (GCODE, data.getvalue()):
            self.assertEqual([f["paint_index"] for f in print_file.used_filaments(content)], [0, 2])
        self.assertEqual(print_file.used_filaments(b"G28\n"), [])
        self.assertEqual(print_file.used_filaments(b"PK broken"), [])

    def test_filaments_of_a_cloud_file(self):
        rows = [{"paint_index": 2, "material_type": "PLA", "paint_color": [1, 2, 3], "filament_used": 5},
                {"paint_index": 0, "material_type": "PETG", "paint_color": "#0A0B0C"},
                {"paint_index": 1, "material_type": "PLA", "filament_used": 0}]
        want = [{"paint_index": 0, "material_type": "PETG", "paint_color": [10, 11, 12]},
                {"paint_index": 2, "material_type": "PLA", "paint_color": [1, 2, 3]}]
        for data in ({"paint_info": rows}, {"slice_param": json.dumps({"paint_infos": rows})}, {"a": {"paint_info": json.dumps(rows)}}):
            self.assertEqual(print_file.filaments_from_info(data), want)
        for data in (None, [], {}, {"paint_info": "x"}, {"paint_info": rows + [{"material_type": "PLA"}]}):
            self.assertEqual(print_file.filaments_from_info(data), [])

    def test_suggested_slots(self):
        used = print_file.used_filaments(GCODE)
        kind = lambda name: cloud.orca_filament(name)[0]
        usable = print_file.usable_slots(SLOTS)
        self.assertEqual(print_file.suggest_slots(used, usable, kind), {0: 2, 2: 0})
        self.assertEqual(print_file.suggest_slots(used, usable[1:2], kind), {})
        mapping = print_file.mapping_for(used, usable, {0: 2, 2: 0})
        self.assertEqual([(m["paint_index"], m["ams_index"]) for m in mapping], [(0, 2), (2, 0)])
        self.assertEqual(mapping[0]["paint_color"], [255, 0, 0, 255])
        for choice in ({0: 2}, {0: 2, 2: 3}):
            with self.assertRaises(ValueError):
                print_file.mapping_for(used, usable, choice)

    def test_missing_slot_stops_the_print(self):
        used = print_file.used_filaments(GCODE)
        self.assertIn("filament 3 (PLA #0000FF)", print_file.missing_slots(used, [{"paint_index": 0}], SLOTS))
        self.assertTrue(print_file.missing_slots(used, [], SLOTS))
        self.assertEqual(print_file.missing_slots(used, [{"paint_index": 0}, {"paint_index": 2}], SLOTS), "")
        self.assertEqual(print_file.missing_slots(used[:1], [], SLOTS), "")  # external spool
        self.assertEqual(print_file.missing_slots(used, [], []), "")  # no ACE
        self.assertTrue(print_file.missing_slots(used, [], None))  # the slots could not be read


class CloudPrintTest(unittest.TestCase):
    def setUp(self):
        self.agent = AnycubicPrinterAgent()
        self.agent.configure_cloud("tok", "en", "Me", "ACCOUNT")
        self.client = self.agent.get_cloud_client()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = pathlib.Path(self.folder.name) / "a.gcode"
        self.file.write_bytes(GCODE)

    def _print(self, mapping):
        info = [{"ams": m, "sourceColor": "", "targetColor": "", "filamentType": "PLA"} for m in mapping]
        params = types.SimpleNamespace(filename=str(self.file), project_name="a", dev_id="7", dev_ip="", ams_mapping_info=json.dumps(info))
        said = []
        result = self.agent.start_print(params, lambda *a: said.append(a), None, None)
        return result, said[-1]

    def test_orcaslicer_print(self):
        with mock.patch.object(self.client, "list_printers"), mock.patch.object(self.agent, "print_filaments", return_value=SLOTS), \
             mock.patch.object(self.client, "upload_bytes", return_value={"file_id": 5}) as upload, \
             mock.patch.object(cloud.time, "sleep"), \
             mock.patch.object(self.client, "start_print", side_effect=[AnycubicCloudError("No file found"), {}]) as start:
            code, said = self._print([2, -1, -1])
            self.assertEqual(code, -5010)
            self.assertIn("filament 3", said[2])
            upload.assert_not_called()
            self.assertEqual(self._print([2, -1, 0])[0], 0)
            self.assertTrue(upload.call_args.kwargs["temporary"])
            self.assertEqual(start.call_count, 2)

    def _expire(self):
        self.client._set_expired(True)

    def test_session_is_renewed_for_a_print_but_not_in_the_background(self):
        def login(client, token, pc_id=None):
            self.assertEqual(token, "ACCOUNT")
            return {"token": "new", "user_name": ""}

        with mock.patch.object(AnycubicCloudClient, "login_with_access_token", autospec=True, side_effect=login) as again:
            with mock.patch.object(self.client, "list_printers", side_effect=lambda: self._expire()):
                now = self.agent.cloud_client_for_print()
            self.assertEqual((now.token, now.expired, again.call_count), ("new", False, 1))
            state = self.agent.get_cloud_state()
            self.assertEqual((state["user_name"], state["can_reconnect"], state["expired"]), ("Me", True, False))
            self.assertEqual(json.loads(self.agent.get_config())["cloud_account_token"], "ACCOUNT")
            self.agent.renew_cloud_session()  # nothing to do
            self.assertEqual(again.call_count, 1)

        asked = []
        session = AnycubicCloudSession(now, 7)

        def ended(_pid):
            asked.append(1)
            now._set_expired(True)
            raise AnycubicCloudError("ended", code=10001)

        with mock.patch.object(now, "get_printer_detail", side_effect=ended), \
             mock.patch.object(AnycubicCloudClient, "login_with_access_token") as again:
            session.poll_interval = 0.01
            session.start()
            time.sleep(0.3)
            self.assertEqual(len(asked), 1)
            again.assert_not_called()
            now._set_expired(False)
            self.assertTrue(wait_for(lambda: len(asked) == 2, 4))
            session.stop()

    def test_failed_renewal_and_sign_out(self):
        self._expire()
        with mock.patch.object(AnycubicCloudClient, "login_with_access_token", side_effect=AnycubicCloudError("no", code=5)):
            with self.assertRaisesRegex(AnycubicCloudError, "Sign in again"):
                self.agent.renew_cloud_session()
        self.assertTrue(self.agent.get_cloud_state()["expired"])
        self.agent.logout_cloud()
        self.assertNotIn("ACCOUNT", self.agent.get_config())
        self.assertFalse(self.agent.get_cloud_state()["can_reconnect"])

    def test_failed_upload_is_deleted_and_an_upload_only_file_is_kept(self):
        sent = []

        def answer(method, endpoint, payload=None, **_):
            sent.append((endpoint.rsplit("/", 1)[1], payload))
            if endpoint.endswith("lockStorageSpace") and "un" not in endpoint:
                return {"id": 9, "preSignUrl": "https://x/y"}
            if endpoint.endswith("newUploadFile") and fail:
                raise AnycubicCloudError("no", code=3)
            return {"id": 1}

        with mock.patch.object(self.client, "request", side_effect=answer), mock.patch.object(self.client, "_put_file"):
            fail = False
            self.client.upload_bytes("a.gcode", b"x")
            self.assertEqual(sent[0][1]["is_temp_file"], 0)
            self.assertEqual(sent[-1], ("unlockStorageSpace", {"id": 9, "is_delete_cos": 0}))
            fail = True
            with self.assertRaises(AnycubicCloudError):
                self.client.upload_bytes("a.gcode", b"x")
            self.assertEqual(sent[-1], ("unlockStorageSpace", {"id": 9, "is_delete_cos": 1}))

    def test_unanswered_order_is_not_sent_twice(self):
        for error, calls in ((AnycubicCloudError("timeout"), 1), (AnycubicCloudError("ended", code=10001), 1), (AnycubicCloudError("no", code=3), 2)):
            with mock.patch.object(self.client, "request", side_effect=error) as request:
                with self.assertRaises(AnycubicCloudError):
                    self.client.start_print(7, 5)
                self.assertEqual(request.call_count, calls)

    def _page(self, used, filaments, answer, wait=3.0):
        page = AnycubicWorkbenchPage()
        with mock.patch("anycubic_orca_plugin.workbench_page.get_active_agent", return_value=self.agent), \
             mock.patch.object(self.client, "list_printers"), \
             mock.patch.object(self.agent, "print_filaments", return_value=filaments), \
             mock.patch.object(self.client, "get_file_filaments", return_value=used), \
             mock.patch.object(self.client, "start_print") as start:
            page.on_message({"action": "cloud_print_file", "printer_id": 7, "file_id": 5, "gcode_id": 6, "filename": "a"})
            wait_for(lambda: start.called or any(m["type"] == "choose_slots" for m in page._posted))
            asked = next((m for m in page._posted if m["type"] == "choose_slots"), None)
            if asked:
                start.assert_not_called()
                page.on_message({"action": "cloud_slots_chosen", "job": asked["job"], "slots": answer})
                wait_for(lambda: start.called, wait)
            return asked, start.call_args and [(m["paint_index"], m["ams_index"]) for m in start.call_args.kwargs["ams_box_mapping"]]

    def test_cloud_file_asks_for_slots(self):
        used = print_file.used_filaments(GCODE)
        asked, started = self._page(used, SLOTS, {"0": 2, "2": 0})
        self.assertEqual([f["slot"] for f in asked["filaments"]], [2, 0])
        self.assertEqual([s["label"] for s in asked["slots"]], ["ACE 1 Slot 1", "ACE 1 Slot 2", "ACE 1 Slot 3"])
        self.assertEqual(started, [(0, 2), (2, 0)])
        self.assertIsNone(self._page(used, SLOTS, {"0": 2, "2": -1}, 0.5)[1])
        self.assertEqual(self._page(used[:1], SLOTS, {"0": -1})[1], [])  # external spool
        asked, started = self._page([], SLOTS, {"0": -1, "1": 1})  # filaments not known
        self.assertEqual((asked["known"], len(asked["filaments"]), started), (False, 4, [(1, 1)]))
        self.assertIsNone(self._page([], SLOTS, {}, 0.5)[1])
        self.assertEqual(self._page(used, [], {}), (None, []))  # no ACE


class LanStartTest(unittest.TestCase):
    def _start(self, *reports, timeout=0.2, watch=0.1):
        session = AnycubicLanSession("10.0.0.1")
        with mock.patch.object(session, "publish", return_value=True):
            self.assertTrue(session.start_local_print_task("a.gcode"))
        for action, state, code in reports:
            session.apply_mqtt_report("print", {"action": action, "state": state, "code": code, "msg": "abnormal end"})
        began = time.monotonic()
        return session.confirm_print_start(timeout, watch), time.monotonic() - began

    def test_answer_of_the_printer(self):
        (ok, why), _ = self._start(("start", "checking", 200), ("start", "printing", 200), ("stop", "stoped", 10111))
        self.assertFalse(ok)
        self.assertIn("10111", why)
        self.assertIn("abnormal end", why)
        self.assertFalse(self._start(("start", "failed", 200))[0][0])
        self.assertIn("stopped on the printer", self._start(("stop", "stoped", 200))[0][1])
        self.assertTrue(self._start(("start", "printing", 200))[0][0])
        self.assertTrue(self._start(("update", "stoped", 1))[0][0])
        self.assertTrue(self._start()[0][0])
        (ok, _), took = self._start(("start", "auto_leveling", 200), timeout=5, watch=5)
        self.assertTrue(ok)
        self.assertLess(took, 1)
        self.assertEqual(AnycubicLanSession("10.0.0.1").confirm_print_start(), (True, ""))


class AceReadingsTest(unittest.TestCase):
    def _unit(self, **box):
        box = {"id": 0, "loaded_slot": -1, "slots": [{"index": 0, "type": "PLA", "color": [1, 2, 3], "status": 5}], **box}
        snap = cloud.normalize_cloud_telemetry(1, {"info": {"device_status": 1}, "multi_color_box": [box]})
        lan = AnycubicLanSession("10.0.0.1")
        lan.apply_mqtt_report("multiColorBox", {"action": "getInfo", "code": 200, "data": {"multi_color_box": [box]}})
        units = [p["print"]["ams"]["ams"][0] for p in (cloud.cloud_telemetry_to_orca_push_status(snap), lan.to_orca_push_status())]
        for key in ("humidity", "humidity_raw", "temp"):
            self.assertEqual(units[0].get(key), units[1].get(key))
        self.assertEqual([u["tray"][0]["remain"] for u in units], [-1, -1])
        return units[0]

    def test_real_values_or_nothing(self):
        unit = self._unit(humidity=31, temp=27)
        self.assertEqual((unit["humidity"], unit["humidity_raw"], unit["temp"]), ("4", "31", "27.0"))
        self.assertEqual([self._unit(humidity=h)["humidity"] for h in (5, 45, 79, 100)], ["5", "3", "2", "1"])
        for box in ({}, {"humidity": 0, "temp": 0}, {"drying_status": {"status": 1, "temp": 45}}):
            unit = self._unit(**box)
            self.assertEqual(unit["humidity"], "0")
            self.assertNotIn("temp", unit)


class WebTest(unittest.TestCase):
    def test_requests(self):
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seen.append((self.command, self.path, body, self.headers.get("XX-Token")))
                status = {"/moved": 302, "/bad": 418}.get(self.path, 200)
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/ok?x=1")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"hi")

            do_GET = do_PUT = do_POST = _answer

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"

        def ask(path, **kwargs):
            return web.http_open(urllib.request.Request(base + path, headers={"XX-Token": "t"}, **kwargs), timeout=3)

        with mock.patch("urllib.request.urlopen", side_effect=AssertionError), mock.patch("urllib.request.getproxies", return_value={}):
            with ask("/moved") as resp:
                self.assertEqual((resp.status, resp.read()), (200, b"hi"))
            ask("/put?sig=a%2Fb", data=b"abc", method="PUT")
            with self.assertRaises(urllib.error.HTTPError) as caught:
                ask("/bad", data=b"")
            self.assertEqual((caught.exception.code, caught.exception.read()), (418, b"hi"))
        self.assertEqual(seen[1:], [("GET", "/ok?x=1", b"", "t"), ("PUT", "/put?sig=a%2Fb", b"abc", "t"), ("POST", "/bad", b"", "t")])
        with mock.patch("urllib.request.getproxies", return_value={"http": base}), mock.patch("urllib.request.proxy_bypass", return_value=False):
            web.http_open(urllib.request.Request("http://printer.test/info"), timeout=3)
        self.assertEqual(seen[-1][1], "http://printer.test/info")


if __name__ == "__main__":
    unittest.main()
