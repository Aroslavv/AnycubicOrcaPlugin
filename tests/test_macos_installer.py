#!/usr/bin/env python3
"""Tests of the macOS installer (install_macos.py) and sign-in bridge (anycubic_oauth_bridge.py)."""

from __future__ import annotations

import json
import os
import pathlib
import plistlib
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

sys.modules["orca"] = None

import install_linux as linux_inst
import install_macos as inst
from anycubic_orca_plugin.cloud import OAuthCallbackServer, browser_launcher_executable

NEW_KEY = inst.WHEEL_NAME[: -len(".whl")]
DEFAULT_CONF = (
    '{\n    "app": {\n        "use_printer_agents": false,\n        "last_print_action": "export_gcode"\n    },\n'
    '    "models": [\n        {\n            "vendor": "Anycubic"\n        }\n    ]\n}\n'
)


def entry(version: str, token: str, prefix: str = inst.PLUGIN_PREFIX) -> dict:
    return {"plugin_key": f"{prefix}{version}-py3-none-any", "plugin_version": version,
            "cap_config": {"cloud_token": token, "name": "Ż <S1>"}}


class MacOSInstallerTest(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = pathlib.Path(td.name) / "home dir"
        self.app_support = self.home / "Library" / "Application Support"
        self.orca = self.app_support / "OrcaSlicer"
        self.orca.mkdir(parents=True)
        self.ls_state = pathlib.Path(td.name) / "ls_handlers.json"
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "ANYCUBIC_TEST_LS_STATE": str(self.ls_state),
        }

    def run_installer(self, *args: str, script: pathlib.Path = ROOT / "install_macos.py") -> str:
        res = subprocess.run([sys.executable, str(script), "--force", *args],
                             stdin=subprocess.DEVNULL, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout

    def write_cfg(self, *entries: dict) -> pathlib.Path:
        cfg = self.orca / "orca_plugins/config.json"
        cfg.parent.mkdir(exist_ok=True)
        cfg.write_text(json.dumps({"config": entries}, ensure_ascii=False), encoding="utf-8")
        return cfg

    def test_versions_match_windows_and_linux_installers(self):
        ps1 = (ROOT / "Install-AnycubicPlugin.ps1").read_text(encoding="utf-8")
        for name, value in (("PluginVersion", inst.PLUGIN_VERSION),
                            ("ResetSettingsOlderThan", inst.RESET_SETTINGS_OLDER_THAN)):
            self.assertEqual(re.search(rf'^\${name}\s*=\s*"([^"]*)"', ps1, re.M).group(1), value)
        self.assertEqual(linux_inst.PLUGIN_VERSION, inst.PLUGIN_VERSION)
        self.assertEqual(linux_inst.RESET_SETTINGS_OLDER_THAN, inst.RESET_SETTINGS_OLDER_THAN)

    def test_browser_launcher_on_macos(self):
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual(browser_launcher_executable(), "/usr/bin/open")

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
        self.ls_state.write_text(json.dumps({"acnext": "com.anycubic.slicernext"}), encoding="utf-8")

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

        bridge_dir = self.app_support / "anycubic-orca-plugin"
        info_plist = bridge_dir / inst.BRIDGE_APP_NAME / "Contents" / "Info.plist"
        self.assertTrue(info_plist.is_file())
        with open(info_plist, "rb") as f:
            plist = plistlib.load(f)
        self.assertEqual(plist["CFBundleIdentifier"], inst.BRIDGE_BUNDLE_ID)
        self.assertTrue(plist["LSUIElement"])
        self.assertEqual(plist["CFBundleURLTypes"][0]["CFBundleURLSchemes"], list(inst.SCHEMES))
        ls_now = json.loads(self.ls_state.read_text())
        for scheme in inst.SCHEMES:
            self.assertEqual(ls_now[scheme], inst.BRIDGE_BUNDLE_ID)
        handlers = json.loads((bridge_dir / "handlers.json").read_text())
        self.assertEqual(handlers["acnext"]["forward"], "com.anycubic.slicernext")
        self.assertEqual(handlers["acnextcn"]["forward"], "")

        for _ in range(2):  # the second uninstall is a harmless no-op
            self.run_installer("--uninstall")
            self.assertFalse(plugin.exists())
            self.assertEqual(conf.read_bytes().decode(), DEFAULT_CONF)
            self.assertEqual((system / "Anycubic.json").read_text(), '{"version":"old"}')
            self.assertEqual((system / "Anycubic.opc").read_text(), "stock cache")
            self.assertEqual([p.name for p in (system / "Anycubic").iterdir()], ["original.txt"])
            self.assertEqual(json.loads(self.ls_state.read_text()), {"acnext": "com.anycubic.slicernext"})
            self.assertFalse((self.orca / "anycubic_plugin_backup").exists())
            self.assertFalse(bridge_dir.exists())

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
        backups = self.app_support / "OrcaSlicer_anycubic_backup"
        self.assertEqual([p.name.split("_")[0] for p in sorted(backups.iterdir())], ["before-install", "before-update"])
        (self.orca / "user/default/filament/Mój PETG.json").write_text("changed")
        changed = tree(self.orca)
        self.run_installer("--restore-backup")
        self.assertEqual(tree(self.orca), before)
        self.assertEqual(tree(next(backups.glob("before-restore_*"))), changed)
        self.assertEqual(json.loads(self.ls_state.read_text()), {})

        # A failed backup must stop the installation before anything changes
        shutil.rmtree(backups)
        backups.write_text("not a folder")
        res = subprocess.run([sys.executable, str(ROOT / "install_macos.py"), "--force"],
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
        self.ls_state.write_text(json.dumps({"acnext": "com.other.program", "acnextcn": inst.BRIDGE_BUNDLE_ID}))
        self.run_installer("--uninstall", "--skip-profiles")
        self.assertEqual(json.loads(self.ls_state.read_text()), {"acnext": "com.other.program"})

    def test_portable_and_custom_folders(self):
        (self.home / "Applications" / "OrcaSlicer.app").mkdir(parents=True)
        portable = self.home / "Applications" / "data_dir"
        portable.mkdir(parents=True)
        (portable / "OrcaSlicer.conf").write_text(DEFAULT_CONF, encoding="utf-8")
        self.run_installer("--skip-profiles")
        for root in (self.orca, portable):
            self.assertTrue((root / "orca_plugins" / inst.WHEEL_NAME).is_dir())
        self.run_installer("--uninstall", "--skip-profiles")

        custom = self.home / "custom"
        self.run_installer("--skip-profiles", "--orca-data-dir", str(custom))
        self.assertTrue((custom / "orca_plugins" / inst.WHEEL_NAME).is_dir())
        self.assertFalse((self.orca / "orca_plugins" / inst.WHEEL_NAME).exists())
        self.assertFalse((self.app_support / "anycubic-orca-plugin").exists())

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
        source = (ROOT / "install_macos.py").read_text(encoding="utf-8")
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
                script = pkg / "install_macos.py"
                script.write_text(source.replace(line, f'RESET_SETTINGS_OLDER_THAN = "{limit}"'), encoding="utf-8")
                cfg = self.write_cfg(entry(version, "t"), other)
                self.run_installer("--skip-profiles", "--skip-uri-handler", *extra, script=script)
                after = json.loads(cfg.read_text(encoding="utf-8"))["config"]
                self.assertIn(other, after)
                self.assertEqual(len(after), 2 if kept else 1)

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS")
    def test_shell_wrapper_runs_installer(self):
        res = subprocess.run(["/bin/sh", str(ROOT / "install-macos.sh"), "--force", "--skip-profiles"],
                             stdin=subprocess.DEVNULL, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((self.orca / "orca_plugins" / inst.WHEEL_NAME).is_dir())
        res = subprocess.run(["/bin/sh", str(ROOT / "install-macos.sh"), "--force", "--uninstall", "--skip-profiles"],
                             stdin=subprocess.DEVNULL, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse((self.orca / "orca_plugins" / inst.WHEEL_NAME).exists())

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS /bin/ps")
    def test_refuses_to_run_while_orca_is_open(self):
        fake = self.home / "OrcaSlicer"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.symlink_to("/bin/sleep")
        with subprocess.Popen([str(fake), "15"]) as orca:
            try:
                res = subprocess.run([sys.executable, str(ROOT / "install_macos.py")], env=self.env,
                                     stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
            finally:
                orca.terminate()
                orca.wait(5)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("OrcaSlicer is running", res.stderr)
        self.assertFalse((self.orca / "orca_plugins").exists())

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS")
    def test_bridge_forwards_other_links(self):
        self.run_installer("--skip-profiles")
        folder = self.app_support / "anycubic-orca-plugin"
        (folder / "handlers.json").write_text('{"acnext": {"entry": "com.prev.app", "forward": "com.prev.app"}}')
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        out = self.home / "out.txt"
        launcher = bin_dir / "open"
        launcher.write_text(f'#!/bin/sh\necho "$@" > "{out}.tmp"; mv "{out}.tmp" "{out}"\n')
        launcher.chmod(0o755)
        env = {**self.env, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
        subprocess.run([sys.executable, str(folder / "anycubic_oauth_bridge.py"), "acnext://open?file=1"],
                       env=env, check=True, timeout=20)
        for _ in range(50):
            if out.exists():
                break
            time.sleep(0.1)
        self.assertEqual(out.read_text().strip(), "-b com.prev.app acnext://open?file=1")

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS LaunchServices")
    def test_live_launchservices_roundtrip_and_appleevent_delivery(self):
        # LaunchServices ignores apps under $TMPDIR, so place the temporary test apps in ~/Library/Application Support.
        real_app_support = pathlib.Path.home() / "Library" / "Application Support"
        suffix = f"{os.getpid()}{random.randint(1000, 9999)}"
        scheme = f"acnextorcatest{suffix}"
        prev_bundle_id = f"io.github.aroslavv.test-prev-{suffix}"
        bridge_bundle_id = f"io.github.aroslavv.test-bridge-{suffix}"
        sandbox = real_app_support / f"anycubic-orca-test-{suffix}"
        prev_app = sandbox / "PrevSlicer.app"
        prev_out = sandbox / "prev_received.txt"
        prev_helper = sandbox / "prev_helper.py"
        fake_home = sandbox / "home"
        ls_plist = pathlib.Path.home() / "Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"

        def cleanup() -> None:
            bridge_app = fake_home / "Library/Application Support/anycubic-orca-plugin" / inst.BRIDGE_APP_NAME
            for app in (bridge_app, prev_app):
                if app.exists():
                    subprocess.run([inst.LSREGISTER, "-u", str(app)], capture_output=True, check=False)
            shutil.rmtree(sandbox, ignore_errors=True)
            if ls_plist.is_file():
                try:
                    with open(ls_plist, "rb") as f:
                        data = plistlib.load(f)
                    before_len = len(data.get("LSHandlers", []))
                    data["LSHandlers"] = [h for h in data.get("LSHandlers", []) if h.get("LSHandlerURLScheme") != scheme]
                    if len(data["LSHandlers"]) != before_len:
                        with open(ls_plist, "wb") as f:
                            plistlib.dump(data, f)
                except OSError:
                    pass

        self.addCleanup(cleanup)
        sandbox.mkdir(parents=True, exist_ok=True)
        prev_helper.write_text(
            f"import pathlib, sys\npathlib.Path({str(prev_out)!r}).write_text(sys.argv[1], encoding='utf-8')\n",
            encoding="utf-8",
        )
        prev_script = (
            "on open location this_URL\n"
            f"    do shell script quoted form of {inst.applescript_quote(sys.executable)} & \" \" "
            f"& quoted form of {inst.applescript_quote(str(prev_helper))} & \" \" & quoted form of this_URL\n"
            "end open location\n"
        )
        subprocess.run(["/usr/bin/osacompile", "-o", str(prev_app)], input=prev_script, text=True, check=True)
        prev_info_path = prev_app / "Contents" / "Info.plist"
        with open(prev_info_path, "rb") as f:
            prev_info = plistlib.load(f)
        prev_info["CFBundleIdentifier"] = prev_bundle_id
        prev_info["LSUIElement"] = True
        prev_info["OSAAppletShowStartupScreen"] = False
        prev_info["CFBundleURLTypes"] = [{"CFBundleURLName": "Test Prev", "CFBundleURLSchemes": [scheme]}]
        with open(prev_info_path, "wb") as f:
            plistlib.dump(prev_info, f)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(prev_app)],
                       check=True, capture_output=True)
        subprocess.run([inst.LSREGISTER, "-f", str(prev_app)], check=True, capture_output=True)

        # PatchBRIDGE_SRC's accepted schemes for our disposable test scheme in the installed copy
        live_env = {k: v for k, v in os.environ.items() if k != "ANYCUBIC_TEST_LS_STATE"}
        with mock.patch.dict(os.environ, {**live_env, "HOME": str(fake_home)}, clear=True):
            handler = inst.UriHandler(schemes=(scheme,), bundle_id=bridge_bundle_id)
            self.assertEqual((handler._get(scheme) or "").lower(), prev_bundle_id.lower())
            handler.install()
            # Allow our disposable test scheme in the installed copy of anycubic_oauth_bridge.py
            bridge_code = handler.bridge.read_text(encoding="utf-8").replace(
                '("acnext", "acnextcn")', f'("acnext", "acnextcn", "{scheme}")'
            )
            handler.bridge.write_text(bridge_code, encoding="utf-8")
            self.assertEqual((handler._get(scheme) or "").lower(), bridge_bundle_id.lower())

            # 1. Login link is delivered through LaunchServices -> AnycubicOAuthBridge.app -> OAuthCallbackServer
            got: list[str] = []
            server = OAuthCallbackServer("st", got.append, timeout_sec=20)
            try:
                server.start()
            except OSError as e:
                self.skipTest(f"port 18923 is in use: {e}")
            login_url = f"{scheme}://login?code=abc123&state=st"
            try:
                subprocess.run(["/usr/bin/open", login_url], check=True, timeout=15)
                server._thread.join(10)
            finally:
                server.stop()
            self.assertEqual(got, [login_url])
            self.assertFalse(prev_out.exists())

            # 2. Non-login link is forwarded to the previous macOS app bundle via open -b
            other_url = f"{scheme}://open?file=42"
            subprocess.run(["/usr/bin/open", other_url], check=True, timeout=15)
            for _ in range(80):
                if prev_out.exists():
                    break
                time.sleep(0.1)
            self.assertTrue(prev_out.exists(), "Previous handler app did not receive forwarded URL")
            self.assertEqual(prev_out.read_text(encoding="utf-8"), other_url)

            # 3. Uninstall restores the previous handler in LaunchServices
            handler.uninstall()
            self.assertEqual((handler._get(scheme) or "").lower(), prev_bundle_id.lower())

    def test_release_zip_is_ready_for_macos(self):
        path = ROOT / "dist" / f"AnycubicOrcaPlugin-{inst.PLUGIN_VERSION}.zip"
        with zipfile.ZipFile(path) as zf:
            top = path.stem
            for name in ("install-macos.sh", "install_macos.py", "anycubic_oauth_bridge.py", "INSTALL-MACOS.txt"):
                self.assertNotIn(b"\r", zf.read(f"{top}/{name}"), name)
            mode = zf.getinfo(f"{top}/install-macos.sh").external_attr >> 16
            self.assertTrue(mode & stat.S_IXUSR)


if __name__ == "__main__":
    unittest.main()
