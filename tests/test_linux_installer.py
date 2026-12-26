#!/usr/bin/env python3
"""Tests of the Linux installer (install_linux.py) and sign-in bridge (anycubic_oauth_bridge.py)."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Debian and Ubuntu desktops install the GNOME screen reader as a Python module that is also called "orca".
# None makes "import orca" fail, so the plugin is tested the same way everywhere.
sys.modules["orca"] = None

import install_linux as inst
from anycubic_orca_plugin.cloud import OAuthCallbackServer

NEW_KEY = inst.WHEEL_NAME[: -len(".whl")]
DEFAULT_CONF = '{\n    "app": {\n        "use_printer_agents": false,\n        "last_print_action": "export_gcode"\n    },\n    "models": [\n        {\n            "vendor": "Anycubic"\n        }\n    ]\n}\n'


def entry(version: str, token: str, prefix: str = inst.PLUGIN_PREFIX) -> dict:
    return {"plugin_key": f"{prefix}{version}-py3-none-any", "plugin_version": version,
            "cap_config": {"cloud_token": token, "name": "Ż <S1>"}}


class LinuxInstallerTest(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = pathlib.Path(td.name) / "home dir"
        self.config = self.home / ".config"
        self.orca = self.config / "OrcaSlicer"
        self.orca.mkdir(parents=True)
        self.mimeapps = self.config / "mimeapps.list"
        self.share = self.home / ".local/share"
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home),
                    "XDG_CONFIG_HOME": str(self.config), "XDG_DATA_HOME": str(self.share)}

    def run_installer(self, *args: str, script: pathlib.Path = ROOT / "install_linux.py") -> str:
        res = subprocess.run([sys.executable, str(script), "--force", *args],
                             stdin=subprocess.DEVNULL, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout

    def write_cfg(self, *entries: dict) -> pathlib.Path:
        cfg = self.orca / "orca_plugins/config.json"
        cfg.parent.mkdir(exist_ok=True)
        cfg.write_text(json.dumps({"config": entries}, ensure_ascii=False), encoding="utf-8")
        return cfg

    def test_versions_match_the_windows_installer(self):
        ps1 = (ROOT / "Install-AnycubicPlugin.ps1").read_text(encoding="utf-8")
        for name, value in (("PluginVersion", inst.PLUGIN_VERSION),
                            ("ResetSettingsOlderThan", inst.RESET_SETTINGS_OLDER_THAN)):
            self.assertEqual(re.search(rf'^\${name}\s*=\s*"([^"]*)"', ps1, re.M).group(1), value)

    def test_roundtrip_restores_everything(self):
        system = self.orca / "system"
        (system / "Anycubic").mkdir(parents=True)
        (system / "Anycubic.json").write_text('{"version":"old"}', encoding="utf-8")
        (system / "Anycubic/original.txt").write_text("stock", encoding="utf-8")
        (system / "Anycubic.opc").write_text("stock cache")
        conf = self.orca / "OrcaSlicer.conf"
        conf.write_bytes(DEFAULT_CONF.encode())
        old = self.orca / "orca_plugins" / f"{inst.PLUGIN_PREFIX}2.0.7-py3-none-any.whl"
        old.mkdir(parents=True)
        (old / ".install_state.json").write_text('{"permissions": {"threading": true}}', encoding="utf-8")
        mime = "[Added Associations]\nx-scheme-handler/acnext=x.desktop;\n\n[Default Applications]\n" \
               "text/html=firefox.desktop\nx-scheme-handler/acnext=AnycubicSlicerNext.desktop\n"
        self.mimeapps.write_bytes(mime.encode())

        for _ in range(2):  # the second run must not overwrite the first backup
            self.run_installer()
        self.assertFalse((system / "Anycubic.opc").exists())
        (system / "Anycubic.opc").write_text("rebuilt by OrcaSlicer from the plugin profiles")
        plugin = self.orca / "orca_plugins" / inst.WHEEL_NAME
        self.assertTrue((plugin / inst.WHEEL_NAME).is_file())
        self.assertFalse(old.exists())
        self.assertTrue(json.loads((plugin / ".install_state.json").read_text())["permissions"]["threading"])
        self.assertIn('"use_printer_agents": true', conf.read_text())
        self.assertIn('"last_print_action": "print_plate"', conf.read_text())
        self.assertTrue((system / "Anycubic/machine").is_dir())
        text = self.mimeapps.read_text()
        for scheme in inst.SCHEMES:
            self.assertEqual(text.count(f"x-scheme-handler/{scheme}={inst.DESKTOP_ID}"), 1)
        handlers = json.loads((self.share / "anycubic-orca-plugin/handlers.json").read_text())
        self.assertEqual(handlers["acnext"]["forward"], "AnycubicSlicerNext.desktop")

        for _ in range(2):  # the second uninstall is a harmless no-op
            self.run_installer("--uninstall")
            self.assertFalse(plugin.exists())
            self.assertEqual(conf.read_bytes().decode(), DEFAULT_CONF)
            self.assertEqual((system / "Anycubic.json").read_text(), '{"version":"old"}')
            self.assertEqual((system / "Anycubic.opc").read_text(), "stock cache")
            self.assertEqual([p.name for p in (system / "Anycubic").iterdir()], ["original.txt"])
            self.assertEqual(self.mimeapps.read_bytes().decode(), mime)
            self.assertFalse((self.orca / "anycubic_plugin_backup").exists())
            self.assertFalse((self.share / "anycubic-orca-plugin").exists())
            self.assertFalse((self.share / "applications" / inst.DESKTOP_ID).exists())

    def test_full_backup_and_restore(self):
        def tree(folder: pathlib.Path) -> dict:
            return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

        for rel, text in {"OrcaSlicer.conf": DEFAULT_CONF, "user/default/filament/Mój PETG.json": "{}",
                          "system/Anycubic.json": "{}", "user/default/log/keep.txt": "x"}.items():
            (self.orca / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.orca / rel).write_text(text, encoding="utf-8")
        before = tree(self.orca)
        (self.orca / "log").mkdir()
        (self.orca / "log/debug.log").write_text("log")
        for _ in range(3):  # one install, two updates
            self.run_installer()
        backups = self.config / "OrcaSlicer_anycubic_backup"
        self.assertEqual([p.name.split("_")[0] for p in sorted(backups.iterdir())], ["before-install", "before-update"])
        (self.orca / "user/default/filament/Mój PETG.json").write_text("changed")
        changed = tree(self.orca)
        self.run_installer("--restore-backup")
        self.assertEqual(tree(self.orca), before)
        self.assertEqual(tree(next(backups.glob("before-restore_*"))), changed)
        self.assertNotIn(inst.DESKTOP_ID, self.mimeapps.read_text())

        # A failed backup must stop the installation before anything changes
        shutil.rmtree(backups)
        backups.write_text("not a folder")
        res = subprocess.run([sys.executable, str(ROOT / "install_linux.py"), "--force"],
                             stdin=subprocess.DEVNULL, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(tree(self.orca), before)
        self.run_installer("--skip-backup")

    def test_filament_choice_is_remembered(self):
        installed = self.orca / "system/Anycubic/filament"
        names = ["Generic PETG @Anycubic.json", "Polymaker/Panchroma PLA @Anycubic Kobra S1.json"]
        for extra, folder in (([], "profiles/Anycubic/filament"), (["--filaments", "orca"], "filaments_orca"),
                              ([], "filaments_orca"), (["--filaments", "anycubic"], "profiles/Anycubic/filament")):
            self.run_installer("--skip-backup", *extra)
            for name in names:
                self.assertEqual((installed / name).read_bytes(), (ROOT / folder / name).read_bytes())
        self.run_installer("--uninstall")
        self.assertFalse((self.orca / "anycubic_plugin_backup").exists())

        class Terminal:
            @staticmethod
            def isatty() -> bool:
                return True

        for answer, choice in (("", "anycubic"), ("t", "anycubic"), ("N", "orca"), ("nie", "orca")):
            with mock.patch.object(sys, "stdin", Terminal()), mock.patch("builtins.input", return_value=answer):
                self.assertEqual(inst.ask_filaments([inst.OrcaData(self.orca)]), choice)

    def test_vendor_is_enabled_without_touching_other_printers(self):
        # At every start OrcaSlicer deletes the profiles of vendors that its settings do not list
        conf = self.orca / "OrcaSlicer.conf"
        k1 = {"vendor": "Creality", "model": "Creality K1", "nozzle_diameter": "0.4"}
        s1 = {"vendor": "Anycubic", "model": "Anycubic Kobra S1", "nozzle_diameter": "0.4"}
        app = {"use_printer_agents": False, "last_print_action": "export_gcode"}
        rest = {"local_machines": {"192.168.1.5": {"access_code": "x"}}, "presets": {"machine": "My K1"}}
        for before in (None, {"app": app}, {"app": app, "models": []}, {"app": app, "models": [k1], **rest},
                       {"app": app, "models": [k1, s1], **rest}):
            with self.subTest(conf=before):
                conf.unlink(missing_ok=True)
                if before:
                    conf.write_text(json.dumps(before, indent=4))
                for _ in range(2):
                    self.run_installer("--skip-uri-handler")
                after = json.loads(conf.read_text())
                self.assertTrue(after["app"]["use_printer_agents"])
                models = (before or {}).get("models", [])
                self.assertEqual([m for m in after["models"] if m in models], models)
                self.assertEqual(len(after["models"]), len(models) + (s1 not in models))
                for key in rest:
                    self.assertEqual(after.get(key), (before or {}).get(key))
                self.run_installer("--uninstall", "--skip-uri-handler")
                restored = json.loads(conf.read_text())
                self.assertEqual({k: v for k, v in restored.items() if v != []},
                                 {k: v for k, v in (before or {"app": app}).items() if v != []})

    def test_uninstall_keeps_handler_changed_by_another_program(self):
        self.run_installer("--skip-profiles")
        changed = self.mimeapps.read_text().replace(f"acnext={inst.DESKTOP_ID}", "acnext=other.desktop")
        self.mimeapps.write_text(changed)
        self.run_installer("--uninstall", "--skip-profiles")
        self.assertIn("x-scheme-handler/acnext=other.desktop", self.mimeapps.read_text())
        self.assertNotIn(inst.DESKTOP_ID, self.mimeapps.read_text())

    def test_flatpak_snap_and_custom_folders(self):
        flatpak = self.home / ".var/app" / inst.FLATPAK_ID / "config/OrcaSlicer"
        snap = self.home / "snap/orcaslicer/current/.config/OrcaSlicer"
        for folder in (flatpak, snap):
            folder.mkdir(parents=True)
        self.run_installer("--skip-profiles")
        for root in (self.orca, flatpak, snap):
            self.assertTrue((root / "orca_plugins" / inst.WHEEL_NAME).is_dir())
        self.run_installer("--uninstall", "--skip-profiles")

        custom = self.home / "custom"
        self.run_installer("--skip-profiles", "--orca-data-dir", str(custom))
        self.assertTrue((custom / "orca_plugins" / inst.WHEEL_NAME).is_dir())
        self.assertFalse((self.orca / "orca_plugins" / inst.WHEEL_NAME).exists())
        self.assertFalse((self.share / "applications" / inst.DESKTOP_ID).exists())

    def test_update_keeps_cloud_sign_in(self):
        other = entry("1.0", "other", prefix="some_other_plugin-")
        for installed, entries, expected in (
            ("2.0.9", [entry("2.0.10", "newer"), other, entry("2.0.9", "installed")], "installed"),
            (None, [entry("2.0.8", "old"), entry("2.0.10", "newest"), other, entry("2.0.9", "mid")], "newest"),
            (inst.PLUGIN_VERSION, [entry(inst.PLUGIN_VERSION, "same"), other], "same"),
        ):
            with self.subTest(installed=installed):
                shutil.rmtree(self.orca / "orca_plugins", ignore_errors=True)
                cfg = self.write_cfg(*entries)
                if installed:
                    (cfg.parent / f"{inst.PLUGIN_PREFIX}{installed}-py3-none-any.whl").mkdir()
                self.run_installer("--skip-profiles", "--skip-uri-handler")
                after = json.loads(cfg.read_text(encoding="utf-8"))["config"]
                source = next(e for e in entries if e["cap_config"]["cloud_token"] == expected)
                self.assertCountEqual(after, [other, {**source, "plugin_key": NEW_KEY}])

    def test_reset_settings(self):
        pkg = self.home / "pkg"
        (pkg / "dist").mkdir(parents=True)
        shutil.copy(inst.WHEEL_SRC, pkg / "dist")
        source = (ROOT / "install_linux.py").read_text(encoding="utf-8")
        line = 'RESET_SETTINGS_OLDER_THAN = ""'
        self.assertEqual(source.count(line), 1)
        other = entry("1.0", "other", prefix="some_other_plugin-")
        for limit, extra, version, kept in (
            ("2.0.10", [], "2.0.9", False),
            ("2.0.10", [], "2.0.10", True),
            ("2.0.10", [], "2.0.11", True),
            ("", ["--reset-settings"], "2.0.11", False),
            ("", ["--reset-settings"], inst.PLUGIN_VERSION, False),
        ):
            with self.subTest(limit=limit, extra=extra, version=version):
                script = pkg / "install_linux.py"
                script.write_text(source.replace(line, f'RESET_SETTINGS_OLDER_THAN = "{limit}"'), encoding="utf-8")
                cfg = self.write_cfg(entry(version, "t"), other)
                self.run_installer("--skip-profiles", "--skip-uri-handler", *extra, script=script)
                after = json.loads(cfg.read_text(encoding="utf-8"))["config"]
                self.assertIn(other, after)
                self.assertEqual(len(after), 2 if kept else 1)

    def test_bridge_delivers_login_link(self):
        got: list[str] = []
        server = OAuthCallbackServer("st", got.append, timeout_sec=20)
        try:
            server.start()
        except OSError as e:
            self.skipTest(f"port 18923 is in use: {e}")
        url = "acnext://login?code=abc123&state=st"
        subprocess.run([sys.executable, str(ROOT / "anycubic_oauth_bridge.py"), url], check=True, timeout=20)
        server._thread.join(5)
        self.assertEqual(got, [url])

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_refuses_to_run_while_orca_is_open(self):
        code = "import sys; open('/proc/self/comm', 'w').write('orcaslicer_main'); print('ok', flush=True); sys.stdin.read()"
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as orca:
            orca.stdout.readline()
            res = subprocess.run([sys.executable, str(ROOT / "install_linux.py")], env=self.env,
                                 capture_output=True, text=True, check=False)
            orca.stdin.close()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("OrcaSlicer is running", res.stderr)
        self.assertFalse((self.orca / "orca_plugins").exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs a Linux launcher")
    def test_bridge_forwards_other_links(self):
        self.run_installer("--skip-profiles")
        folder = self.share / "anycubic-orca-plugin"
        (folder / "handlers.json").write_text('{"acnext": {"entry": null, "forward": "prev.desktop"}}')
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        out = self.home / "out.txt"
        launcher = bin_dir / "gtk-launch"
        launcher.write_text(f'#!/bin/sh\necho "$@" > "{out}.tmp"; mv "{out}.tmp" "{out}"\n')
        launcher.chmod(0o755)
        env = {**self.env, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
        subprocess.run([sys.executable, str(folder / "anycubic_oauth_bridge.py"), "acnext://open?file=1"],
                       env=env, check=True, timeout=20)
        for _ in range(50):
            if out.exists():
                break
            subprocess.run(["sleep", "0.1"], check=True)
        self.assertEqual(out.read_text().strip(), "prev.desktop acnext://open?file=1")

    @unittest.skipUnless(shutil.which("xdg-mime") and shutil.which("desktop-file-validate"), "needs xdg-utils")
    def test_desktop_registers_the_scheme(self):
        self.run_installer("--skip-profiles")
        subprocess.run(["desktop-file-validate", str(self.share / "applications" / inst.DESKTOP_ID)], check=True)
        for scheme in inst.SCHEMES:
            res = subprocess.run(["xdg-mime", "query", "default", f"x-scheme-handler/{scheme}"],
                                 env=self.env, capture_output=True, text=True, check=True)
            self.assertEqual(res.stdout.strip(), inst.DESKTOP_ID)

    def test_release_zip_is_ready_for_linux(self):
        path = ROOT / "dist" / f"AnycubicOrcaPlugin-{inst.PLUGIN_VERSION}.zip"
        with zipfile.ZipFile(path) as zf:
            top = path.stem
            for name in ("install-linux.sh", "install_linux.py", "anycubic_oauth_bridge.py"):
                self.assertNotIn(b"\r", zf.read(f"{top}/{name}"), name)
            mode = zf.getinfo(f"{top}/install-linux.sh").external_attr >> 16
            self.assertTrue(mode & stat.S_IXUSR)


if __name__ == "__main__":
    unittest.main()
