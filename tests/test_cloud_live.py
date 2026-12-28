#!/usr/bin/env python3
"""Live Cloud reports: ACE and RFID data, temperatures, sign-in limits and the numbering of the slots."""

from __future__ import annotations

import pathlib
import subprocess
import sys
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.modules.setdefault("orca", None)

from anycubic_orca_plugin import cloud, cloud_live
from anycubic_orca_plugin.cloud import AnycubicCloudClient, AnycubicCloudError, AnycubicCloudSession, cloud_telemetry_to_orca_push_status
from anycubic_orca_plugin.printer_agent import AnycubicPrinterAgent, build_anycubic_ams_mapping_from_params
from anycubic_orca_plugin.protocol import AnycubicLanSession


def slot(index, **more):
    """A slot as a Kobra reports it (fields and values from a recorded report)."""
    return {"brand_name": "public", "color": [225, 6, 0], "consumables_percent": 100, "edit_status": 1, "icon_type": 0,
            "index": index, "material_name": "", "sku": "", "status": 5, "type": "PLA", "weight": 1000, **more}


def ace(*slots, box=0):
    return {"id": box, "auto_feed": 1, "loaded_slot": -1, "slots": list(slots), "drying_status": {"status": 0, "target_temp": 0}}


def report(action, data, state="success"):
    return {"type": "multiColorBox", "action": action, "state": state, "code": 200, "data": data}


class CloudLiveTest(unittest.TestCase):
    def session(self, boxes, connected=True):
        client = AnycubicCloudClient(token="t")
        detail = {"info": {"id": 7, "key": "k", "machine_type": 20025, "device_status": 1, "parameter": {"curr_nozzle_temp": 25}},
                  "multi_color_box": boxes}
        client.get_printer_detail = mock.Mock(return_value=detail)
        client.request_box_report = mock.Mock()
        seen = []
        sess = AnycubicCloudSession(client, 7, on_telemetry_cb=seen.append)
        sess.refresh_async = mock.Mock()
        sess._live = mock.Mock(connected=connected)
        self.addCleanup(sess.stop)
        sess.poll_once()
        return sess, client, seen

    def test_live_tag_replaces_the_old_copy_of_the_cloud(self):
        sess, _, seen = self.session([ace(slot(0))])
        tag = slot(0, sku="AHPLLB-103", edit_status=0, color=[1, 2, 3])
        sess._on_live_report("multiColorBox", report("getInfo", {"multi_color_box": [ace(tag)]}))
        self.assertEqual((seen[-1]["filaments"][0]["sku"], seen[-1]["filaments"][0]["color"]), ("AHPLLB-103", "#010203"))
        self.assertEqual(sess.poll_once()["filaments"][0]["sku"], "AHPLLB-103")  # the next REST answer is still old
        sess._live.connected = False
        self.assertEqual(sess.poll_once()["filaments"][0]["sku"], "")

    def test_partial_reports_keep_the_rest(self):
        sess, _, seen = self.session([ace(slot(0), slot(1, type="PETG"))])
        sess._on_live_report("multiColorBox", report("autoUpdateDryStatus", {"multi_color_box": [
            {"id": 0, "drying_status": {"status": 1, "target_temp": 45}}]}))
        self.assertEqual([f["type"] for f in seen[-1]["filaments"]], ["PLA", "PETG"])
        self.assertEqual(seen[-1]["drying_status"][0]["target_temp"], 45)
        sess._on_live_report("multiColorBox", report("setInfo", {"multi_color_box": [{"id": 0, "slots": [{"index": 1, "type": "TPU"}]}]}))
        self.assertEqual([f["type"] for f in seen[-1]["filaments"]], ["PLA", "TPU"])
        sess._on_live_report("multiColorBox", report("autoUpdateInfo", {"id": 0, "loaded_slot": 1}))
        self.assertEqual([f["loaded"] for f in seen[-1]["filaments"]], [False, True])
        count = len(seen)
        sess._on_live_report("multiColorBox", report("getInfo", {"multi_color_box": []}, state="failed"))
        self.assertEqual(len(seen), count)

    def test_lan_partial_report_keeps_the_slots(self):
        lan = AnycubicLanSession("10.0.0.9")
        lan.apply_mqtt_report("multiColorBox", report("getInfo", {"multi_color_box": [ace(slot(0), slot(1))]}))
        lan.apply_mqtt_report("multiColorBox", report("autoUpdateDryStatus", {"multi_color_box": [{"id": 0, "drying_status": {"status": 1}}]}))
        self.assertEqual(len(lan.public_telemetry()["filaments"]), 2)
        lan.apply_mqtt_report("multiColorBox", report("getInfo", {"multi_color_box": []}))
        self.assertEqual(lan.public_telemetry()["filaments"], [])

    def test_temperature_is_live_and_other_reports_read_the_state_once(self):
        sess, _, seen = self.session([])
        sess._on_live_report("tempature", {"data": {"curr_nozzle_temp": 201, "target_nozzle_temp": 210}})
        self.assertEqual((seen[-1]["nozzle_temp"], seen[-1]["target_nozzle_temp"], seen[-1]["live"]), (201.0, 210.0, True))
        for _ in range(5):
            sess._on_live_report("print", {"data": {}})
        time.sleep(1.4)
        self.assertEqual(sess.refresh_async.call_count, 1)

    def test_printer_is_asked_for_its_slots_once_a_minute(self):
        sess, client, _ = self.session([ace(slot(0))])
        for _ in range(3):
            sess._ask_for_boxes()
        self.assertEqual(client.request_box_report.call_count, 1)
        sess._ask_for_boxes(force=True)
        self.assertEqual(client.request_box_report.call_count, 2)
        without, client, _ = self.session([])
        without._ask_for_boxes()
        client.request_box_report.assert_not_called()

    def test_only_a_read_tag_counts(self):
        for status, sku in ((0, "X"), ("0", "X"), (None, "X"), (1, ""), (2, "")):
            self.assertEqual(self.session([ace(slot(0, sku="X", edit_status=status))])[0].public_telemetry()["filaments"][0]["sku"], sku)
        holder = self.session([ace(slot(0, sku="X", edit_status=1), slot(1), box=-1)])[0]
        self.assertEqual(holder.public_telemetry()["filaments"][0]["sku"], "X")

    def test_slot_numbers_with_spool_holder_and_ace(self):
        boxes = [ace(slot(0, type="PETG"), slot(1), slot(2), box=-1), ace(slot(0, type="TPU"), slot(1), slot(2), slot(3))]
        snap = self.session(boxes)[0].public_telemetry()
        lan = AnycubicLanSession("10.0.0.9")
        lan.apply_mqtt_report("multiColorBox", report("getInfo", {"multi_color_box": boxes}))
        for filaments, push in ((snap["filaments"], cloud_telemetry_to_orca_push_status(snap)),
                                (lan.public_telemetry()["filaments"], lan.to_orca_push_status())):
            self.assertEqual([f["slot"] for f in filaments], [0, 1, 2, 4, 5, 6, 7])
            units = {u["id"]: [t["tray_type"] for t in u["tray"]] for u in push["print"]["ams"]["ams"]}
            self.assertEqual(units, {"0": ["PETG", "PLA", "PLA"], "1": ["TPU", "PLA", "PLA", "PLA"]})
            self.assertEqual(push["print"]["ams"]["tray_exist_bits"], "f7")
        params = mock.Mock(ams_mapping="[4]", ams_mapping2='[{"ams_id": 1, "slot_id": 0}]', ams_mapping_info="[]")
        mapping = build_anycubic_ams_mapping_from_params(params, snap["filaments"])
        self.assertEqual([(m["ams_index"], m["material_type"]) for m in mapping], [(4, "TPU")])
        agent = AnycubicPrinterAgent()
        with mock.patch.object(agent, "get_active_telemetry", return_value=snap):
            self.assertEqual([agent._slot_of_tray(t) for t in (1, 4, 7)], [(-1, 1), (0, 0), (0, 3)])

    def test_single_holder_slot_next_to_an_ace_does_not_hide_ace_slots(self):
        snap = self.session([ace(slot(0, type="PETG"), box=-1), ace(slot(0), slot(1))])[0].public_telemetry()
        self.assertEqual([(f["slot"], f["type"]) for f in snap["filaments"]], [(0, "PLA"), (1, "PLA")])

    def _link(self, listen):
        logs = []
        link = cloud_live.CloudLiveLink("t", lambda: "a@b.c", "1", "k", lambda *a: None, lambda c: None, logs.append)
        link._stop = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock())
        with mock.patch.object(link, "_listen", side_effect=lambda email, kind: listen(link, kind)) as calls:
            link._run()
        return [c.args[1] for c in calls.call_args_list], logs

    def test_starting_the_plugin_loads_no_new_module(self):
        # OrcaSlicer asks for an unexplained permission when a module is first compiled after the plugin was loaded.
        code = (
            "import sys; sys.modules['orca'] = None\n"
            "from anycubic_orca_plugin.printer_agent import AnycubicPrinterAgent\n"
            "agent = AnycubicPrinterAgent(); agent._snapshot_server.port = 0; before = set(sys.modules)\n"
            "agent.on_load(); print(agent._snapshot_server.bound_port > 0, sorted(set(sys.modules) - before))\n"
        )
        root = pathlib.Path(__file__).resolve().parents[1]
        out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip().splitlines()[-1:], ["True []"], out.stderr)

    def test_discovery_does_not_ask_the_cloud_after_the_session_ended(self):
        agent = AnycubicPrinterAgent()
        agent._cached_cloud_printers = []
        client = mock.Mock(expired=False)

        def refuse():
            client.expired = True
            raise AnycubicCloudError("expired")

        client.list_printers.side_effect = refuse
        waits = iter([False, False, True])
        agent._discovery_stop = mock.Mock()
        agent._discovery_stop.is_set.side_effect = lambda: next(waits)
        with mock.patch("anycubic_orca_plugin.printer_agent.discover_printers_ssdp", return_value=[]), \
                mock.patch.object(agent, "get_cloud_client", return_value=client):
            agent._discovery_worker()
        self.assertEqual(client.list_printers.call_count, 1)

    def test_refused_sign_in_is_not_repeated(self):
        kinds, logs = self._link(lambda link, kind: setattr(link, "_refused", True))
        self.assertEqual(kinds, list(cloud_live.LOGIN_KINDS))
        self.assertIn("until the next sign-in", logs[-1])

    def test_blocked_permission_is_not_repeated(self):
        def blocked(link, kind):
            raise PermissionError("no")
        self.assertEqual(len(self._link(blocked)[0]), 1)

    def test_broker_tls_supports_libressl_without_seclevel(self):
        ctx = cloud_live.broker_tls()
        self.assertEqual(ctx.verify_mode, cloud_live.ssl.CERT_REQUIRED)
        fake_ctx = mock.create_autospec(ctx, instance=True)
        ciphers_tried = []

        def set_ciphers(ciphers: str) -> None:
            ciphers_tried.append(ciphers)
            if "@SECLEVEL" in ciphers:
                raise cloud_live.ssl.SSLError("No cipher can be selected.")

        fake_ctx.set_ciphers.side_effect = set_ciphers
        with mock.patch.object(cloud_live.ssl, "SSLContext", return_value=fake_ctx):
            cloud_live.broker_tls()
        self.assertEqual(ciphers_tried, ["ALL:@SECLEVEL=0", "ALL"])

    def test_new_file_is_tried_again_but_other_errors_are_not(self):
        client = AnycubicCloudClient(token="t")
        with mock.patch.object(client, "upload_bytes", return_value={"file_id": 5}), mock.patch.object(cloud.time, "sleep"):
            with mock.patch.object(client, "start_print", side_effect=[AnycubicCloudError("No file found"), {"ok": 1}]) as start:
                self.assertEqual(client.upload_and_print_bytes(7, "a.gcode", b"x")["print_result"], {"ok": 1})
                self.assertEqual(start.call_count, 2)
            with mock.patch.object(client, "start_print", side_effect=AnycubicCloudError("Printer is busy")) as start:
                with self.assertRaises(AnycubicCloudError):
                    client.upload_and_print_bytes(7, "a.gcode", b"x")
                self.assertEqual(start.call_count, 1)


if __name__ == "__main__":
    unittest.main()
