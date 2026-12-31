#!/usr/bin/env python3
"""Comprehensive verification suite for AnycubicOrcaPlugin (.whl, mock Orca 2.5 runtime, protocol, profiles)."""

from __future__ import annotations

import base64
import hashlib
import importlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
WHEEL_PATH = ROOT / "dist" / "anycubic_orca_plugin-2.4.91-py3-none-any.whl"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from unittest import mock

# Debian and Ubuntu desktops install the GNOME screen reader as a Python module that is also called "orca".
# None makes "import orca" fail, so the plugin is tested the same way everywhere.
sys.modules["orca"] = None

from anycubic_orca_plugin.cloud import (
    AnycubicCloudClient,
    AnycubicCloudError,
    build_oauth_login_url,
    cloud_telemetry_to_orca_push_status,
    extract_cloud_file_id,
    extract_oauth_code,
    normalize_cloud_telemetry,
)
from anycubic_orca_plugin.cloud_login_script import AnycubicCloudLoginScript
from anycubic_orca_plugin.printer_agent import AnycubicPrinterAgent, build_anycubic_ams_mapping_from_params
from anycubic_orca_plugin.printer_assets import AnycubicPrinterAssets
from anycubic_orca_plugin.protocol import MODEL_ADDRESSES, AnycubicLanSession, map_model_id_to_orca
from anycubic_orca_plugin.workbench_page import AnycubicWorkbenchPage


def _build_mock_orca_module():
    """Build a mock `orca` module matching PythonPluginBridge.cpp / PluginCapability bindings."""
    orca_mod = types.ModuleType("orca")
    captured = {"plugin_cls": None, "capabilities": [], "permissions": None, "operations": []}

    class _Base:
        pass

    class _CapBase:
        def __init__(self):
            self._cfg = "{}"

        def get_config(self):
            return self._cfg

        def save_config(self, s):
            json.loads(s)
            self._cfg = s
            return True

    def _plugin(cls):
        assert issubclass(cls, _Base), "@orca.plugin must decorate orca.base subclass"
        assert captured["plugin_cls"] is None, "only one @orca.plugin allowed"
        captured["plugin_cls"] = cls
        return cls

    def _register_capability(cls):
        assert issubclass(cls, _CapBase), "capability must derive from capability base"
        captured["capabilities"].append(cls)

    def _request_permissions(**kwargs):
        captured["permissions"] = kwargs

    def _register_operation(name, description, schema=None, handler=None, changes=True):
        assert callable(handler)
        captured["operations"].append({"name": name, "description": description, "schema": schema, "handler": handler, "changes": changes})

    orca_mod.base = _Base
    orca_mod.plugin = _plugin
    orca_mod.register_capability = _register_capability
    orca_mod.request_permissions = _request_permissions
    orca_mod.register_operation = _register_operation

    pa_mod = types.ModuleType("orca.printer_agent")
    pa_mod.FilamentSyncMode = type("FilamentSyncMode", (), {"None_": 0, "Subscription": 1, "Pull": 2})
    pa_mod.CameraStreamMode = type("CameraStreamMode", (), {"None_": 0, "HTTP": 1, "HTTPS": 2, "HTTP_SNAPSHOT": 3, "RTSP": 4})

    class _AgentInfo:
        def __init__(self, id="", name="", version="", description=""):
            self.id, self.name, self.version, self.description = id, name, version, description

    pa_mod.AgentInfo = _AgentInfo
    pa_mod.PrinterAgentBase = type("PrinterAgentBase", (_CapBase,), {})

    pages_mod = types.ModuleType("orca.pages")

    class _PagesBase(_CapBase):
        def __init__(self):
            super().__init__()
            self._posted = []

        def post_message(self, data):
            self._posted.append(data)

    pages_mod.PagesPluginCapabilityBase = _PagesBase

    rpa_mod = types.ModuleType("orca.resource_printer_asset")
    rpa_mod.ResourcePrinterAssetPluginCapabilityBase = type("ResourcePrinterAssetPluginCapabilityBase", (_CapBase,), {})

    script_mod = types.ModuleType("orca.script")
    script_mod.ScriptPluginCapabilityBase = type("ScriptPluginCapabilityBase", (_CapBase,), {})

    orca_mod.printer_agent = pa_mod
    orca_mod.pages = pages_mod
    orca_mod.resource_printer_asset = rpa_mod
    orca_mod.script = script_mod

    return orca_mod, pa_mod, pages_mod, rpa_mod, script_mod, captured


class TestWheelFormatMatchesPluginFsUtils(unittest.TestCase):
    def test_wheel_structure_and_sha256_records(self):
        self.assertTrue(WHEEL_PATH.is_file(), f"Wheel not found: {WHEEL_PATH}")
        with zipfile.ZipFile(WHEEL_PATH, "r") as zf:
            names = zf.namelist()
            dist_infos = sorted({n.split("/")[0] for n in names if ".dist-info/" in n})
            self.assertEqual(len(dist_infos), 1, "Wheel must have exactly one .dist-info directory")
            di = dist_infos[0]

            meta = zf.read(f"{di}/METADATA").decode("utf-8")
            self.assertIn("Name: anycubic-orca-plugin", meta)
            self.assertIn("Version: 2.4.91", meta)

            wheel = zf.read(f"{di}/WHEEL").decode("utf-8")
            self.assertIn("Wheel-Version: 1.0", wheel)
            self.assertIn("Tag: py3-none-any", wheel)

            top_level = zf.read(f"{di}/top_level.txt").decode("utf-8").strip()
            self.assertEqual(top_level, "anycubic_orca_plugin")

            record_lines = [ln for ln in zf.read(f"{di}/RECORD").decode("utf-8").splitlines() if ln.strip()]
            self.assertGreater(len(record_lines), 10)
            for ln in record_lines:
                rel, digest, size = ln.split(",")
                if rel.endswith("/RECORD"):
                    continue
                data = zf.read(rel)
                self.assertEqual(int(size), len(data))
                expected = "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
                self.assertEqual(digest, expected)


class TestMockOrcaPluginLifecycle(unittest.TestCase):
    def test_load_extracted_wheel_into_mock_orca_runtime(self):
        orca_mod, pa_mod, pages_mod, rpa_mod, script_mod, captured = _build_mock_orca_module()
        with tempfile.TemporaryDirectory() as td:
            with zipfile.ZipFile(WHEEL_PATH, "r") as zf:
                zf.extractall(td)

            saved_modules = {k: sys.modules[k] for k in list(sys.modules) if k == "orca" or k.startswith("orca.") or k.startswith("anycubic_orca_plugin")}
            for k in list(saved_modules):
                sys.modules.pop(k, None)

            sys.modules["orca"] = orca_mod
            sys.modules["orca.printer_agent"] = pa_mod
            sys.modules["orca.pages"] = pages_mod
            sys.modules["orca.resource_printer_asset"] = rpa_mod
            sys.modules["orca.script"] = script_mod
            sys.path.insert(0, td)
            try:
                mod = importlib.import_module("anycubic_orca_plugin")
                self.assertIsNotNone(captured["plugin_cls"])
                pkg_instance = captured["plugin_cls"]()
                pkg_instance.register_capabilities()

                self.assertEqual(len(captured["capabilities"]), 4)
                self.assertTrue(captured["permissions"]["threading"])
                self.assertIn("239.255.255.250:1900", captured["permissions"]["network_socket"])
                self.assertIn("https://uc.makeronline.com", captured["permissions"]["network"])
                self.assertEqual({op["name"] for op in captured["operations"]}, {"discover_printers", "get_status", "set_ace_drying"})

                # Instantiate all 4 capabilities just like PluginLoader does
                instances = [cls() for cls in captured["capabilities"]]
                for inst in instances:
                    name = inst.get_name()
                    self.assertTrue(name and ";" not in name)

                agent, page, login_script, assets = instances
                agent._snapshot_server.preferred_port = 0
                agent.on_load()
                page.on_load()
                self.assertEqual(agent.get_agent_info().id, "anycubic")
                self.assertEqual(login_script.get_name(), "Anycubic Cloud Login")
                ui_html = page.get_ui()
                if "/workbench.html" in ui_html:
                    import re as _re, urllib.request as _urlreq
                    m_wb = _re.search(r"http://127\.0\.0\.1:\d+/workbench\.html", ui_html)
                    self.assertIsNotNone(m_wb)
                    with _urlreq.urlopen(m_wb.group(0), timeout=3.0) as _r:
                        ui_html = _r.read().decode("utf-8")
                self.assertIn("window.orca.postMessage", ui_html)
                self.assertIn("html.ac-wb", ui_html)
                self.assertIn("camStage" if False else "cam-stage", ui_html)
                asset_dir = pathlib.Path(assets.get_asset_dir())
                self.assertTrue(asset_dir.is_dir())
                files = [p for p in asset_dir.iterdir() if p.is_file()]
                self.assertGreaterEqual(len(files), 10)
                self.assertLessEqual(len(files), 16)
                for f in files:
                    self.assertIn(f.suffix.lower(), (".stl", ".svg", ".png"))

                page.on_unload()
                agent.on_unload()
            finally:
                sys.path.remove(td)
                for k in list(sys.modules):
                    if k == "orca" or k.startswith("orca.") or k.startswith("anycubic_orca_plugin"):
                        sys.modules.pop(k, None)
                sys.modules.update(saved_modules)

    def test_load_extracted_wheel_into_orca_253_runtime_without_printer_asset_or_operations(self):
        orca_mod, pa_mod, pages_mod, _rpa_mod, script_mod, captured = _build_mock_orca_module()
        delattr(orca_mod, "resource_printer_asset")
        delattr(orca_mod, "register_operation")
        with tempfile.TemporaryDirectory() as td:
            with zipfile.ZipFile(WHEEL_PATH, "r") as zf:
                zf.extractall(td)

            saved_modules = {k: sys.modules[k] for k in list(sys.modules) if k == "orca" or k.startswith("orca.") or k.startswith("anycubic_orca_plugin")}
            for k in list(saved_modules):
                sys.modules.pop(k, None)

            sys.modules["orca"] = orca_mod
            sys.modules["orca.printer_agent"] = pa_mod
            sys.modules["orca.pages"] = pages_mod
            sys.modules["orca.script"] = script_mod
            sys.path.insert(0, td)
            try:
                importlib.import_module("anycubic_orca_plugin")
                self.assertIsNotNone(captured["plugin_cls"])
                pkg_instance = captured["plugin_cls"]()
                pkg_instance.register_capabilities()

                self.assertEqual(len(captured["capabilities"]), 3)
                self.assertEqual(len(captured["operations"]), 0)
                instances = [cls() for cls in captured["capabilities"]]
                self.assertEqual([i.get_name() for i in instances], ["Anycubic Printer Agent", "Anycubic Workbench", "Anycubic Cloud Login"])
                instances[0].on_load()
                instances[1].on_load()
                instances[1].on_unload()
                instances[0].on_unload()
            finally:
                sys.path.remove(td)
                for k in list(sys.modules):
                    if k == "orca" or k.startswith("orca.") or k.startswith("anycubic_orca_plugin"):
                        sys.modules.pop(k, None)
                sys.modules.update(saved_modules)


class TestProtocolAndAgentLogic(unittest.TestCase):
    def test_dual_ace_push_status_translation(self):
        session = AnycubicLanSession("192.168.1.50")
        session.apply_mqtt_report("info", {
            "code": 200,
            "data": {
                "temp": {"curr_nozzle_temp": 215.5, "target_nozzle_temp": 220, "curr_hotbed_temp": 60.0, "target_hotbed_temp": 60},
                "project": {"state": "printing", "progress": 42, "filename": "benchy.gcode", "curr_layer": 55, "total_layers": 130, "remain_time": 1200, "print_speed_mode": 3},
                "urls": {"rtspUrl": "http://192.168.1.50:18088/flv?t=secret", "fileUploadurl": "http://192.168.1.50:18910/gcode_upload?s=secret"},
            },
        })
        session.apply_mqtt_report("multiColorBox", {
            "code": 200,
            "data": {
                "max_box_num": 2,
                "multi_color_box": [
                    {
                        "id": 0,
                        "loaded_slot": 0,
                        "drying_status": {"status": 1, "target_temp": 45, "duration": 240, "remain_time": 200},
                        "slots": [{"index": i, "type": "PLA", "color": [255, 0, 0], "status": 6} for i in range(4)],
                    },
                    {
                        "id": 1,
                        "loaded_slot": -1,
                        "slots": [{"index": i, "type": "PETG", "color": [0, 255, 0], "status": 6} for i in range(4)],
                    },
                ],
            },
        })
        self.assertNotIn("upload_url", session.public_telemetry())
        self.assertEqual(len(session.public_telemetry()["filaments"]), 8)

        push = session.to_orca_push_status()["print"]
        self.assertEqual(push["gcode_state"], "RUNNING")
        self.assertEqual(push["mc_percent"], 42)
        self.assertEqual(push["nozzle_temper"], 215.5)
        self.assertEqual(push["spd_lvl"], 3)
        self.assertEqual(len(push["ams"]["ams"]), 2)
        self.assertEqual(len(push["ams"]["ams"][0]["tray"]), 4)
        self.assertEqual(len(push["ams"]["ams"][1]["tray"]), 4)

    def test_model_mapping_and_ams_params(self):
        self.assertEqual(map_model_id_to_orca("20028"), "anycubic-anycubic-kobra-4")
        self.assertEqual(map_model_id_to_orca("20029"), "anycubic-anycubic-kobra-s1-max")
        self.assertEqual(map_model_id_to_orca("20032"), "anycubic-anycubic-kobra-3-max-v2")
        self.assertEqual(map_model_id_to_orca("", "Anycubic Kobra S1 Max"), "anycubic-anycubic-kobra-s1-max")
        self.assertEqual(map_model_id_to_orca("", "Anycubic Kobra S1"), "anycubic-anycubic-kobra-s1")
        self.assertEqual(map_model_id_to_orca("20030"), "anycubic-anycubic-kobra-x")

        params = types.SimpleNamespace(
            ams_mapping_info=json.dumps([
                {"ams": 2, "sourceColor": "#ff0000", "targetColor": "#ff0000", "filamentType": "PLA"},
                {"ams": 5, "sourceColor": "#00ff00", "targetColor": "#00ff00", "filamentType": "PETG"},
            ]),
            ams_mapping="",
        )
        mapped = build_anycubic_ams_mapping_from_params(params, None)
        self.assertEqual(len(mapped), 2)
        self.assertEqual(mapped[0]["ams_index"], 2)
        self.assertEqual(mapped[1]["ams_index"], 5)

    @staticmethod
    def _run_installer(*args):
        ps1 = ROOT / "Install-AnycubicPlugin.ps1"
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-Force", *args],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
        )

    @unittest.skipUnless(sys.platform == "win32", "PowerShell installer")
    def test_powershell_enables_the_vendor_without_touching_other_printers(self):
        # At every start OrcaSlicer deletes the profiles of vendors that its settings do not list
        k1 = {"vendor": "Creality", "model": "Creality K1", "nozzle_diameter": "0.4"}
        app = {"use_printer_agents": False, "last_print_action": "export_gcode"}
        for before in (None, {"app": app, "models": []}, {"app": app, "models": [k1], "presets": {"machine": "Moja K1 ż"}}):
            with self.subTest(conf=before), tempfile.TemporaryDirectory() as tmp:
                td = str(pathlib.Path(tmp) / "OrcaSlicer")
                conf = pathlib.Path(td) / "OrcaSlicer.conf"
                conf.parent.mkdir()
                if before:
                    conf.write_text(json.dumps(before, indent=4, ensure_ascii=False), encoding="utf-8")
                res = self._run_installer("-OrcaDataDir", td)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                after = json.loads(conf.read_text(encoding="utf-8"))
                self.assertTrue(after["app"]["use_printer_agents"])
                models = (before or {}).get("models", [])
                self.assertEqual([m for m in after["models"] if m["vendor"] != "Anycubic"], models)
                self.assertEqual(len(after["models"]), len(models) + 1)
                res = self._run_installer("-Uninstall", "-OrcaDataDir", td)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                restored = json.loads(conf.read_text(encoding="utf-8"))
                self.assertEqual({k: v for k, v in restored.items() if v != []},
                                 {k: v for k, v in (before or {"app": app}).items() if v != []})

    @unittest.skipUnless(sys.platform == "win32", "PowerShell installer")
    def test_powershell_installer_and_uninstaller_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            fake_orca = pathlib.Path(td) / "OrcaSlicer"
            (fake_orca / "system" / "Anycubic").mkdir(parents=True)
            orig_json = fake_orca / "system" / "Anycubic.json"
            orig_json.write_text('{"version":"old"}', encoding="utf-8")
            orig_marker = fake_orca / "system" / "Anycubic" / "original.txt"
            orig_marker.write_text("stock", encoding="utf-8")
            conf = fake_orca / "OrcaSlicer.conf"
            orig_conf = '{\n    "app": {\n        "use_printer_agents": false,\n        "last_print_action": "export_gcode"\n    },\n    "models": [\n        {\n            "vendor": "Anycubic"\n        }\n    ]\n}\n'
            conf.write_text(orig_conf, encoding="utf-8")
            # Leftover of an older plugin version must be replaced, not duplicated
            old_dir = fake_orca / "orca_plugins" / "anycubic_orca_plugin-2.0.7-py3-none-any.whl"
            old_dir.mkdir(parents=True)
            (old_dir / ".install_state.json").write_text(json.dumps({"permissions": {"threading": True}}), encoding="utf-8")

            cache = fake_orca / "system" / "Anycubic.opc"
            cache.write_text("stock cache", encoding="utf-8")

            # Install twice: the second run must not overwrite the first backup
            for _ in range(2):
                r1 = self._run_installer("-OrcaDataDir", str(fake_orca))
                self.assertEqual(r1.returncode, 0, f"Install failed: {r1.stdout}\n{r1.stderr}")

            self.assertFalse(cache.exists())
            cache.write_text("rebuilt by OrcaSlicer from the plugin profiles", encoding="utf-8")
            plug_dir = fake_orca / "orca_plugins" / WHEEL_PATH.name
            self.assertTrue((plug_dir / WHEEL_PATH.name).is_file())
            self.assertFalse(old_dir.exists())
            state = json.loads((plug_dir / ".install_state.json").read_text(encoding="utf-8"))
            self.assertTrue(state["enabled"])
            self.assertEqual(state["plugin_name"], "anycubic-orca-plugin")
            self.assertTrue(state["permissions"]["threading"])
            self.assertIn('"use_printer_agents": true', conf.read_text(encoding="utf-8"))

            # Verify Kobra 4 profile uses printer_agent='anycubic' and stock-safe host_type
            k4 = json.loads((fake_orca / "system" / "Anycubic" / "machine" / "Anycubic Kobra 4 0.4 nozzle.json").read_text(encoding="utf-8"))
            self.assertEqual(k4["printer_agent"], "anycubic")
            self.assertEqual(k4["host_type"], "octoprint")
            self.assertFalse(orig_marker.exists())

            # Uninstall and verify cleanup + backup restore
            r2 = self._run_installer("-Uninstall", "-OrcaDataDir", str(fake_orca))
            self.assertEqual(r2.returncode, 0, f"Uninstall failed: {r2.stdout}\n{r2.stderr}")
            self.assertFalse(plug_dir.exists())
            self.assertEqual(orig_json.read_text(encoding="utf-8"), '{"version":"old"}')
            self.assertEqual(orig_marker.read_text(encoding="utf-8"), "stock")
            self.assertFalse((fake_orca / "system" / "Anycubic" / "machine").exists())
            self.assertEqual(conf.read_text(encoding="utf-8"), orig_conf)
            self.assertFalse((fake_orca / "anycubic_plugin_backup").exists())

    @unittest.skipUnless(sys.platform == "win32", "PowerShell installer")
    def test_full_backup_and_restore(self):
        def tree(folder):
            return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

        with tempfile.TemporaryDirectory() as td:
            orca = pathlib.Path(td) / "Orca Ż"
            backups = pathlib.Path(td) / "Orca Ż_anycubic_backup"
            args = ("-OrcaDataDir", str(orca))
            self.assertEqual(self._run_installer("-RestoreBackup", *args).returncode, 1)  # nothing to restore
            for rel, text in {"OrcaSlicer.conf": '{"app": {"use_printer_agents": false}}',
                              "user/default/filament/Mój PETG.json": "{}", "system/Anycubic.json": "{}",
                              "user/default/log/keep.txt": "x"}.items():
                (orca / rel).parent.mkdir(parents=True, exist_ok=True)
                (orca / rel).write_text(text, encoding="utf-8")
            before = tree(orca)
            (orca / "log").mkdir()
            (orca / "log" / "debug.log").write_text("log")

            for _ in range(3):  # one install, two updates
                res = self._run_installer(*args)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual([p.name.split("_")[0] for p in sorted(backups.iterdir())], ["before-install", "before-update"])
            (orca / "user/default/filament/Mój PETG.json").write_text("changed")
            changed = tree(orca)

            res = self._run_installer("-RestoreBackup", *args)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(tree(orca), before)
            self.assertEqual(tree(next(backups.glob("before-restore_*"))), changed)

            # A failed backup must stop the installation before anything changes
            shutil.rmtree(backups)
            backups.write_text("not a folder")
            self.assertEqual(self._run_installer(*args).returncode, 1)
            self.assertEqual(tree(orca), before)
            self.assertEqual(self._run_installer("-SkipBackup", *args).returncode, 0)

    @unittest.skipUnless(sys.platform == "win32", "PowerShell installer")
    def test_filament_choice_is_remembered(self):
        with tempfile.TemporaryDirectory() as td:
            orca = pathlib.Path(td) / "OrcaSlicer"
            system = orca / "system" / "Anycubic"
            name = "Generic PETG @Anycubic.json"
            for extra, folder in (([], "profiles/Anycubic/filament"), (["-Filaments", "Orca"], "filaments_orca"),
                                  ([], "filaments_orca"), (["-Filaments", "Anycubic"], "profiles/Anycubic/filament")):
                res = self._run_installer("-OrcaDataDir", str(orca), "-SkipBackup", *extra)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual((system / "filament" / name).read_bytes(), (ROOT / folder / name).read_bytes())
                s1 = json.loads((system / "machine" / "Anycubic Kobra S1 0.4 nozzle.json").read_text(encoding="utf-8"))
                self.assertEqual((s1["printer_agent"], s1["support_multi_bed_types"]), ("anycubic", "1"))
            res = self._run_installer("-Uninstall", "-OrcaDataDir", str(orca))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertFalse((orca / "anycubic_plugin_backup").exists())

    @unittest.skipUnless(sys.platform == "win32", "PowerShell installer")
    def test_installer_can_reset_settings(self):
        def saved(version):
            return {"plugin_key": f"anycubic_orca_plugin-{version}-py3-none-any", "plugin_version": version,
                    "capability": "Agent", "cap_config": {"cloud_token": "t"}}

        other = {"plugin_key": "some_other_plugin-1.0", "cap_config": {}}
        current = WHEEL_PATH.name.split("-")[1]
        with tempfile.TemporaryDirectory() as td:
            pkg = pathlib.Path(td) / "pkg"
            (pkg / "dist").mkdir(parents=True)
            for rel in (f"dist/{WHEEL_PATH.name}", "anycubic_oauth_bridge.py"):
                (pkg / rel).write_bytes((ROOT / rel).read_bytes())
            script = (ROOT / "Install-AnycubicPlugin.ps1").read_text(encoding="utf-8")
            line = '$ResetSettingsOlderThan = ""'
            self.assertEqual(script.count(line), 1)
            cases = [  # (limit set in the release, extra arguments, version that saved the settings, settings kept)
                ("2.0.10", [], "2.0.9", False),
                ("2.0.10", [], "2.0.10", True),
                ("2.0.10", [], "2.0.11", True),
                ("", ["-ResetSettings"], "2.0.11", False),
                ("", ["-ResetSettings"], current, False),
            ]
            for i, (limit, extra, version, kept) in enumerate(cases):
                with self.subTest(limit=limit, extra=extra, version=version):
                    ps1 = pkg / "install.ps1"
                    ps1.write_text(script.replace(line, f'$ResetSettingsOlderThan = "{limit}"'), encoding="utf-8")
                    cfg = pathlib.Path(td) / f"orca{i}" / "orca_plugins" / "config.json"
                    cfg.parent.mkdir(parents=True)
                    cfg.write_text(json.dumps({"config": [saved(version), other]}), encoding="utf-8")
                    res = subprocess.run(
                        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-Force",
                         "-SkipProfiles", "-OrcaDataDir", str(cfg.parent.parent), *extra],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    after = json.loads(cfg.read_text(encoding="utf-8"))["config"]
                    self.assertIn(other, after)
                    self.assertEqual(len(after), 2 if kept else 1)

    def test_settings_of_another_version_are_safe_to_load(self):
        for saved, signed_in in (
            ({"cloud_token": "t"}, True),  # options added later are missing
            ({"cloud_token": "t", "removed_option": [1], "cloud_printer_id": "x", "cloud_region": None}, True),
            ([1], False),
            (None, False),
        ):
            agent = AnycubicPrinterAgent()
            with self.subTest(saved=saved), mock.patch.object(agent, "get_config", return_value=json.dumps(saved)):
                agent._load_cloud_from_config()
                self.assertEqual(agent.get_cloud_state()["configured"], signed_in)
                self.assertEqual(agent.get_cloud_state()["region"], "en")
                self.assertEqual(agent.get_print_defaults(), {"vibration_compensation": False, "ai_detect": False})

    @unittest.skipUnless(sys.platform == "win32", "PowerShell installer")
    def test_update_keeps_cloud_sign_in(self):
        new_key = WHEEL_PATH.name[: -len(".whl")]

        def entry(version, token, prefix="anycubic_orca_plugin-"):
            return {"plugin_key": f"{prefix}{version}-py3-none-any", "plugin_version": version, "capability": "Agent",
                    "capability_type": "printer-connection", "cap_config": {"cloud_token": token, "name": "Ż <S1> & 'x'", "list": []}}

        other = entry("1.0", "other", prefix="some_other_plugin-")
        cases = [  # (installed version, stored entries, token expected afterwards)
            ("2.0.9", [entry("2.0.10", "newer"), other, entry("2.0.9", "installed")], "installed"),
            (None, [entry("2.0.8", "old"), entry("2.0.10", "newest"), other, entry("2.0.9", "mid")], "newest"),
            (new_key.split("-")[1], [entry(new_key.split("-")[1], "same"), other], "same"),
        ]
        for installed, entries, expected in cases:
            with self.subTest(installed=installed), tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td) / "OrcaSlicer"
                plugins = root / "orca_plugins"
                plugins.mkdir(parents=True)
                if installed:
                    (plugins / f"anycubic_orca_plugin-{installed}-py3-none-any.whl").mkdir()
                cfg = plugins / "config.json"
                cfg.write_text(json.dumps({"config": entries}, ensure_ascii=False), encoding="utf-8")
                res = self._run_installer("-OrcaDataDir", str(root), "-SkipProfiles")
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                after = json.loads(cfg.read_text(encoding="utf-8"))["config"]
                source = next(e for e in entries if e["cap_config"]["cloud_token"] == expected)
                want = {**source, "plugin_key": new_key}
                self.assertEqual(len(after), 2)
                self.assertIn(other, after)
                self.assertIn(want, after)

    @unittest.skipUnless(sys.platform == "win32", "Windows registry")
    def test_installer_registry_backup_restore_is_idempotent(self):
        import winreg

        test_root = r"Software\AnycubicOrcaPluginTest"
        reg_root = "HKEY_CURRENT_USER\\" + test_root
        classes = test_root + r"\Classes"

        def read_cmd(scheme):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, classes + "\\" + scheme + r"\shell\open\command") as k:
                    return winreg.QueryValueEx(k, "")[0]
            except FileNotFoundError:
                return None

        def delete_tree(path):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                    while True:
                        try:
                            sub = winreg.EnumKey(k, 0)
                        except OSError:
                            break
                        delete_tree(path + "\\" + sub)
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
            except FileNotFoundError:
                pass

        delete_tree(test_root)
        try:
            # acnext has a pre-existing handler; acnextcn does not exist at all
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + r"\acnext") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Original")
                winreg.SetValueEx(k, "EditFlags", 0, winreg.REG_DWORD, 2)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + r"\acnext\shell\open\command") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, '"C:\\Original\\App.exe" "%1"')

            with tempfile.TemporaryDirectory() as td:
                fake_orca = pathlib.Path(td) / "OrcaSlicer"
                plugins = fake_orca / "orca_plugins"
                plugins.mkdir(parents=True)
                (plugins / "config.json").write_text(json.dumps({"config": [
                    {"plugin_key": "anycubic_orca_plugin-2.0.7-py3-none-any", "capability": "Anycubic Printer Agent",
                     "cap_config": {"cloud_token": "secret"}},
                    {"plugin_key": "other_plugin-1.0", "capability": "Other", "cap_config": {"a": [1]}},
                ]}), encoding="utf-8")

                # The sign-in bridge runs with the Python of OrcaSlicer, found through its uninstall entry
                program = pathlib.Path(td) / "Orca Slicer program"
                pythonw = program / "python" / "pythonw.exe"
                pythonw.parent.mkdir(parents=True)
                pythonw.touch()
                uninstall = test_root + r"\Microsoft\Windows\CurrentVersion\Uninstall\OrcaSlicer"
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, uninstall) as k:
                    winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{program}\\Uninstall.exe"')

                for i in range(3):
                    if i == 1:  # as left by version 2.4.0 or older
                        for scheme in ("acnext", "acnextcn"):
                            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + "\\" + scheme + r"\shell\open\command") as k:
                                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"wscript.exe" "{plugins}\\anycubic_oauth_bridge.vbs" "%1"')
                        (plugins / "anycubic_oauth_bridge.vbs").touch()
                    r = self._run_installer("-OrcaDataDir", str(fake_orca), "-SkipProfiles", "-RegistryRoot", reg_root)
                    self.assertEqual(r.returncode, 0, f"Install failed: {r.stdout}\n{r.stderr}")
                    bridge = plugins / "anycubic_oauth_bridge.py"
                    self.assertTrue(bridge.is_file())
                    self.assertFalse((plugins / "anycubic_oauth_bridge.vbs").exists())
                    for scheme in ("acnext", "acnextcn"):
                        self.assertEqual(read_cmd(scheme), f'"{pythonw.resolve()}" -I "{bridge}" "%1"')

                r = self._run_installer("-OrcaDataDir", str(fake_orca), "-SkipProfiles", "-RegistryRoot", reg_root,
                                        "-OrcaProgramDir", td)
                self.assertEqual(r.returncode, 1)
                self.assertIn("pythonw.exe", r.stdout)

                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, test_root + r"\AnycubicOrcaPlugin") as k:
                    self.assertEqual(winreg.QueryValueEx(k, "PrevHandler_acnext")[0], '"C:\\Original\\App.exe" "%1"')
                    self.assertEqual(winreg.QueryValueEx(k, "State_acnextcn")[0], "absent")

                r = self._run_installer("-Uninstall", "-OrcaDataDir", str(fake_orca), "-SkipProfiles", "-RegistryRoot", reg_root)
                self.assertEqual(r.returncode, 0, f"Uninstall failed: {r.stdout}\n{r.stderr}")

                self.assertEqual(read_cmd("acnext"), '"C:\\Original\\App.exe" "%1"')
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, classes + r"\acnext") as k:
                    self.assertEqual(winreg.QueryValueEx(k, "")[0], "URL:Original")
                    self.assertEqual(winreg.QueryValueEx(k, "EditFlags")[0], 2)
                with self.assertRaises(FileNotFoundError):
                    winreg.OpenKey(winreg.HKEY_CURRENT_USER, classes + r"\acnextcn")
                with self.assertRaises(FileNotFoundError):
                    winreg.OpenKey(winreg.HKEY_CURRENT_USER, test_root + r"\AnycubicOrcaPlugin")

                cfg = json.loads((plugins / "config.json").read_text(encoding="utf-8-sig"))
                keys = [e["plugin_key"] for e in cfg["config"]]
                self.assertEqual(keys, ["other_plugin-1.0"])

                # Second uninstall is a harmless no-op
                r = self._run_installer("-Uninstall", "-OrcaDataDir", str(fake_orca), "-SkipProfiles", "-RegistryRoot", reg_root)
                self.assertEqual(r.returncode, 0, f"Uninstall #2 failed: {r.stdout}\n{r.stderr}")
                self.assertEqual(read_cmd("acnext"), '"C:\\Original\\App.exe" "%1"')
        finally:
            delete_tree(test_root)

    @unittest.skipUnless(sys.platform == "win32", "Windows registry")
    def test_windows_bridge_forwards_other_links(self):
        import winreg

        key = r"Software\AnycubicOrcaPluginBridgeTest"
        source = (ROOT / "anycubic_oauth_bridge.py").read_text(encoding="utf-8")
        self.assertEqual(source.count(r'r"Software\AnycubicOrcaPlugin"'), 1)
        with tempfile.TemporaryDirectory() as td:
            bridge = pathlib.Path(td) / "anycubic_oauth_bridge.py"
            bridge.write_text(source.replace(r'r"Software\AnycubicOrcaPlugin"', f'r"{key}"'), encoding="utf-8")
            out = pathlib.Path(td) / "out.json"
            helper = pathlib.Path(td) / "previous handler.py"
            helper.write_text("import json, os, sys\n"
                              f"open({str(out) + '.tmp'!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
                              f"os.replace({str(out) + '.tmp'!r}, {str(out)!r})\n", encoding="utf-8")
            try:
                for placeholder in (' "%1"', ""):
                    with self.subTest(placeholder=placeholder):
                        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
                            winreg.SetValueEx(k, "PrevHandler_acnext", 0, winreg.REG_SZ,
                                              f'"{sys.executable}" "{helper}"{placeholder}')
                        # A quote in the link must not add arguments; %PATH% must not be expanded
                        subprocess.run([sys.executable, "-I", str(bridge), 'acnext://open?a=%PATH%&b=" --x "'],
                                       check=True, timeout=20)
                        deadline = time.monotonic() + 15
                        while not out.exists() and time.monotonic() < deadline:
                            time.sleep(0.05)
                        self.assertEqual(json.loads(out.read_text()), ["acnext://open?a=%PATH%&b=%22 --x %22"])
                        out.unlink()
            finally:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)

    def test_cloud_list_does_not_show_a_switched_off_printer_as_online(self):
        from anycubic_orca_plugin.cloud import cloud_printer_online
        from anycubic_orca_plugin.workbench_page import WORKBENCH_HTML

        cases = [({"status": 1, "device_status": 2}, False), ({"status": 1, "device_status": 1}, True),
                 ({"online": True}, True), ({"online": False, "status": 1}, False), ({"status": 1}, True), ({}, False)]
        for printer, online in cases:
            with self.subTest(printer=printer):
                self.assertEqual(cloud_printer_online(printer), online)
        node = shutil.which("node")
        if not node:
            self.skipTest("the page script needs node")
        start = WORKBENCH_HTML.index("function cloudPrinterOnline(p)")
        source = WORKBENCH_HTML[start:WORKBENCH_HTML.index("// Only the label", start)]
        listed = {"id": 7, "status": 1, "device_status": 1}
        active = {"connection_mode": "cloud", "device_id": "7", "model_id": "20025"}
        page = [[{}, p, online] for p, online in cases] + [
            [{**active, "connected": False}, listed, False],  # the list is older than the telemetry
            [{**active, "connected": True}, {**listed, "device_status": 2}, True],
            [{**active, "connected": False, "last_error": "timeout"}, listed, True],
            [{**active, "device_id": "8", "connected": False}, listed, True],
        ]
        script = (f"let lastTelemetry; {source}; console.log(JSON.stringify({json.dumps(page)}"
                  ".map(([t, p]) => { lastTelemetry = t; return cloudPrinterOnline(p); })))")
        res = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(json.loads(res.stdout), [online for _, _, online in page])

    def test_printer_switched_on_later_is_reported_as_connected(self):
        from anycubic_orca_plugin.cloud import AnycubicCloudSession

        client, calls = mock.Mock(), []
        session = AnycubicCloudSession(client=client, printer_id=7, on_connect_cb=lambda ok, _id, _msg: calls.append(ok))
        for device_status in (2, 2, 1, 1):
            client.get_printer_detail.return_value = {"info": {"id": 7, "device_status": device_status}}
            session.poll_once()
        self.assertEqual(calls, [False, True])

    def test_workbench_tab_has_an_icon(self):
        # OrcaSlicer hides tab labels in a narrow window; a tab without an icon would be invisible
        self.assertTrue(AnycubicWorkbenchPage().get_icon())

    def test_no_manual_token_entry_in_ui(self):
        from anycubic_orca_plugin import cloud_login_script, workbench_page
        for html in (cloud_login_script.LOGIN_DIALOG_HTML, workbench_page.WORKBENCH_HTML):
            for needle in ("tokenInput", "cloudToken", "save_token", "cloud_configure",
                           "codeInput", "cloudOauthCode", "oauth_exchange", "Paste acnext://"):
                self.assertNotIn(needle, html)


class _FakeHttpResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestCloudUploadAndWorkbenchFlow(unittest.TestCase):
    def test_cloud_upload_and_print_bytes(self):
        self.assertEqual(extract_cloud_file_id({"id": 991}), 991)
        self.assertEqual(extract_cloud_file_id({"data": {"file_id": "abc"}}), "abc")

        calls = []

        def fake_urlopen(req, timeout=15.0):
            url = req.full_url
            method = req.get_method()
            body = req.data
            calls.append((method, url, body))
            if url.endswith("/v2/cloud_storage/lockStorageSpace"):
                return _FakeHttpResponse(json.dumps({
                    "code": 1,
                    "data": {"id": 55, "preSignUrl": "https://workbentch.s3.us-east-2.amazonaws.com/tmp/test.gcode"},
                }).encode("utf-8"))
            if "workbentch.s3.us-east-2.amazonaws.com" in url:
                self.assertEqual(method, "PUT")
                return _FakeHttpResponse(b"", status=200)
            if url.endswith("/v2/profile/newUploadFile"):
                return _FakeHttpResponse(json.dumps({"code": 1, "data": {"id": 7788}}).encode("utf-8"))
            if url.endswith("/v2/cloud_storage/unlockStorageSpace"):
                self.assertEqual(json.loads(body), {"id": 55, "is_delete_cos": 0})
                return _FakeHttpResponse(b'{"code": 1, "data": null}')
            if url.endswith("/v3/printer/sendFile"):
                payload = json.loads(body.decode("utf-8"))
                self.assertEqual(payload["printer_ids"], [12345])
                self.assertEqual(payload["is_start_print"], 1)
                self.assertEqual(payload["data"]["file_id"], 7788)
                self.assertEqual(payload["data"]["task_settings"]["auto_leveling"], 1)
                self.assertEqual(payload["data"]["task_settings"]["camera_timelapse"], 1)
                return _FakeHttpResponse(json.dumps({"code": 1, "data": {"task_id": 42}}).encode("utf-8"))
            raise AssertionError(f"Unexpected URL: {url}")

        client = AnycubicCloudClient(token="tok-123", region="en")
        progress_events = []
        with mock.patch("anycubic_orca_plugin.web.http_open", side_effect=fake_urlopen):
            res = client.upload_and_print_bytes(
                printer_id=12345,
                filename="benchy.gcode",
                content=b";G28\nG1 X10\n",
                task_settings={"auto_leveling": True, "timelapse": True},
                progress_cb=lambda pct, msg: progress_events.append((pct, msg)),
            )

        self.assertEqual(res["uploaded"]["file_id"], 7788)
        self.assertEqual(res["print_result"], {"task_id": 42})
        self.assertEqual(len(calls), 5)
        self.assertEqual(json.loads(calls[0][2])["is_temp_file"], 1)
        self.assertEqual(progress_events[-1][0], 100)

    def test_workbench_chunked_cloud_upload_and_selection(self):
        agent = AnycubicPrinterAgent()
        agent.on_load()
        page = AnycubicWorkbenchPage()
        page.on_load()
        try:
            agent.configure_cloud("my-secret-token", "en")
            page.on_message({"action": "cloud_select_printer", "printer_id": 4321, "printer_name": "Kobra 4 Cloud"})

            state = agent.get_cloud_state()
            self.assertTrue(state["configured"])
            self.assertEqual(state["printer_id"], 4321)
            self.assertEqual(state["printer_name"], "Kobra 4 Cloud")

            # Verify config persistence across reload
            saved_cfg = json.loads(agent.get_config())
            self.assertEqual(saved_cfg["cloud_printer_id"], 4321)

            raw_bytes = b";Anycubic Kobra 4 test gcode\n" * 20
            c0 = raw_bytes[:100]
            c1 = raw_bytes[100:]
            done_event = []

            def fake_upload_and_print(**kwargs):
                done_event.append(kwargs)
                if kwargs.get("progress_cb"):
                    kwargs["progress_cb"](50, "Uploading...")
                return {"uploaded": {"file_id": 9001}, "print_result": {"ok": True}}

            client = agent.get_cloud_client()
            with mock.patch.object(client, "upload_and_print_bytes", side_effect=fake_upload_and_print), \
                 mock.patch.object(agent, "print_filaments", return_value=[]):
                page.on_message({"action": "cloud_upload_begin", "upload_id": "u1", "filename": "cube.gcode", "size": len(raw_bytes), "total_chunks": 2})
                page.on_message({"action": "cloud_upload_chunk", "upload_id": "u1", "index": 0, "b64": base64.b64encode(c0).decode("ascii")})
                page.on_message({"action": "cloud_upload_chunk", "upload_id": "u1", "index": 1, "b64": base64.b64encode(c1).decode("ascii")})
                page.on_message({
                    "action": "cloud_upload_finish",
                    "upload_id": "u1",
                    "printer_id": 4321,
                    "start_after": True,
                    "task_settings": {"auto_leveling": True, "flow_calibration": True},
                })
                # Wait briefly for background thread to post completion message
                import time
                deadline = time.time() + 3.0
                while time.time() < deadline:
                    if any(isinstance(m, dict) and m.get("type") == "cloud_upload_progress" and m.get("done") for m in page._posted):
                        break
                    time.sleep(0.02)

            self.assertEqual(len(done_event), 1)
            self.assertEqual(done_event[0]["printer_id"], 4321)
            self.assertEqual(done_event[0]["filename"], "cube.gcode")
            self.assertEqual(done_event[0]["content"], raw_bytes)
            final_msgs = [m for m in page._posted if isinstance(m, dict) and m.get("type") == "cloud_upload_progress" and m.get("done")]
            self.assertEqual(len(final_msgs), 1)
            self.assertEqual(final_msgs[0]["pct"], 100)
            self.assertNotIn("error", final_msgs[0])
        finally:
            page.on_unload()
            agent.on_unload()

    def test_oauth_exchange_camera_video_topic_and_login_script(self):
        url_en = build_oauth_login_url("en", state="abc")
        self.assertIn("https://uc.makeronline.com/login/oauth/authorize", url_en)
        self.assertIn("redirect_uri=acnext://login", url_en)
        self.assertEqual(extract_oauth_code("acnext://login?code=CODE_987&state=abc"), "CODE_987")
        self.assertEqual(extract_oauth_code("acnext://login?code=CODE_987/"), "CODE_987")
        self.assertEqual(extract_oauth_code("CODE_RAW"), "CODE_RAW")

        def fake_urlopen(req, timeout=15.0):
            self.assertTrue(req.get_header("Xx-signature"))
            self.assertEqual(req.get_header("Xx-is-cn"), "0")
            self.assertEqual(req.get_header("Xx-version"), "V3.0.0")
            if "/v3/public/getoauthToken" in req.full_url:
                self.assertIn("code=CODE_987", req.full_url)
                return _FakeHttpResponse(json.dumps({"code": 1, "data": {"access_token": "AT_555"}}).encode("utf-8"))
            if req.full_url.endswith("/v3/public/loginWithAccessToken"):
                payload = json.loads(req.data.decode("utf-8"))
                self.assertEqual(payload["access_token"], "AT_555")
                return _FakeHttpResponse(json.dumps({
                    "code": 1,
                    "data": {"token": "XX_TOKEN_FINAL", "user": {"user_nickname": "KobraMaker"}},
                }).encode("utf-8"))
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        agent = AnycubicPrinterAgent()
        agent.on_load()
        page = AnycubicWorkbenchPage()
        page.on_load()
        try:
            with mock.patch("anycubic_orca_plugin.web.http_open", side_effect=fake_urlopen):
                state = agent.login_cloud_oauth("acnext://login?code=CODE_987&state=abc", region="en")
            self.assertTrue(state["configured"])
            self.assertEqual(state["user_name"], "KobraMaker")
            self.assertEqual(agent.get_cloud_client().token, "XX_TOKEN_FINAL")

            # Custom camera URL persistence & video MQTT topic parsing
            page.on_message({"action": "set_camera_url", "url": "http://192.168.1.50:8080/?action=stream"})
            self.assertEqual(agent.get_camera_url(), "http://192.168.1.50:8080/?action=stream")

            session = AnycubicLanSession("192.168.1.50")
            session.apply_mqtt_report("video", {"code": 200, "action": "startCapture", "data": {"mjpegUrl": "http://192.168.1.50:8080/stream"}})
            self.assertEqual(session.public_telemetry()["camera_url"], "http://192.168.1.50:8080/stream")
            self.assertTrue(session.public_telemetry()["camera_active"])

            # Script capability standalone fallback
            script = AnycubicCloudLoginScript()
            self.assertEqual(script.get_name(), "Anycubic Cloud Login")
            res = script.execute()
            self.assertTrue(res["ok"])
        finally:
            page.on_unload()
            agent.on_unload()

    def test_browser_oauth_loopback_callback_capture_and_csrf_check(self):
        import time
        import urllib.error
        import urllib.parse
        import urllib.request

        agent = AnycubicPrinterAgent()
        agent.on_load()
        events = []

        real_urlopen = urllib.request.urlopen

        def fake_cloud_urlopen(req, timeout=15.0):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "127.0.0.1" in url:
                return real_urlopen(req, timeout=timeout)
            if "/v3/public/getoauthToken" in url:
                self.assertTrue(req.get_header("Xx-signature"))
                self.assertIn("code=AUTO_CODE_777", url)
                return _FakeHttpResponse(json.dumps({"code": 1, "data": {"access_token": "AT_AUTO"}}).encode("utf-8"))
            if url.endswith("/v3/public/loginWithAccessToken"):
                payload = json.loads(req.data.decode("utf-8"))
                self.assertEqual(payload["access_token"], "AT_DIRECT_777")
                return _FakeHttpResponse(json.dumps({
                    "code": 1,
                    "data": {"token": "XX_AUTO_TOKEN", "user": {"user_nickname": "AutoUser"}},
                }).encode("utf-8"))
            if url.endswith("/work/printer/getPrinters"):
                return _FakeHttpResponse(json.dumps({"code": 1, "data": [{"id": 77, "name": "Kobra 4", "online": True}]}).encode("utf-8"))
            raise AssertionError(f"Unexpected URL: {url}")

        try:
            with mock.patch("anycubic_orca_plugin.web.http_open", side_effect=fake_cloud_urlopen):
                started = agent.start_browser_oauth_login(
                    region="en",
                    on_status=lambda ev: events.append(ev),
                    open_browser=False,
                    port=0,
                )
                port = started["port"]
                state = urllib.parse.parse_qs(urllib.parse.urlparse(started["url"]).query)["state"][0]

                # Wrong state must be rejected with HTTP 400
                bad_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/callback",
                    data=b"acnext://login?code=AUTO_CODE_777&state=WRONG",
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    real_urlopen(bad_req, timeout=3.0)
                self.assertEqual(ctx.exception.code, 400)

                # Valid acnext://#access_token=... callback must return 200 and complete login directly (no getoauthToken)
                ok_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/callback",
                    data=f"acnext://login#access_token=AT_DIRECT_777&token_type=Bearer&state={state}".encode("utf-8"),
                    method="POST",
                )
                with real_urlopen(ok_req, timeout=3.0) as resp:
                    self.assertEqual(resp.status, 200)

                deadline = time.time() + 3.0
                while time.time() < deadline:
                    if any(ev.get("type") == "cloud_printers" for ev in events):  # the last step of the sign-in
                        break
                    time.sleep(0.02)

            self.assertEqual(agent.get_cloud_state()["user_name"], "AutoUser")
            self.assertEqual(agent.get_cloud_client().token, "XX_AUTO_TOKEN")
            self.assertTrue(any(ev.get("type") == "cloud_printers" for ev in events))
        finally:
            agent.on_unload()

    def test_cloud_telemetry_populates_workbench_and_orca_device_tab(self):
        detail = {
            "printer_id": 100001,
            "info": {
                "id": 100001,
                "name": "Kobra S1 Lab",
                "model": "Anycubic Kobra S1",
                "machine_type": 20025,
                "version": {"firmware_version": "2.7.2.7", "need_update": 0},
                "nozzle_diameter": 0.4,
                "device_status": 1,
                "is_printing": 2,
                "parameter": {
                    "curr_nozzle_temp": 212.5,
                    "target_nozzle_temp": 215,
                    "curr_hotbed_temp": 60.0,
                    "target_hotbed_temp": 60,
                    "fan_speed_pct": 80,
                },
                "project": {
                    "filename": "benchy_s1.gcode.3mf",
                    "progress": 64,
                    "curr_layer": 88,
                    "total_layers": 140,
                    "remain_time": 900,
                    "print_status": "printing",
                },
            },
            "multi_color_box": [
                {
                    "id": 0,
                    "loaded_slot": 1,
                    "drying_status": {"status": 1, "target_temp": 45, "duration": 240, "remain_time": 120},
                    "slots": [
                        {"index": 0, "type": "PLA", "color": [255, 0, 0], "status": 6},
                        {"index": 1, "type": "PETG", "color": [0, 128, 255], "status": 6},
                    ],
                }
            ],
            "external_shelves": {
                "brand_name": "Anycubic",
                "color": "#ffffff",
                "loaded": 1,
                "material_name": "PLA",
                "type": "PLA",
            },
        }
        snap = normalize_cloud_telemetry(100001, detail)
        self.assertTrue(snap["connected"])
        self.assertEqual(snap["connection_mode"], "cloud")
        self.assertEqual(snap["state"], "printing")
        self.assertEqual(snap["progress"], 64)
        self.assertEqual(snap["nozzle_temp"], 212.5)
        self.assertEqual(len(snap["filaments"]), 3)  # 2 ACE + 1 external

        push = cloud_telemetry_to_orca_push_status(snap)["print"]
        self.assertEqual(push["gcode_state"], "RUNNING")
        self.assertEqual(push["msg"], 0)
        self.assertTrue(push["sdcard"])
        self.assertEqual((push["home_flag"] >> 8) & 0x3, 1)
        self.assertEqual((push["home_flag"] >> 15) & 0x1, 1)
        self.assertEqual((push["home_flag"] >> 16) & 0x1, 1)
        self.assertEqual(push["nozzle_diameter"], "0.4")
        self.assertTrue(push["support_flow_calibration"])
        self.assertTrue(push["support_timelapse"])
        self.assertEqual(push["mc_percent"], 64)
        self.assertEqual(push["ams"]["ams_exist_bits"], "1")
        self.assertEqual(push["ams"]["tray_exist_bits"], "3")
        self.assertEqual(push["ams"]["tray_read_done_bits"], "3")
        self.assertEqual(len(push["ams"]["ams"][0]["tray"]), 2)
        self.assertEqual(push["ams"]["ams"][0]["tray"][0]["tray_info_idx"], "OFDSrzZ8")
        self.assertEqual(push["ams"]["ams"][0]["tray"][1]["tray_info_idx"], "OFYPdQJh")
        self.assertEqual(push["ams"]["ams"][0]["tray"][0]["cols"], ["FF0000FF"])
        self.assertIn("vt_tray", push)
        self.assertEqual(push["vt_tray"]["tray_info_idx"], "OFDSrzZ8")

        # Verify Agent announces Cloud printer via SSDP callback, pushes get_version, and passes verify_job
        agent = AnycubicPrinterAgent()
        agent.on_load()
        ssdp_msgs = []
        local_msgs = []
        agent.set_on_ssdp_msg_fn(lambda s: ssdp_msgs.append(json.loads(s)))
        agent.set_on_local_message_fn(lambda dev_id, s: local_msgs.append((dev_id, json.loads(s))))
        try:
            agent.configure_cloud("tok-xyz", region="en", user_name="TestUser")
            client = agent.get_cloud_client()
            with mock.patch.object(client, "get_printer_detail", return_value=detail):
                agent.select_cloud_printer(100001, "Kobra S1 Lab")
                csess = agent.get_cloud_session()
                self.assertIsNotNone(csess)
                csess.poll_once()

            self.assertTrue(any(m["dev_id"] == "100001" and m["dev_type"] == "anycubic-anycubic-kobra-s1" for m in ssdp_msgs))
            self.assertTrue(any(did == "100001" and msg.get("print", {}).get("mc_percent") == 64 for did, msg in local_msgs))
            self.assertTrue(any(
                did == "100001"
                and msg.get("info", {}).get("command") == "get_version"
                and any(mod.get("name") == "ota" and mod.get("sw_ver") == "2.7.2.7" for mod in msg["info"].get("module", []))
                for did, msg in local_msgs
            ))

            # Verify explicit OrcaSlicer get_version, get_access_code, and pushing.pushall requests succeed on Cloud printers
            before_count = len(local_msgs)
            self.assertEqual(agent.send_message_to_printer("100001", json.dumps({"info": {"command": "get_version"}}), 0, 0), 0)
            self.assertGreater(len(local_msgs), before_count)
            self.assertEqual(local_msgs[-1][1]["info"]["command"], "get_version")

            self.assertEqual(agent.send_message_to_printer("100001", json.dumps({"system": {"command": "get_access_code"}}), 0, 0), 0)
            self.assertEqual(local_msgs[-1][1]["system"]["command"], "get_access_code")

            with mock.patch.object(client, "get_printer_detail", return_value=detail):
                before_push = len(local_msgs)
                self.assertEqual(agent.send_message_to_printer("100001", json.dumps({"pushing": {"command": "pushall"}}), 0, 0), 0)
                self.assertGreater(len(local_msgs), before_push)

            verify_params = types.SimpleNamespace(project_name="verify_job", dev_ip="cloud.anycubic.com", dev_id="100001", filename="")
            self.assertEqual(agent.start_send_gcode_to_sdcard(verify_params, None, None, None), 0)
            from anycubic_orca_plugin.workbench_page import WORKBENCH_HTML
            from anycubic_orca_plugin import __version__
            self.assertIn(f"Anycubic plugin v{__version__}</footer>", WORKBENCH_HTML)
            self.assertNotIn("cloudAceSlots", WORKBENCH_HTML)  # status is shown once, in the Dashboard

            # Verify start_local_print extracts Metadata/plate_4.gcode from an OrcaSlicer .3mf temp bundle
            with tempfile.TemporaryDirectory() as td:
                bundle = pathlib.Path(td) / ".35180.0.3mf"
                with zipfile.ZipFile(bundle, "w") as zf:
                    zf.writestr("Metadata/plate_4.gcode", ";Kobra S1 test\nG28\n")
                print_params = types.SimpleNamespace(
                    filename=str(bundle),
                    project_name="kukirin+g4+(1)_plate_4",
                    plate_index=4,
                    dev_ip="cloud.anycubic.com",
                    dev_id="100001",
                    task_bed_leveling=True,
                    task_vibration_cali=False,
                    task_flow_cali=False,
                    task_record_timelapse=False,
                    ams_mapping="[0]",
                    ams_mapping_info=json.dumps([{"ams": 0, "sourceColor": "#212721", "targetColor": "#212721", "filamentType": "PETG"}]),
                )
                agent.set_print_defaults(vibration_compensation=True, ai_detect=True)
                with mock.patch.object(client, "upload_bytes", return_value={"file_id": 9901}) as m_up, \
                     mock.patch.object(client, "start_print", return_value={"task_id": 55}) as m_st:
                    rc = agent.start_local_print(print_params, None, None)
                    self.assertEqual(rc, 0)
                    m_up.assert_called_once()
                    up_name, up_bytes = m_up.call_args[0][0], m_up.call_args[0][1]
                    self.assertTrue(up_name.endswith(".gcode"))
                    self.assertIn("plate_4", up_name)
                    self.assertEqual(up_bytes, b";Kobra S1 test\nG28\n")
                    m_st.assert_called_once()
                    self.assertEqual(m_st.call_args.kwargs["printer_id"], 100001)
                    self.assertEqual(m_st.call_args.kwargs["file_id"], 9901)
                    self.assertEqual(len(m_st.call_args.kwargs["ams_box_mapping"]), 1)
                    self.assertTrue(m_st.call_args.kwargs["task_settings"]["vibration_compensation"])
                    self.assertTrue(m_st.call_args.kwargs["task_settings"]["ai_detect"])
        finally:
            agent.on_unload()

    def test_ams_remapping_v2_and_cloud_target_temperatures(self):
        # 1. Verify ams_mapping2 remapping & skipping external spool (254/255)
        params = types.SimpleNamespace(
            ams_mapping="[-1, 2, 0, -1]",
            ams_mapping2=json.dumps([
                {"ams_id": 255, "slot_id": 255},
                {"ams_id": 0, "slot_id": 2},
                {"ams_id": 0, "slot_id": 0},
                {"ams_id": 254, "slot_id": 254},
            ]),
            ams_mapping_info=json.dumps([
                {"ams": -1, "sourceColor": "", "targetColor": "", "filamentType": ""},
                {"ams": 2, "sourceColor": "#ee00ee", "targetColor": "FF6A14FF", "filamentType": "PETG"},
                {"ams": 0, "sourceColor": "#ff6a14", "targetColor": "212721FF", "filamentType": "PETG"},
                {"ams": 254, "sourceColor": "#ffffff", "targetColor": "FFFFFFFF", "filamentType": "PLA"},
            ]),
        )
        mapped = build_anycubic_ams_mapping_from_params(params, None)
        self.assertEqual(len(mapped), 2)
        self.assertEqual(mapped[0]["paint_index"], 1)
        self.assertEqual(mapped[0]["ams_index"], 2)
        self.assertEqual(mapped[1]["paint_index"], 2)
        self.assertEqual(mapped[1]["ams_index"], 0)

        # 2. Verify /work/operation/sendOrder fallback also carries ams_info + use_ams=1
        seen_urls = []

        def fake_fallback(req, timeout=15.0):
            url = req.full_url
            seen_urls.append(url)
            if url.endswith("/v3/printer/sendFile"):
                return _FakeHttpResponse(json.dumps({"code": 0, "msg": "fallback test"}).encode("utf-8"))
            if url.endswith("/work/operation/sendOrder"):
                pl = json.loads(req.data.decode("utf-8"))
                self.assertEqual(pl["ams_info"]["use_ams"], 1)
                self.assertEqual(len(pl["ams_info"]["ams_box_mapping"]), 2)
                self.assertEqual(pl["data"]["use_ams"], 1)
                self.assertEqual(len(pl["data"]["ams_box_mapping"]), 2)
                return _FakeHttpResponse(json.dumps({"code": 1, "data": {"task_id": 77}}).encode("utf-8"))
            raise AssertionError(f"Unexpected URL: {url}")

        client = AnycubicCloudClient(token="tok-123", region="en")
        with mock.patch("anycubic_orca_plugin.web.http_open", side_effect=fake_fallback):
            res = client.start_print(100001, 200002, ams_box_mapping=mapped)
        self.assertEqual(res, {"task_id": 77})
        self.assertEqual(len(seen_urls), 2)

        # 3. Verify target temperatures extracted from JSON-string project.settings & active_project
        detail = {
            "info": {
                "id": 100001,
                "device_status": 1,
                "is_printing": 2,
                "parameter": {"curr_nozzle_temp": 234.5, "curr_hotbed_temp": 79.2},
                "project": {
                    "print_status": "printing",
                    "progress": 55,
                    "settings": json.dumps({"target_nozzle_temp": 235, "target_hotbed_temp": 80, "fan_speed_pct": 40}),
                },
            },
            "printer_status": {"parameter": {"curr_nozzle_temp": 234.5, "curr_hotbed_temp": 79.2}},
            "active_project": {},
            "multi_color_box": [],
        }
        snap = normalize_cloud_telemetry(100001, detail, fallback_name="Kobra S1")
        self.assertEqual(snap["nozzle_temp"], 234.5)
        self.assertEqual(snap["target_nozzle_temp"], 235.0)
        self.assertEqual(snap["bed_temp"], 79.2)
        self.assertEqual(snap["target_bed_temp"], 80.0)
        push = cloud_telemetry_to_orca_push_status(snap)["print"]
        self.assertEqual(push["nozzle_target_temper"], 235.0)
        self.assertEqual(push["bed_target_temper"], 80.0)

    def test_camera_credentials_play_stop_snapshot_bridge_and_cloud_stages(self):
        import urllib.request as urlreq
        from anycubic_orca_plugin.printer_agent import CameraStreamMode, _IDLE_CAMERA_JPEG

        # 1. Verify AWS KVS camera credentials extraction via order_id=1001 + printer.key
        def fake_cam_api(req, timeout=15.0):
            url = req.full_url
            if "/v2/printer/info" in url:
                return _FakeHttpResponse(json.dumps({
                    "code": 1,
                    "data": {"id": 100001, "key": "ac_kvs_channel_abc123", "features": []},
                }).encode("utf-8"))
            if url.endswith("/work/operation/sendOrder"):
                pl = json.loads(req.data.decode("utf-8"))
                self.assertEqual(pl["order_id"], 1001)
                self.assertEqual(pl["printer_id"], 100001)
                return _FakeHttpResponse(json.dumps({
                    "code": 1,
                    "data": {
                        "token": {
                            "region": "us-east-1",
                            "tmpSecretId": "ASIA_TEST_KEY",
                            "tmpSecretKey": "SECRET_TEST_KEY",
                            "sessionToken": "STS_TEST_TOKEN",
                        }
                    },
                }).encode("utf-8"))
            raise AssertionError(f"Unexpected URL: {url}")

        client = AnycubicCloudClient(token="tok-cam", region="en")
        with mock.patch("anycubic_orca_plugin.web.http_open", side_effect=fake_cam_api):
            creds = client.get_camera_credentials(100001)
        self.assertEqual(creds["provider"], "aws_kvs")
        self.assertEqual(creds["channel_name"], "ac_kvs_channel_abc123")
        self.assertEqual(creds["region"], "us-east-1")
        self.assertEqual(creds["access_key_id"], "ASIA_TEST_KEY")

        # 2. Verify Play / Frame push / Snapshot HTTP server / Stop lifecycle & Device tab mode
        agent = AnycubicPrinterAgent()
        agent._snapshot_server.preferred_port = 0  # Avoid colliding with a live OrcaSlicer instance on 18924
        agent.on_load()
        page = AnycubicWorkbenchPage()
        page.on_load()
        try:
            agent.configure_cloud("tok-cam", region="en", user_name="Tester")
            with mock.patch.object(agent.get_cloud_client(), "get_printer_detail", return_value={"info": {"id": 100001, "device_status": 1}}):
                agent.select_cloud_printer(100001, "Kobra S1")

            self.assertEqual(agent.get_camera_stream_mode(), CameraStreamMode.HTTP_SNAPSHOT)
            snap_url = agent.get_camera_url()
            self.assertTrue(snap_url.startswith("http://127.0.0.1:"))
            self.assertTrue(snap_url.endswith("/snapshot.jpg"))

            # Push a custom JPEG frame from Workbench WebView and fetch it over HTTP
            live_jpeg = b"\xff\xd8\xff\xe0LIVE_FRAME_BYTES\xff\xd9"
            page.on_message({"action": "camera_frame", "b64": base64.b64encode(live_jpeg).decode("ascii")})
            with urlreq.urlopen(snap_url, timeout=3.0) as resp:
                self.assertEqual(resp.read(), live_jpeg)

            # Verify /player.html is served with Secure Context WebRTC & FLV players and POST /frame works
            player_url = snap_url.replace("/snapshot.jpg", "/player.html")
            with urlreq.urlopen(player_url, timeout=3.0) as resp:
                player_html = resp.read().decode("utf-8")
            self.assertIn("startAwsKvsWebRtc", player_html)
            self.assertIn("startAgoraCloudRtc", player_html)
            self.assertIn("aes-128-gcm2", player_html)

            frame_req = urlreq.Request(snap_url.replace("/snapshot.jpg", "/frame"), data=live_jpeg, method="POST")
            with urlreq.urlopen(frame_req, timeout=3.0) as resp:
                self.assertEqual(resp.status, 204)
            with urlreq.urlopen(snap_url, timeout=3.0) as resp:
                self.assertEqual(resp.read(), live_jpeg)

            # Stop resets frame back to idle placeholder
            page.on_message({"action": "camera_stop"})
            with urlreq.urlopen(snap_url, timeout=3.0) as resp:
                self.assertEqual(resp.read(), _IDLE_CAMERA_JPEG)

            # Polling ?_orca_frame= from OrcaSlicer's Device tab records a pending play trigger
            with urlreq.urlopen(f"{snap_url}?_orca_frame=123456", timeout=3.0) as resp:
                self.assertEqual(resp.status, 200)
            self.assertTrue(agent.consume_pending_device_play())
            self.assertFalse(agent.consume_pending_device_play())

            # UI redirects to Secure-Context 127.0.0.1/workbench.html and serves Play/Stop + iframe player
            ui_html = page.get_ui()
            wb_url = snap_url.replace("/snapshot.jpg", "/workbench.html")
            self.assertIn(wb_url, ui_html)
            with urlreq.urlopen(wb_url, timeout=3.0) as resp:
                wb_html = resp.read().decode("utf-8")
            self.assertIn('id="camPlayBtn"', wb_html)
            self.assertIn('id="camStopBtn"', wb_html)
            self.assertIn('id="camPlayerFrame"', wb_html)
            self.assertIn("function clearSnapshotTimer()", wb_html)
            self.assertNotIn("startFrameForwarder()", wb_html)

            # 3. Verify Cloud print progress uses stage 4 (Record) and stage 6 info='3' (no LAN stage 1/3)
            stages = []
            with tempfile.TemporaryDirectory() as td:
                gfile = pathlib.Path(td) / "part.gcode"
                gfile.write_text("G28\n", encoding="utf-8")
                pp = types.SimpleNamespace(
                    filename=str(gfile),
                    project_name="part",
                    plate_index=1,
                    dev_ip="cloud.anycubic.com",
                    dev_id="100001",
                )
                with mock.patch.object(agent.get_cloud_client(), "upload_bytes", side_effect=lambda fn, b, progress_cb=None, temporary=False: (progress_cb and progress_cb(50, "half"), {"file_id": 123})[1]), \
                     mock.patch.object(agent.get_cloud_client(), "start_print", return_value={"task_id": 9}):
                    rc = agent.start_print(pp, lambda st, cd, msg: stages.append((st, cd, msg)), None, None)
                    self.assertEqual(rc, 0)
            self.assertTrue(all(st in (4, 6) for st, _, _ in stages), f"Unexpected stages: {stages}")
            self.assertEqual(stages[-1], (6, 100, "3"))
        finally:
            page.on_unload()
            agent.on_unload()


class TestCloudControl(unittest.TestCase):
    """Cloud control orders: wrong envelopes are answered with success but ignored by the printer."""

    IDLE = {"id": 7, "model": "Anycubic Kobra S1", "device_status": 1, "is_printing": 1,
            "project": {"id": 90, "print_status": 2, "pause": 0}}
    PRINTING = {**IDLE, "is_printing": 2, "project": {"id": 91, "print_status": 1, "pause": 0}}
    PAUSED = {**IDLE, "is_printing": 2, "project": {"id": 91, "print_status": 1, "pause": 1}}

    def _send(self, info, command, params=None):
        client = AnycubicCloudClient(token="t")
        sent = []

        def fake_request(method, endpoint, payload=None, query=None, require_token=True):
            if endpoint == "/v2/printer/info":
                return info
            self.assertEqual((method, endpoint), ("POST", "/work/operation/sendOrder"))
            sent.append(payload)
            return {"msgid": "x"}

        with mock.patch.object(client, "request", side_effect=fake_request):
            try:
                client.control(7, command, params)
            except AnycubicCloudError as exc:
                self.assertEqual(sent, [])
                return str(exc)
        self.assertEqual(len(sent), 1)
        return sent[0]

    def test_printer_orders_use_string_id_without_project(self):
        cases = [
            ("temp", {"heater": "nozzle", "value": 215}, "1216", {"type": 0, "target_nozzle_temp": 215, "target_hotbed_temp": 0}),
            ("temp", {"heater": "bed", "value": 60}, "1216", {"type": 1, "target_nozzle_temp": 0, "target_hotbed_temp": 60}),
            ("preheat", {"nozzle": 210, "bed": 60}, "1216", {"type": 2, "target_nozzle_temp": 210, "target_hotbed_temp": 60}),
            ("fan", {"value": 40}, "1221", {"fan_speed_pct": 40}),
            ("jog", {"axis": "Y", "delta": -10}, "201", {"axis": 2, "move_type": 0, "distance": 10}),
            ("home", {"axis": "XY"}, "201", {"axis": 4, "move_type": 2, "distance": 0}),
            ("home", {"axis": "Z"}, "201", {"axis": 3, "move_type": 2, "distance": 0}),
            ("motor_off", {}, "1213", None),
            ("auto_level", {}, "1259", {"target_items": ["auto_leveling"]}),
            ("calibrate", {"items": ["pid_calibration", "x", "auto_leveling"]}, "1259", {"target_items": ["auto_leveling", "pid_calibration"]}),
            ("assist", {"option": 4, "status": 0}, "1253", {"assistant_settings": [{"option": 4, "value": 0}]}),
            ("flush_volume", {"value": 250}, "1254", {"flush_volume": 250}),
            ("extrude", {"dir": "extrude", "dist": 15}, "1261", {"operate_type": 1, "move_type": 1}),
            ("extrude", {"dir": "retract"}, "1261", {"operate_type": 1, "move_type": 0}),
            ("extrude_stop", {}, "1261", {"operate_type": 0}),
            ("aux_fan", {"value": 55}, "1221", {"aux_fan_speed_pct": 55}),
            ("box_fan", {"value": 130}, "1221", {"box_fan_level": 100}),
            ("ai_detect", {"status": 0}, "1243", {"ai_settings": {
                "status": 0, "type": 2, "count": 60, "sensitivity_level": [1, 1], "notice_type": [0, 1]}}),
        ]
        for command, params, order_id, data in cases:
            with self.subTest(command=command, params=params):
                self.assertEqual(self._send(self.IDLE, command, params), {"order_id": order_id, "printer_id": 7, "data": data})

    def test_project_orders(self):
        for command, order_id in (("pause", 2), ("resume", 3), ("stop", 4)):
            order = self._send(self.PRINTING, command)
            self.assertEqual((order["order_id"], order["project_id"]), (order_id, 91))
        order = self._send(self.PRINTING, "speed", {"mode": 3})
        self.assertEqual((order["order_id"], order["project_id"], order["data"]), (6, 91, {"settings": {"print_speed_mode": 3}}))
        order = self._send(self.IDLE, "light", {"status": 0})
        self.assertEqual((order["order_id"], order["data"]), (1233, {"type": 2, "status": 0, "brightness": 0}))
        order = self._send(self.PAUSED, "unfeed", {"box_id": 1, "slot": 2})
        self.assertEqual((order["order_id"], order["project_id"]), (1208, 0))
        self.assertEqual(order["data"], {"multi_color_box": [{"id": 1, "feed_status": {"slot_index": -1, "type": 2}}]})
        order = self._send(self.IDLE, "set_dry", {"box_id": 1, "status": 1, "target_temp": 45, "duration": 240})
        self.assertEqual(order["order_id"], 1207)
        self.assertEqual(order["data"]["multi_color_box"][0]["id"], 1)

    def test_spool_auto_switch_over_cloud_and_lan(self):
        order = self._send(self.PRINTING, "auto_feed", {"box_id": 1, "status": 1})
        self.assertEqual((order["order_id"], order["project_id"]), (1212, 0))
        self.assertEqual(order["data"], {"multi_color_box": [{"id": 1, "auto_feed": 1}]})

        session = AnycubicLanSession("10.0.0.2")
        with mock.patch.object(session, "publish", return_value=True) as pub:
            self.assertEqual(AnycubicPrinterAgent._run_lan_command(session, "auto_feed", {"box_id": 0, "status": 0}), (True, ""))
            self.assertEqual(pub.call_args.args, ("multiColorBox", "setAutoFeed", {"multi_color_box": [{"id": 0, "auto_feed": 0}]}))
            AnycubicPrinterAgent._run_lan_command(session, "aux_fan", {"value": 20})
            self.assertEqual(pub.call_args.args, ("fan", "setSpeed", {"aux_fan_speed_pct": 20}))
            self.assertFalse(AnycubicPrinterAgent._run_lan_command(session, "ai_detect", {"status": 1})[0])

        box = {"id": 0, "auto_feed": 1, "loaded_slot": -1, "slots": [{"index": 0, "type": "PLA"}]}
        want = [{"id": 0, "auto_feed": True, "loaded_known": True, "humidity": None, "temp": None}]
        session.apply_mqtt_report("multiColorBox", {"data": {"multi_color_box": [box]}})
        self.assertEqual(session.public_telemetry()["ace_boxes"], want)
        self.assertEqual(normalize_cloud_telemetry(1, {"info": self.IDLE, "multi_color_box": [box]})["ace_boxes"], want)

    def test_page_always_reports_command_result(self):
        page, agent = AnycubicWorkbenchPage(), mock.Mock()
        with mock.patch("anycubic_orca_plugin.workbench_page.get_active_agent", return_value=agent):
            for outcome, ok in (((True, ""), True), ((False, "no"), False), (RuntimeError("boom"), False)):
                agent.run_command.side_effect = [outcome]
                page.on_message({"action": "control", "command": "fan", "value": 1, "req": 5})
                done = [m for m in page._posted if m.get("type") == "command_done"][-1]
                self.assertEqual((done["req"], done["ok"]), (5, ok))

    def test_refused_commands_send_nothing(self):
        for info, command, params in (
            (self.PRINTING, "jog", {"axis": "X", "delta": 10}),
            (self.PAUSED, "home", {"axis": "Z"}),
            (self.PRINTING, "motor_off", {}),
            (self.PRINTING, "extrude", {}),
            (self.PRINTING, "auto_level", {}),
            (self.PRINTING, "calibrate", {"items": ["auto_leveling"]}),
            (self.IDLE, "calibrate", {"items": []}),
            (self.PRINTING, "feed", {"box_id": 0, "slot": 0}),
            (self.IDLE, "stop", {}),
            (self.IDLE, "speed", {"mode": 2}),
            (self.IDLE, "z_offset", {"offset": 0.1}),
            ({**self.IDLE, "device_status": 2}, "temp", {"heater": "nozzle", "value": 200}),
        ):
            with self.subTest(command=command):
                self.assertIsInstance(self._send(info, command, params), str)

    def test_job_state_and_minutes(self):
        def state(is_printing, status, pause=0, **extra):
            info = {"device_status": 1, "is_printing": is_printing,
                    "parameter": {"target_nozzle_temp": 0},
                    "project": {"id": 5, "print_status": status, "pause": pause, "remain_time": 90,
                                "settings": json.dumps({"target_nozzle_temp": 220}), **extra}}
            return normalize_cloud_telemetry(1, {"info": info})

        self.assertEqual(state(2, 1)["state"], "printing")
        self.assertEqual(state(2, 1, pause=1)["state"], "paused")
        self.assertEqual(state(1, 2)["state"], "finished")
        self.assertEqual(state(1, 3)["state"], "cancelled")
        self.assertEqual(state(2, 6)["state"], "preheating")
        self.assertEqual(state(1, 1)["state"], "idle")
        self.assertEqual(state(2, 1)["remain_time"], 90 * 60)
        self.assertEqual(cloud_telemetry_to_orca_push_status(state(2, 1))["print"]["mc_remaining_time"], 90)
        self.assertEqual(cloud_telemetry_to_orca_push_status(state(1, 3))["print"]["gcode_state"], "IDLE")
        # Targets of a finished job must not be shown as current ones
        self.assertEqual(state(2, 1)["target_nozzle_temp"], 220.0)
        self.assertEqual(state(1, 2)["target_nozzle_temp"], 0.0)

    def test_lan_time_state_and_usb_print(self):
        session = AnycubicLanSession("10.0.0.2")
        session.apply_mqtt_report("info", {"data": {"project": {"state": "paused", "remain_time": 400}}})
        session.apply_mqtt_report("status", {"state": "busy"})
        self.assertEqual(session.public_telemetry()["state"], "paused")
        self.assertEqual(session.to_orca_push_status()["print"]["mc_remaining_time"], 400)
        session.apply_mqtt_report("status", {"state": "free"})
        self.assertEqual(session.public_telemetry()["state"], "free")
        with mock.patch.object(session, "publish", return_value=True) as pub:
            session.start_local_print_task("a.gcode", source="udisk")
        self.assertEqual(pub.call_args.args[2]["filetype"], 2)

    def test_slot_materials_match_orca_presets(self):
        from anycubic_orca_plugin.cloud import cloud_telemetry_to_orca_push_status, orca_filament

        # Every Anycubic preset of the bundled profiles must match a roll named after it
        folder = ROOT / "profiles" / "Anycubic" / "filament"
        presets = {}
        for path in folder.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            presets[data["name"]] = data

        def preset_type(name):
            while name in presets:
                if presets[name].get("filament_type"):
                    return presets[name]["filament_type"][0]
                name = presets[name].get("inherits", "")
            return ""

        checked = set()
        for name in presets:
            material = name.split(" @")[0].replace("Anycubic ", "")
            if name.startswith("Anycubic ") and preset_type(name):
                self.assertEqual(orca_filament(material)[0], preset_type(name), name)
                checked.add(material)
        self.assertGreaterEqual(checked, {"PLA", "PLA+", "PLA High Speed", "PLA SE", "PLA Silk", "PLA-CF", "PETG", "TPU 95A"})
        self.assertEqual(orca_filament("PLAX")[0], "PLAX")  # unknown names stay as they are

        slots = [{"box_id": 0, "box_slot": i, "type": t, "color": "#ffffff"} for i, t in enumerate(("PLA High Speed", "PETG", "?"))]
        push = cloud_telemetry_to_orca_push_status({"filaments": slots + [{"source": "external", "type": "PLA+"}]})["print"]
        self.assertEqual([t["tray_type"] for t in push["ams"]["ams"][0]["tray"]], ["PLA", "PETG", ""])
        self.assertEqual(push["vt_tray"]["tray_type"], "PLA")

        lan = AnycubicLanSession("10.0.0.9")
        lan.apply_mqtt_report("multiColorBox", {"action": "getInfo", "data": {"multi_color_box": [
            {"id": 0, "slots": [{"index": 0, "type": "PLA SE", "color": [1, 2, 3], "status": 5}]}]}})
        tray = lan.to_orca_push_status()["print"]["ams"]["ams"][0]["tray"][0]
        self.assertEqual((tray["tray_type"], tray["tray_info_idx"]), ("PLA", "OFDSrzZ8"))

    @staticmethod
    def _two_printers():
        def detail(self_client, printer_id):
            kind, model = {7: ("PLA", "Anycubic Kobra S1"), 8: ("PETG", "Anycubic Kobra S1 Max")}[printer_id]
            slots = [{"index": i, "type": kind, "color": [printer_id, 0, 0], "status": 5} for i in range(4)]
            return {"info": {**TestCloudControl.IDLE, "id": printer_id, "model": model, "name": model},
                    "multi_color_box": [{"id": 0, "slots": slots}]}
        return mock.patch.object(AnycubicCloudClient, "get_printer_detail", autospec=True, side_effect=detail)

    @staticmethod
    def _wait(cond):
        import time
        end = time.time() + 3
        while not cond() and time.time() < end:
            time.sleep(0.01)
        return cond()

    def test_filament_overrides_are_in_the_profile_pack(self):
        # OrcaSlicer's own values (PETG at 250-255 C) must not come back when the profiles are refreshed
        overrides = json.loads((ROOT / "filament_overrides.json").read_text(encoding="utf-8"))
        profiles = {}
        for f in (ROOT / "profiles" / "Anycubic" / "filament").rglob("*.json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            profiles[d["name"]] = d
        for name, values in overrides.items():
            for key, value in values.items():
                self.assertEqual(profiles[name].get(key), value, f"{name}: {key}")
        for name in ("Generic PETG @Anycubic", "Anycubic PETG @Anycubic Kobra S1 0.4 nozzle"):
            self.assertEqual(profiles[name]["nozzle_temperature"], ["230"])
        for name in ("Generic TPU @Anycubic", "Anycubic TPU @Anycubic Kobra S1 0.4 nozzle"):
            self.assertEqual({profiles[name][key][0] for key in ("hot_plate_temp", "textured_plate_temp")}, {"55"})
        for name in ("Generic ABS @Anycubic", "Generic ASA @Anycubic", "Anycubic ABS @Anycubic Kobra S1 0.4 nozzle"):
            self.assertEqual(profiles[name]["cool_plate_temp"], ["0"])
        originals = {json.loads(f.read_text(encoding="utf-8"))["name"] for f in (ROOT / "filaments_orca").rglob("*.json")}
        self.assertEqual(originals, set(overrides))

    def test_filaments_stay_within_the_limits_of_their_printers(self):
        # highest (bed, nozzle) temperature of each printer, from Anycubic's specifications
        limits = {
            "4Max Pro": (100, 260), "4Max Pro 2": (100, 260), "Chiron": (100, 260), "Predator": (100, 250),
            "Vyper": (110, 260), "i3 Mega S": (100, 260), "Kobra": (110, 260), "Kobra Neo": (110, 260),
            "Kobra Plus": (100, 260), "Kobra Max": (90, 260), "Kobra 2": (110, 260), "Kobra 2 Neo": (110, 260),
            "Kobra 2 Pro": (110, 260), "Kobra 2 Plus": (90, 260), "Kobra 2 Max": (90, 260), "Kobra 3": (110, 300),
            "Kobra 3 V2": (110, 300), "Kobra 3 Max": (90, 300), "Kobra 3 Max V2": (90, 300), "Kobra X": (100, 300),
            "Kobra 4": (100, 300), "Kobra S1": (120, 320), "Kobra S1 Max": (120, 350),
        }

        def load(folder):
            files = (ROOT / "profiles" / "Anycubic" / folder).rglob("*.json")
            return {d["name"]: d for d in (json.loads(f.read_text(encoding="utf-8")) for f in files)}

        def resolve(profiles, name):
            d = profiles[name]
            return {**(resolve(profiles, d["inherits"]) if d.get("inherits") else {}), **d}

        machines, filaments, problems = load("machine"), load("filament"), []
        for name, d in filaments.items():
            if d.get("instantiation") != "true":
                continue
            values = resolve(filaments, name)
            for printer in values["compatible_printers"]:
                bed, nozzle = limits[resolve(machines, printer)["printer_model"].replace("Anycubic ", "", 1)]
                for key, value in values.items():
                    limit = bed if "plate_temp" in key else nozzle
                    if ("plate_temp" in key or key in ("nozzle_temperature", "nozzle_temperature_initial_layer")) \
                            and value[0] != "nil" and float(value[0]) > limit:
                        problems.append(f"{name}, {printer}: {key} {value[0]} > {limit}")
        self.assertEqual(problems, [])

    def test_processes_use_line_widths_of_their_nozzle(self):
        # OrcaSlicer's 0.20 mm processes of the Kobra S1 0.6 and 0.8 nozzles have the 0.4 nozzle's line widths
        folder = ROOT / "profiles" / "Anycubic" / "process"
        for nozzle, width in (("0.6", "0.62"), ("0.8", "0.82")):
            d = json.loads((folder / f"0.20mm Standard @Anycubic Kobra S1 {nozzle} nozzle.json").read_text(encoding="utf-8"))
            self.assertEqual(d["layer_height"], "0.2")
            self.assertEqual({v for k, v in d.items() if k.endswith("line_width")}, {width})
        child = json.loads((folder / "0.40mm Standard @Anycubic Kobra S1 0.8 nozzle.json").read_text(encoding="utf-8"))
        self.assertEqual(child["layer_height"], "0.4")

    def test_profile_address_selects_the_matching_cloud_printer(self):
        s1, big = "anycubic-anycubic-kobra-s1", "anycubic-anycubic-kobra-s1-max"
        account = [{"id": 8, "name": "B", "model": "Anycubic Kobra S1 Max"}, {"id": 7, "name": "A", "model": "Anycubic Kobra S1"}]
        select = lambda address: agent.connect_printer(types.SimpleNamespace(host=address, dev_id=address))
        agent, seen, connected, listed = AnycubicPrinterAgent(), {}, [], {}
        agent.set_on_local_connect_fn(lambda state, dev_id, msg: connected.append((state, dev_id)))
        agent.set_on_ssdp_msg_fn(lambda raw: listed.update({json.loads(raw)["dev_id"]: json.loads(raw)}))

        def on_local(dev_id, raw):
            for unit in json.loads(raw).get("print", {}).get("ams", {}).get("ams", []):
                seen.setdefault(dev_id, set()).update(t["tray_type"] for t in unit["tray"])

        agent.set_on_local_message_fn(on_local)
        with self._two_printers(), tempfile.TemporaryDirectory() as td:
            try:
                # OrcaSlicer selects the printer of the profile before the user has signed in
                self.assertEqual(select(s1), -1)
                self.assertEqual(listed[s1]["dev_name"], "Anycubic Kobra S1")
                self.assertIsNone(agent.get_cloud_session())
                # After the sign-in it is connected without any further action
                agent.configure_cloud("tok", "en")
                agent.update_cached_cloud_printers(account)
                self.assertTrue(self._wait(lambda: (0, s1) in connected and seen.get(s1)))
                self.assertEqual(agent.get_cloud_session().printer_id, 7)
                self.assertEqual(seen[s1], {"PLA"})
                # It is listed once, under the address; the other printer keeps its own id
                listed.clear()
                agent.update_cached_cloud_printers(account)
                self.assertEqual({k: v["dev_name"] for k, v in listed.items()}, {s1: "A (Cloud)", "8": "B (Cloud)"})
                # Changing the profile changes the printer
                self.assertEqual(select(big), 0)
                self.assertTrue(self._wait(lambda: seen.get(big)))
                self.assertEqual(agent.get_cloud_session().printer_id, 8)
                self.assertEqual(seen[big], {"PETG"})
                # The printer that is not active still reports its own filaments
                seen.clear()
                agent.fetch_filament_info(s1, 0)
                self.assertTrue(self._wait(lambda: seen.get(s1)))
                self.assertEqual(seen, {s1: {"PLA"}})
                # A job goes to the printer of the profile, or nowhere
                gcode = pathlib.Path(td) / "a.gcode"
                gcode.write_bytes(b"G28\n")
                client = agent.get_cloud_client()
                with mock.patch.object(client, "upload_bytes", return_value={"file_id": 1}), \
                        mock.patch.object(client, "start_print") as start:
                    job = lambda address: agent.start_local_print(types.SimpleNamespace(
                        dev_id=address, dev_ip=address, filename=str(gcode), project_name="a", plate_index=1), None, None)
                    self.assertEqual(job(s1), 0)
                    self.assertEqual(start.call_args.kwargs["printer_id"], 7)
                    start.reset_mock()
                    self.assertNotEqual(job("anycubic-anycubic-kobra-x"), 0)
                    start.assert_not_called()
            finally:
                agent.disconnect_printer()

    def test_profile_address_with_two_printers_of_one_model(self):
        agent, s1 = AnycubicPrinterAgent(), "anycubic-anycubic-kobra-s1"
        agent.configure_cloud("tok", "en")
        agent.update_cached_cloud_printers([{"id": i, "name": n, "model": "Anycubic Kobra S1"} for i, n in ((7, "A"), (9, "B"))])
        self.assertEqual(agent._real_dev_id(s1), s1)  # never a guess
        agent._selected_cloud_printer_id = 9  # chosen in the Workbench
        self.assertEqual(agent._real_dev_id(s1), "9")
        agent.update_cached_cloud_printers([{"id": 5, "name": "?", "model": "Something new"}])
        self.assertEqual(agent._real_dev_id("anycubic-anycubic-kobra-3"), "anycubic-anycubic-kobra-3")

    def test_printer_chosen_in_the_workbench_is_the_one_orcaslicer_uses(self):
        agent, s1, seen, names = AnycubicPrinterAgent(), "anycubic-anycubic-kobra-s1", {}, {}
        agent.set_on_ssdp_msg_fn(lambda raw: names.update({json.loads(raw)["dev_id"]: json.loads(raw)["dev_name"]}))

        def on_local(dev_id, raw):
            for unit in json.loads(raw).get("print", {}).get("ams", {}).get("ams", []):
                seen[dev_id] = unit["tray"][0]["tray_color"]

        def detail(client, printer_id):
            return {"info": {**TestCloudControl.IDLE, "id": printer_id, "name": f"S1 no. {printer_id}"},
                    "multi_color_box": [{"id": 0, "slots": [{"index": 0, "type": "PLA", "color": [printer_id, 0, 0], "status": 5}]}]}

        agent.set_on_local_message_fn(on_local)
        with mock.patch.object(AnycubicCloudClient, "get_printer_detail", autospec=True, side_effect=detail):
            try:
                agent.configure_cloud("tok", "en")
                agent.update_cached_cloud_printers(
                    [{"id": i, "name": f"S1 no. {i}", "model": "Anycubic Kobra S1"} for i in range(1, 11)])
                self.assertEqual(agent.connect_printer(types.SimpleNamespace(host=s1, dev_id=s1)), -1)
                self.assertIsNone(agent.get_cloud_session())
                self.assertIn("choose it in Anycubic Workbench", names[s1])
                for chosen in (4, 10):
                    agent.select_cloud_printer(chosen, f"S1 no. {chosen}")
                    self.assertTrue(self._wait(lambda: seen.get(s1) == f"{chosen:02X}0000FF"), seen)
                    self.assertEqual(names[s1], f"S1 no. {chosen} (Cloud)")
                    self.assertEqual(agent._real_dev_id(s1), str(chosen))
                # Selecting the printer again in OrcaSlicer keeps the choice made in the Workbench
                self.assertEqual(agent.connect_printer(types.SimpleNamespace(host=s1, dev_id=s1)), 0)
                self.assertEqual(agent.get_cloud_session().printer_id, 10)
                # It is remembered for this model, also after a printer of another model was used and after a restart
                agent._selected_cloud_printer_id = 99
                self.assertEqual(agent._real_dev_id(s1), "10")
                self.assertEqual(agent._read_config()["cloud_printer_by_model"], {s1: 10})
            finally:
                agent.disconnect_printer()

    def test_printer_with_its_own_profile_stays_selected_after_a_nozzle_change(self):
        s1, names, connected = "anycubic-anycubic-kobra-s1", {}, []
        agent = AnycubicPrinterAgent()
        agent.set_on_ssdp_msg_fn(lambda raw: names.update({json.loads(raw)["dev_id"]: json.loads(raw)["dev_name"]}))
        agent.set_on_local_connect_fn(lambda state, dev_id, msg: connected.append((state, dev_id)))
        account = [{"id": i, "name": f"S1 no. {i}", "model": "Anycubic Kobra S1"} for i in (3, 5)]
        select = lambda dev_id: agent.connect_printer(types.SimpleNamespace(host=dev_id, dev_id=dev_id))
        detail = lambda client, pid: {"info": {**TestCloudControl.IDLE, "id": pid, "name": f"S1 no. {pid}", "model": "Anycubic Kobra S1"}}
        with mock.patch.object(AnycubicCloudClient, "get_printer_detail", autospec=True, side_effect=detail):
            try:
                # The profile of printer 5 is selected before the sign-in: it waits, and is not taken for a LAN address
                own3, own5 = "anycubic-cloud-3", "anycubic-cloud-5"
                self.assertEqual(select(own5), -1)
                self.assertIsNone(agent.get_session())
                agent.configure_cloud("tok", "en")
                agent.update_cached_cloud_printers(account)
                self.assertTrue(self._wait(lambda: (0, own5) in connected))
                self.assertEqual(agent.get_cloud_session().printer_id, 5)
                # OrcaSlicer refuses to select what was announced before without an access code
                self.assertNotIn(own3, names)
                # Another nozzle size selects the general profile of the model: still the same printer
                self.assertEqual(select(s1), 0)
                self.assertEqual(agent.get_cloud_session().printer_id, 5)
                names.clear()
                select(own3)
                self.assertEqual(agent._real_dev_id(s1), "3")
                self.assertEqual(agent._real_dev_id(own3), "3")
                # Every printer keeps its own name; the general entry does not pretend to be one of them
                names.clear()
                agent.update_cached_cloud_printers(account)
                self.assertEqual(names, {own3: "S1 no. 3 (Cloud)", own5: "S1 no. 5 (Cloud)", s1: "Anycubic Kobra S1 - last used printer"})
                self.assertEqual(agent._read_config()["cloud_printer_by_model"], {s1: 3})
                self.assertEqual(agent._read_config()["cloud_printers_in_orca"], [3, 5])
            finally:
                agent.disconnect_printer()

    def test_add_printer_profile_creates_a_separate_user_profile(self):
        from anycubic_orca_plugin import printer_profiles
        from anycubic_orca_plugin.workbench_page import AnycubicWorkbenchPage

        agent = AnycubicPrinterAgent()
        agent.update_cached_cloud_printers([
            {"id": 3, "name": "S1 Garaż", "model": "Anycubic Kobra S1"},
            {"id": 5, "name": "S1 Garaż", "model": "Anycubic Kobra S1"},
            {"id": 6, "name": "Hala: 1/2 ", "model": "Anycubic Kobra S1 Max"},
            {"id": 8, "name": "Anycubic Kobra S1", "model": "Anycubic Kobra S1"},
            {"id": 9, "name": "?", "model": "Something new"},
        ])
        with tempfile.TemporaryDirectory() as td, mock.patch.object(printer_profiles, "orca_data_dir", return_value=pathlib.Path(td)):
            data = pathlib.Path(td)
            with self.assertRaises(printer_profiles.ProfileError):  # the plugin profiles are not installed
                agent.add_printer_profile(3)
            shutil.copytree(ROOT / "profiles", data / "system")
            folder = data / "user" / "default" / "machine"
            folder.mkdir(parents=True)
            own = folder / "Moja.json"
            own.write_text('{"name": "Moja", "print_host": "192.168.1.5"}', encoding="utf-8")
            before = own.read_bytes()

            self.assertEqual(agent.add_printer_profile(3), {"name": "S1 Garaż 0.4 nozzle", "created": True})
            profile = json.loads((folder / "S1 Garaż 0.4 nozzle.json").read_text(encoding="utf-8"))
            self.assertEqual((profile["inherits"], profile["print_host"], profile["from"]), ("Anycubic Kobra S1 0.4 nozzle", "anycubic-cloud-3", "User"))
            # A profile the user has changed or renamed since is recognised and left alone
            (folder / "S1 Garaż 0.4 nozzle.json").rename(folder / "Inna.json")
            changed = json.dumps({**profile, "name": "Inna", "nozzle_type": ["hardened_steel"]})
            (folder / "Inna.json").write_text(changed, encoding="utf-8")
            self.assertEqual(agent.add_printer_profile(3), {"name": "Inna", "created": False})
            self.assertEqual((folder / "Inna.json").read_text(encoding="utf-8"), changed)
            # Names that are taken or not allowed
            self.assertEqual(agent.add_printer_profile(5)["name"], "S1 Garaż 0.4 nozzle")
            self.assertEqual(agent.add_printer_profile(6)["name"], "Hala 1 2 0.4 nozzle")
            self.assertEqual(agent.add_printer_profile(8)["name"], "Anycubic Kobra S1 (#8) 0.4 nozzle")
            self.assertEqual(own.read_bytes(), before)
            count = len(list(folder.iterdir()))
            with self.assertRaises(printer_profiles.ProfileError):
                agent.add_printer_profile(9)
            # Two accounts and no hint which one is active: ask instead of writing to the wrong place
            (data / "user" / "123").mkdir()
            with self.assertRaises(printer_profiles.ProfileError):
                agent.add_printer_profile(3)
            self.assertEqual(len(list(folder.iterdir())), count)

    def test_expired_sign_in_is_shown_until_the_next_sign_in(self):
        import io

        agent, states, answer = AnycubicPrinterAgent(), [], {"code": 1, "data": []}
        agent.add_page_listener(lambda m: states.append(m["expired"]) if m.get("type") == "cloud_state" else None)
        with mock.patch("anycubic_orca_plugin.web.http_open", side_effect=lambda *a, **k: io.BytesIO(json.dumps(answer).encode())):
            agent.configure_cloud("tok", "en")
            agent.get_cloud_client().list_printers()
            self.assertFalse(agent.get_cloud_state()["expired"])
            states.clear()
            answer.update(code=10001, msg="Login information has expired.", data=None)
            for _ in range(2):
                with self.assertRaises(AnycubicCloudError):
                    agent.get_cloud_client().list_printers()
            self.assertEqual(states, [True])  # reported once
            self.assertTrue(agent.get_cloud_state()["configured"])
            agent.configure_cloud("new", "en")
            self.assertEqual(states, [True, False])

    def test_profiles_name_the_printer_they_are_for(self):
        machines = [json.loads(p.read_text(encoding="utf-8-sig")) for p in (ROOT / "profiles/Anycubic/machine").glob("*.json")]
        models = {m["name"]: m["model_id"] for m in machines if m.get("type") == "machine_model"}
        ours = [m for m in machines if m.get("printer_agent") == "anycubic"]
        self.assertGreater(len(ours), 20)
        for m in ours:
            self.assertEqual(m["print_host"], models[m["printer_model"]], m["name"])
            self.assertIn(m["print_host"], MODEL_ADDRESSES)

    def test_two_cloud_printers_never_swap_filaments(self):
        agent = AnycubicPrinterAgent()
        seen = {"7": set(), "8": set()}

        def on_local(dev_id, raw):
            for unit in json.loads(raw).get("print", {}).get("ams", {}).get("ams", []):
                seen[dev_id].update(t["tray_type"] for t in unit["tray"])

        agent.set_on_local_message_fn(on_local)
        pushall = json.dumps({"pushing": {"command": "pushall"}})
        with self._two_printers(), tempfile.TemporaryDirectory() as td:
            agent.configure_cloud("tok", "en")
            agent.connect_cloud_printer(7, "S1")
            try:
                self.assertTrue(self._wait(lambda: seen["7"]))
                # OrcaSlicer asks about the other printer while the S1 is the active one
                for ask in (
                    lambda: agent.fetch_filament_info("8", 0),
                    lambda: agent.send_message_to_printer("8", pushall, 0, 0),
                    lambda: agent.send_message("8", pushall, 0, 0),
                    lambda: agent.command_ams_refresh_rfid("8", 0, 0, 1, True),
                ):
                    seen["8"].clear()
                    ask()
                    self.assertTrue(self._wait(lambda: seen["8"] and not agent._status_fetches))
                    self.assertEqual(seen["8"], {"PETG"})
                # Its model comes from the account's list, not from the active printer
                agent.update_cached_cloud_printers([{"id": 7, "name": "A", "model": "Anycubic Kobra S1"},
                                                    {"id": 8, "name": "B", "model": "Anycubic Kobra S1 Max"}])
                found = types.SimpleNamespace()
                self.assertEqual(agent.bind_detect("8", "", found), 0)
                self.assertEqual(found.dev_name, "B (Cloud)")
                self.assertIn("max", found.model_id)
                # A job for the other printer is described with the rolls of that printer
                gcode = pathlib.Path(td) / "a.gcode"
                gcode.write_text("G28\n")
                job = types.SimpleNamespace(filename=str(gcode), project_name="a", dev_id="8", dev_ip="cloud.anycubic.com",
                                            ams_mapping="[2]")
                with mock.patch.object(AnycubicCloudClient, "upload_bytes", return_value={"file_id": 1}), \
                     mock.patch.object(AnycubicCloudClient, "start_print") as start:
                    self.assertEqual(agent.start_print(job, None, None, None), 0)
                self.assertEqual(start.call_args.kwargs["printer_id"], 8)
                self.assertEqual(start.call_args.kwargs["ams_box_mapping"][0]["material_type"], "PETG")
                # A late answer from the previous printer is dropped after switching
                old = agent.get_cloud_session()
                agent.connect_cloud_printer(8, "S1 Max")
                self.assertTrue(self._wait(lambda: agent.get_cloud_session().public_telemetry()["filaments"]))
                seen["7"].clear()
                old.on_telemetry_cb(old.public_telemetry())
                self.assertEqual(seen, {"7": set(), "8": {"PETG"}})
            finally:
                agent.disconnect_printer()

    def test_two_lan_printers_are_not_mixed_up(self):
        agent = AnycubicPrinterAgent()
        got = []
        agent.set_on_local_message_fn(lambda dev_id, raw: got.append(dev_id))
        started = []

        def start(session):
            session.device_id = "id-" + session.ip
            session.telemetry.update(connected=True, cn="cn-" + session.ip)

        def fake_print(session, **kwargs):
            started.append(session.ip)
            return True

        with mock.patch.object(AnycubicLanSession, "start", start), \
             mock.patch.object(AnycubicLanSession, "publish", return_value=True) as publish, \
             mock.patch.object(AnycubicLanSession, "upload_file_bytes", return_value=(True, "")), \
             mock.patch.object(AnycubicLanSession, "start_local_print_task", autospec=True, side_effect=fake_print), \
             mock.patch.object(AnycubicCloudClient, "start_print") as cloud_print, \
             tempfile.TemporaryDirectory() as td:
            agent.connect_lan_ip("10.0.0.1")
            for own in ("cn-10.0.0.1", "id-10.0.0.1", "anycubic-10-0-0-1", "10.0.0.1"):
                self.assertTrue(agent.fetch_filament_info(own, 0))
                self.assertEqual(set(got), {own})
                got.clear()
            publish.reset_mock()
            self.assertFalse(agent.fetch_filament_info("cn-10.0.0.2", 0))
            self.assertEqual(agent.command_set_nozzle("cn-10.0.0.2", 200, 1, True), -1)
            self.assertEqual(agent.send_message_to_printer("cn-10.0.0.2", json.dumps({"print": {"command": "stop"}}), 0, 0), -1)
            self.assertEqual(got, [])
            publish.assert_not_called()
            self.assertEqual(agent.command_set_nozzle("cn-10.0.0.1", 200, 1, True), 0)

            gcode = pathlib.Path(td) / "a.gcode"
            gcode.write_text("G28\n")
            job = types.SimpleNamespace(filename=str(gcode), project_name="a", dev_id="cn-10.0.0.2", dev_ip="10.0.0.2")
            self.assertEqual(agent.start_local_print(job, None, None), 0)
            # A LAN job never goes to the Cloud printer selected in the Workbench
            agent.disconnect_printer()
            agent.configure_cloud("tok", "en")
            agent._selected_cloud_printer_id = 7
            self.assertEqual(agent.start_local_print(job, None, None), 0)
            self.assertEqual(agent.start_print(job, None, None, None), 0)
            self.assertEqual(started, ["10.0.0.2"] * 3)
            cloud_print.assert_not_called()
            agent.disconnect_printer()

    def test_agent_routes_page_and_device_tab_to_cloud(self):
        import time
        agent = AnycubicPrinterAgent()
        page = AnycubicWorkbenchPage()
        with mock.patch("anycubic_orca_plugin.workbench_page.get_active_agent", return_value=agent), \
             mock.patch.object(AnycubicCloudClient, "get_printer_detail", return_value={"info": self.IDLE}), \
             mock.patch.object(AnycubicCloudClient, "control") as control:
            agent.configure_cloud("tok", "en")
            agent.connect_cloud_printer(7, "S1")
            try:
                def wait(n):
                    end = time.time() + 3
                    while control.call_count < n and time.time() < end:
                        time.sleep(0.01)
                    self.assertEqual(control.call_count, n)
                    return control.call_args.args

                page.on_message({"action": "control", "command": "fan", "value": 30})
                self.assertEqual(wait(1)[:2], (7, "fan"))
                self.assertEqual(agent.command_set_nozzle("7", 200, 1, True), 0)
                self.assertEqual(wait(2), (7, "temp", {"heater": "nozzle", "value": 200}))
                self.assertEqual(agent.command_go_home("7", False, False, 1, True), 0)
                self.assertEqual(wait(3), (7, "home", {"axis": "XY"}))
                led = json.dumps({"system": {"command": "ledctrl", "led_mode": "off"}})
                self.assertEqual(agent.send_message_to_printer("7", led, 0, 0), 0)
                self.assertEqual(wait(4), (7, "light", {"status": False}))
                # Unsupported over Cloud, or addressed to another printer: refused without sending
                self.assertEqual(agent.command_axis_control("7", "E", 1.0, 10.0, 150, False, True, 1, True), -1)
                self.assertEqual(agent.command_set_nozzle("8", 200, 1, True), -1)
                pause = json.dumps({"print": {"command": "pause"}})
                self.assertEqual(agent.send_message_to_printer("8", pause, 0, 0), -1)
                self.assertEqual(control.call_count, 4)
            finally:
                agent.disconnect_printer()

    def test_printer_properties(self):
        client = AnycubicCloudClient(token="t")
        props = {
            "head_channel_count": {"value": 4},
            "assistant_settings": {"value": [{"option": 3, "value": 1}, {"option": 5, "value": 0}, {"option": 1, "value": 1}, "x"]},
        }
        with mock.patch.object(client, "request", return_value=props) as req:
            self.assertEqual([client.get_printer_properties(7), client.get_printer_properties(7)], [props, props])
            self.assertEqual(req.call_count, 1)
            info = {"/v2/printer/info": self.IDLE}
            req.side_effect = lambda method, endpoint, **kw: info.get(endpoint, props)
            client.control(7, "assist", {"option": 5, "status": 1})
            req.reset_mock()
            client.get_printer_properties(7)  # asked again right after a change
            self.assertEqual(req.call_count, 1)
        client._properties[7] = (props, 0.0)
        with mock.patch.object(client, "request", side_effect=AnycubicCloudError("x")):
            self.assertEqual(client.get_printer_properties(7), props)  # an outage keeps the last known values
            self.assertIsNone(client.get_printer_properties(9))

        def snap(properties, *features, **project):
            info = {**self.IDLE, "features": [{"name": n, "value": v} for n, v in features]}
            info["project"] = {**info["project"], **project}
            return normalize_cloud_telemetry(7, {"info": info, "properties": properties})

        full = snap(props, ("calibration_support", 1), ("vibration_compensation_support", 0), flush_volume=250)
        self.assertEqual((full["extrude_supported"], full["assist"], full["flush_volume"]), (True, {"3": True, "5": False}, 250))
        self.assertEqual(full["calibrations"], {
            "auto_leveling": None, "shaper_calibration": False, "pid_calibration": True, "active_noise_reduction": True})
        self.assertFalse(any(snap({"camera": 1}, ("calibration_support", 0))["calibrations"].values()))
        self.assertIs(snap({"camera": 1})["extrude_supported"], False)
        unknown = snap(None)
        self.assertEqual((unknown["extrude_supported"], unknown["assist"], unknown["flush_volume"]), (None, None, None))

    def test_calibration_assist_and_flush_over_lan(self):
        session = AnycubicLanSession("10.0.0.2")
        session.telemetry["connected"] = True
        run = AnycubicPrinterAgent._run_lan_command
        with mock.patch.object(session, "publish", return_value=True) as pub:
            self.assertTrue(run(session, "calibrate", {"items": ["auto_leveling"]})[0])
            self.assertEqual(pub.call_args.args[:2], ("levelling", "auto"))
            self.assertTrue(run(session, "calibrate", {"items": ["pid_calibration", "auto_leveling", "bogus"]})[0])
            self.assertEqual(pub.call_args.args, ("calibration", "start", {"target_items": ["auto_leveling", "pid_calibration"]}))
            self.assertTrue(run(session, "flush_volume", {"value": 900})[0])
            self.assertEqual(pub.call_args.args, ("multiColorBox", "setFlushVolume", {"flush_volume": 600}))
            self.assertTrue(run(session, "assist", {"option": 3, "status": 0})[0])
            self.assertEqual(pub.call_args_list[-2].args, ("properties", "write", {"assistant_settings": [{"option": 3, "value": 0}]}))
            count = pub.call_count
            self.assertFalse(run(session, "calibrate", {"items": []})[0])
            self.assertEqual(pub.call_count, count)
        session.apply_mqtt_report("properties", {"code": 404, "msg": "no such topic"})
        self.assertEqual((session.telemetry["assist"], session.telemetry["last_error"]), (None, ""))
        session.apply_mqtt_report("properties", {"code": 200, "data": {"assistant_settings": [{"option": 3, "value": 1}, {"option": 4, "value": 1}]}})
        session.apply_mqtt_report("properties", {"code": 200, "data": {"assistant_settings": [{"option": 3, "value": 0}]}})
        self.assertEqual(session.telemetry["assist"], {"3": False, "4": True})
        self.assertIn("pid_calibration", session.telemetry["calibrations"])

    def test_paint_info_is_added_like_in_the_official_slicer(self):
        from anycubic_orca_plugin.cloud import add_paint_info
        gcode = (
            "; HEADER_BLOCK_START\n; filament: 4\n; HEADER_BLOCK_END\nT3 ; change extruder\nG1 X1 E1\n"
            "; CONFIG_BLOCK_START\n; filament_colour = #212721;#EE00EE;#FF6A14;#0047BB;#0047BB\n"
            "; filament_type = PETG;PETG;PETG;PLA;PLA\n; CONFIG_BLOCK_END\n"
            "; filament used [mm] = 0.00, 0.00, 0.00, 16410.41, 0.00\n"
        ).encode()
        line = b'; paint_info = [{"material_type":"PLA","paint_color":[0,71,187],"paint_index":3}]\n'
        out = add_paint_info(gcode)
        self.assertIn(line + b"; HEADER_BLOCK_END\n", out)
        self.assertTrue(out.endswith(b"; ams_info = begin\n" + line + b"; ams_info = end\n"))
        self.assertEqual(out.replace(line, b"").replace(b"\n; ams_info = begin\n; ams_info = end\n", b""), gcode)
        self.assertEqual(add_paint_info(out), out)
        two = add_paint_info(gcode.replace(b"= 0.00, 0.00", b"= 5.00, 0.00"))
        self.assertIn(b'"material_type":"PETG","paint_color":[33,39,33],"paint_index":0},{"material_type":"PLA"', two)
        crlf = add_paint_info(gcode.replace(b"\n", b"\r\n"))
        self.assertIn(line[:-1] + b"\r\n; HEADER_BLOCK_END\r\n", crlf)
        for other in (b"PK\x03\x04zip", b"G28\n", b"", gcode.replace(b"16410.41", b"0.00"), gcode.replace(b"PETG;PETG;PETG;PLA;PLA", b"PLA")):
            self.assertEqual(add_paint_info(other), other)

    def test_sent_target_temperature_is_shown_over_cloud(self):
        from anycubic_orca_plugin.cloud import AnycubicCloudSession
        client = AnycubicCloudClient(token="t")
        session = AnycubicCloudSession(client, 7)
        info = {**self.IDLE, "parameter": {"curr_nozzle_temp": 94, "curr_hotbed_temp": 25}}

        def poll(nozzle, base=None, **project):
            detail = {**(base or info), "parameter": {"curr_nozzle_temp": nozzle, "curr_hotbed_temp": 25}}
            if project:
                detail["project"] = {**detail["project"], **project}
            with mock.patch.object(client, "get_printer_detail", return_value={"info": detail}):
                return session.poll_once()["target_nozzle_temp"]

        def send(command, **params):
            with mock.patch.object(client, "control"), mock.patch.object(session, "refresh_async"):
                session.control(command, params)
            return session.public_telemetry()

        self.assertEqual(poll(94), 0.0)
        self.assertEqual(send("temp", heater="nozzle", value=210)["target_nozzle_temp"], 210.0)
        self.assertEqual(session.public_telemetry()["target_bed_temp"], 0.0)
        self.assertEqual(session.to_orca_push_status()["print"]["nozzle_target_temper"], 210.0)
        self.assertEqual([poll(120), poll(209), poll(204)], [210.0] * 3)
        self.assertEqual(poll(150), 0.0)  # switched off on the printer
        both = send("preheat", nozzle=999, bed=60)
        self.assertEqual((both["target_nozzle_temp"], both["target_bed_temp"]), (320.0, 60.0))
        cool = send("preheat", nozzle=0, bed=0)
        self.assertEqual((cool["target_nozzle_temp"], cool["target_bed_temp"]), (0.0, 0.0))
        # A job brings its own targets; a change made during it is shown until the job reports a new one
        send("temp", heater="nozzle", value=200)
        job = {"settings": json.dumps({"target_nozzle_temp": 220})}
        self.assertEqual(poll(200, self.PRINTING, **job), 220.0)
        self.assertEqual(send("temp", heater="nozzle", value=230)["target_nozzle_temp"], 230.0)
        self.assertEqual(poll(221, self.PRINTING, **job), 230.0)
        self.assertEqual(poll(230, self.PRINTING, settings=json.dumps({"target_nozzle_temp": 235})), 235.0)
        self.assertEqual(poll(200), 0.0)

    def test_expired_sign_in_is_not_shown_as_connected(self):
        client = AnycubicCloudClient(token="t")
        seen = []
        from anycubic_orca_plugin.cloud import AnycubicCloudSession
        sess = AnycubicCloudSession(client, 7, on_telemetry_cb=lambda t: (seen.append(t), sess.stop()))
        with mock.patch.object(client, "get_printer_detail", side_effect=AnycubicCloudError("Login expired", code=10001)):
            sess._loop()
        self.assertFalse(seen[0]["connected"])
        self.assertEqual(seen[0]["last_error"], "Login expired")


if __name__ == "__main__":
    unittest.main()
