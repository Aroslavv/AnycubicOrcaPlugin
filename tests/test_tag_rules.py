#!/usr/bin/env python3
"""Assignment of OrcaSlicer filaments to ACE slots by tag SKU, material and color."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.modules.setdefault("orca", None)

from anycubic_orca_plugin import tag_rules
from anycubic_orca_plugin.cloud import cloud_telemetry_to_orca_push_status, normalize_cloud_telemetry
from anycubic_orca_plugin.printer_agent import AnycubicPrinterAgent
from anycubic_orca_plugin.protocol import AnycubicLanSession


def rule(sku="", material="", color="", profile="Mine", fid="P1234567", kind="PLA"):
    return {"sku": sku, "material": material, "color": color, "profile": profile, "filament_id": fid, "filament_type": kind}


BOX = {"multi_color_box": [{"id": 0, "loaded_slot": -1, "slots": [
    {"index": 0, "sku": "AHPLLB-103", "type": "PLA", "color": [208, 32, 32], "status": 5},
    {"index": 1, "sku": "ahpllb-103", "type": "PLA", "color": [0, 0, 0], "status": 5},
    {"index": 2, "sku": "", "type": "PETG", "color": [0, 0, 0], "status": 5},
    {"index": 3, "type": "PLA", "color": [0, 0, 0], "status": 5},
]}]}


class TagRulesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(tag_rules.set_rules, [])
        tag_rules.set_rules([])

    def _ids(self, push):
        return [(t["tray_type"], t["tray_info_idx"]) for t in push["print"]["ams"]["ams"][0]["tray"]]

    def _cloud(self):
        return normalize_cloud_telemetry(7, {"info": {"id": 7, "device_status": 1}, **BOX})

    def _lan(self):
        lan = AnycubicLanSession("10.0.0.9")
        lan.apply_mqtt_report("multiColorBox", {"action": "getInfo", "data": BOX})
        return lan

    def test_most_specific_rule_wins(self):
        tag_rules.set_rules([
            rule(sku="AHPLLB-103", color="#D02020", fid="RED"), rule(sku="ahpllb-103", fid="SKU"),
            rule(material="petg", fid="MAT", kind="PETG"), rule(material="PLA", color="#D02020", fid="LOW"),
        ])
        expected = [("PLA", "RED"), ("PLA", "SKU"), ("PETG", "MAT"), ("PLA", "OFDSrzZ8")]
        self.assertEqual(self._ids(cloud_telemetry_to_orca_push_status(self._cloud())), expected)
        self.assertEqual(self._ids(self._lan().to_orca_push_status()), expected)

    def test_without_rules_material_decides(self):
        expected = [("PLA", "OFDSrzZ8")] * 2 + [("PETG", "OFYPdQJh"), ("PLA", "OFDSrzZ8")]
        self.assertEqual(self._ids(cloud_telemetry_to_orca_push_status(self._cloud())), expected)
        self.assertEqual(self._ids(self._lan().to_orca_push_status()), expected)

    def test_telemetry_has_sku_and_raw_report(self):
        for slots in (self._cloud()["filaments"], self._lan().public_telemetry()["filaments"]):
            self.assertEqual([s["sku"] for s in slots], ["AHPLLB-103", "ahpllb-103", "", ""])
            self.assertEqual(slots[0]["raw"], BOX["multi_color_box"][0]["slots"][0])

    def test_invalid_rules_are_dropped(self):
        for raw in (None, "x", {}, [None, 1, {}, rule(), rule(sku="A", fid=""), rule(sku="A", kind="")]):
            self.assertEqual(tag_rules.set_rules(raw), [])
        self.assertEqual([r["color"] for r in tag_rules.set_rules([rule(sku="A", color="red"), rule(sku="B", color="aabbccff")])],
                         ["", "#AABBCC"])

    def test_rules_are_saved_and_survive_sign_out(self):
        agent = AnycubicPrinterAgent()
        store = {"cfg": json.dumps({"cloud_region": "cn"})}
        with mock.patch.object(agent, "get_config", lambda: store["cfg"], create=True), \
                mock.patch.object(agent, "save_config", lambda c: bool(store.update(cfg=c)) or True, create=True):
            agent.save_tag_rule(rule(sku="A"))
            first = agent.save_tag_rule(rule(sku="B"))[1]
            self.assertEqual([r["sku"] for r in agent.save_tag_rule(rule(sku="C"), replaces=first)], ["A", "C"])
            with self.assertRaises(ValueError):
                agent.save_tag_rule(rule())
            agent.logout_cloud()
            tag_rules.set_rules([])
            agent._load_cloud_from_config()
            self.assertEqual([r["sku"] for r in tag_rules.get_rules()], ["A", "C"])
            agent.delete_tag_rule(rule(sku="A"))
            self.assertEqual([r["sku"] for r in json.loads(store["cfg"])["tag_rules"]], ["C"])

    def test_filament_list_has_only_what_orca_can_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)

            def write(path, **data):
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(json.dumps(data), encoding="utf-8")
                return str(file)

            write("system/OrcaFilamentLibrary/filament/base/L @base.json", filament_id="OFlib")
            write("system/Anycubic/filament/sub/A @K1.json", inherits="L @base")
            own = write("user/default/filament/base/Own.json", filament_id="Pown", inherits="")
            derived = write("user/default/filament/Derived.json", inherits="A @K1")

            def preset(name, file, system, inherits="", compatible=True):
                values = {"inherits": inherits, "filament_type": "PLA"}
                return types.SimpleNamespace(name=name, file=file, is_default=False, is_system=system, is_compatible=compatible,
                                             is_user=lambda: not system, config_value=values.get)

            # OrcaSlicer reports the file without its subfolder
            system_file = str(root / "system/Anycubic/filament/A @K1.json")
            presets = [preset("A @K1", system_file, True, "L @base"), preset("Own", own, False),
                       preset("Derived", derived, False, "A @K1"), preset("Other @K2", system_file, True, compatible=False)]
            filaments = types.SimpleNamespace(size=lambda: len(presets), preset=presets.__getitem__)
            orca = types.SimpleNamespace(host=types.SimpleNamespace(preset_bundle=lambda: types.SimpleNamespace(filaments=filaments)))
            with mock.patch.dict(sys.modules, {"orca": orca}):
                found = tag_rules.list_filaments()
        self.assertEqual([(f["profile"], f["filament_id"]) for f in found], [("A", "OFlib"), ("Own", "Pown")])


if __name__ == "__main__":
    unittest.main()
