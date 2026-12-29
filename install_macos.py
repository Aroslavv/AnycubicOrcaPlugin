#!/usr/bin/env python3
"""Installer / uninstaller of the Anycubic plugin for OrcaSlicer 2.5+ (macOS).

macOS counterpart of Install-AnycubicPlugin.ps1 and install_linux.py: the same steps, backups and restore rules.
Do not run it as root: everything is installed for the current user.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime
import json
import os
import pathlib
import plistlib
import re
import shutil
import subprocess
import sys

PLUGIN_VERSION = "2.4.90"
PLUGIN_PREFIX = "anycubic_orca_plugin-"
# Keep equal to $ResetSettingsOlderThan in Install-AnycubicPlugin.ps1 (explained there).
RESET_SETTINGS_OLDER_THAN = ""
WHEEL_NAME = f"{PLUGIN_PREFIX}{PLUGIN_VERSION}-py3-none-any.whl"
ORCA_PROCESS_NAMES = ("orcaslicer", "orca-slicer", "orcaslicer_main")

ROOT = pathlib.Path(__file__).resolve().parent
WHEEL_SRC = ROOT / "dist" / WHEEL_NAME
BRIDGE_SRC = ROOT / "anycubic_oauth_bridge.py"
PROFILES_SRC = ROOT / "profiles"
ORCA_FILAMENTS_SRC = ROOT / "filaments_orca"

SCHEMES = ("acnext", "acnextcn")
BRIDGE_APP_NAME = "Anycubic Sign-In for OrcaSlicer.app"
LEGACY_BRIDGE_APP_NAME = "AnycubicOAuthBridge.app"
BRIDGE_BUNDLE_ID = "io.github.aroslavv.anycubic-orca-oauth-bridge"
LSREGISTER = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
CF_ENCODING_UTF8 = 0x08000100

PLACEHOLDER_RE = r'\{(?=[^{}]*"model"\s*:\s*"Anycubic"\s*[,}])[^{}]*\}'
VENDOR_ENTRY = '{"vendor": "Anycubic", "model": "Anycubic", "nozzle_diameter": "0.4"}'
CONF_SETTINGS = (  # key, original value, new value
    ("use_printer_agents", "false", "true"),
    ("last_print_action", '"export_gcode"', '"print_plate"'),
)


class InstallError(Exception):
    pass


def ok(msg: str) -> None:
    print(f"[OK]   {msg}")


def info(msg: str) -> None:
    print(f"[INFO] {msg}")


def app_support_home() -> pathlib.Path:
    return pathlib.Path.home() / "Library" / "Application Support"


def remove(path: pathlib.Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def write_text(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def read_text(path: pathlib.Path) -> str:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def applescript_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def usable_python() -> str:
    candidate = shutil.which("python3")
    if candidate:
        if candidate == "/usr/bin/python3":
            xc = subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=5, check=False)
            if xc.returncode != 0:
                return sys.executable
        res = subprocess.run([candidate, "-c", ""], capture_output=True, timeout=5, check=False)
        if res.returncode == 0:
            return candidate
    return sys.executable


# ---------------------------------------------------------------- acnext:// handler


class _LaunchServices:
    """Thin ctypes wrapper around macOS CoreServices URL scheme APIs."""

    def __init__(self) -> None:
        self._cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        self._cs = ctypes.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
        self._cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        self._cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        self._cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        self._cf.CFStringGetCString.restype = ctypes.c_bool
        self._cf.CFRelease.argtypes = [ctypes.c_void_p]
        self._cf.CFRelease.restype = None
        self._cs.LSCopyDefaultHandlerForURLScheme.argtypes = [ctypes.c_void_p]
        self._cs.LSCopyDefaultHandlerForURLScheme.restype = ctypes.c_void_p
        self._cs.LSSetDefaultHandlerForURLScheme.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self._cs.LSSetDefaultHandlerForURLScheme.restype = ctypes.c_int32

    def _cfstr(self, text: str) -> int:
        ref = self._cf.CFStringCreateWithCString(None, text.encode("utf-8"), CF_ENCODING_UTF8)
        if not ref:
            raise OSError(f"CFStringCreateWithCString failed for {text!r}")
        return ref

    def get_default(self, scheme: str) -> str | None:
        s_ref = self._cfstr(scheme)
        try:
            h_ref = self._cs.LSCopyDefaultHandlerForURLScheme(s_ref)
            if not h_ref:
                return None
            try:
                buf = ctypes.create_string_buffer(1024)
                if not self._cf.CFStringGetCString(h_ref, buf, len(buf), CF_ENCODING_UTF8):
                    return None
                return buf.value.decode("utf-8") or None
            finally:
                self._cf.CFRelease(h_ref)
        finally:
            self._cf.CFRelease(s_ref)

    def set_default(self, scheme: str, bundle_id: str) -> None:
        s_ref = self._cfstr(scheme)
        b_ref = self._cfstr(bundle_id)
        try:
            self._cs.LSSetDefaultHandlerForURLScheme(s_ref, b_ref)
        finally:
            self._cf.CFRelease(s_ref)
            self._cf.CFRelease(b_ref)


class UriHandler:
    """Registers an AppleEvent background app bundle for acnext:// and acnextcn:// in macOS LaunchServices."""

    def __init__(self, schemes: tuple[str, ...] = SCHEMES, bundle_id: str = BRIDGE_BUNDLE_ID) -> None:
        self.schemes = schemes
        self.bundle_id = bundle_id
        self.dir = app_support_home() / "anycubic-orca-plugin"
        self.bridge = self.dir / "anycubic_oauth_bridge.py"
        self.state_file = self.dir / "handlers.json"  # also read by the bridge
        self.app = self.dir / BRIDGE_APP_NAME
        self.legacy_app = self.dir / LEGACY_BRIDGE_APP_NAME
        test_ls = os.environ.get("ANYCUBIC_TEST_LS_STATE", "").strip()
        self._test_ls_file = pathlib.Path(test_ls) if test_ls else None
        self._ls: _LaunchServices | None = None

    def _core_ls(self) -> _LaunchServices | None:
        if self._test_ls_file is not None or sys.platform != "darwin":
            return None
        if self._ls is None:
            try:
                self._ls = _LaunchServices()
            except OSError:
                return None
        return self._ls

    def _read_test_ls(self) -> dict[str, str]:
        if self._test_ls_file and self._test_ls_file.is_file():
            try:
                data = json.loads(read_text(self._test_ls_file))
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items() if v}
            except (OSError, ValueError):
                pass
        return {}

    def _write_test_ls(self, mapping: dict[str, str]) -> None:
        if self._test_ls_file is not None:
            write_text(self._test_ls_file, json.dumps(mapping, indent=2) + "\n")

    def _get(self, scheme: str) -> str | None:
        if self._test_ls_file is not None:
            return self._read_test_ls().get(scheme)
        ls = self._core_ls()
        return ls.get_default(scheme) if ls is not None else None

    def _set(self, scheme: str, bundle_id: str | None) -> None:
        if self._test_ls_file is not None:
            mapping = self._read_test_ls()
            if bundle_id:
                mapping[scheme] = bundle_id
            else:
                mapping.pop(scheme, None)
            self._write_test_ls(mapping)
            return
        ls = self._core_ls()
        if ls is not None and bundle_id:
            ls.set_default(scheme, bundle_id)

    def _state(self) -> dict:
        try:
            state = json.loads(read_text(self.state_file))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _is_ours(bundle_id: str | None, ours: str) -> bool:
        return bool(bundle_id) and bundle_id.lower() == ours.lower()

    def _build_app(self, python: str) -> None:
        if self.legacy_app.exists():
            self._lsregister(unregister=True, app_path=self.legacy_app)
            remove(self.legacy_app)
        remove(self.app)
        self.dir.mkdir(parents=True, exist_ok=True)
        script = (
            "on run\n"
            "end run\n"
            "on open location this_URL\n"
            f"    do shell script quoted form of {applescript_quote(python)} & \" \" "
            f"& quoted form of {applescript_quote(str(self.bridge))} & \" \" & quoted form of this_URL\n"
            "end open location\n"
        )
        osacompile = pathlib.Path("/usr/bin/osacompile")
        if osacompile.is_file():
            res = subprocess.run([str(osacompile), "-o", str(self.app)],
                                 input=script, text=True, capture_output=True, timeout=30, check=False)
            if res.returncode != 0:
                raise InstallError(f"Could not build {BRIDGE_APP_NAME}: {(res.stderr or res.stdout).strip()}")
            info_path = self.app / "Contents" / "Info.plist"
            with open(info_path, "rb") as f:
                plist = plistlib.load(f)
        elif self._test_ls_file is not None:
            info_path = self.app / "Contents" / "Info.plist"
            info_path.parent.mkdir(parents=True, exist_ok=True)
            plist = {"CFBundlePackageType": "APPL"}
        else:
            raise InstallError("/usr/bin/osacompile was not found. Run this installer on macOS.")

        plist["CFBundleIdentifier"] = self.bundle_id
        plist["CFBundleName"] = "Anycubic sign-in for OrcaSlicer"
        plist["CFBundleDisplayName"] = "Anycubic sign-in for OrcaSlicer"
        plist["CFBundleShortVersionString"] = PLUGIN_VERSION
        plist["CFBundleVersion"] = PLUGIN_VERSION
        plist["LSUIElement"] = True
        plist["OSAAppletShowStartupScreen"] = False
        plist["CFBundleURLTypes"] = [{
            "CFBundleURLName": "Anycubic Cloud Sign-In",
            "CFBundleTypeRole": "Viewer",
            "CFBundleURLSchemes": list(self.schemes),
        }]
        with open(info_path, "wb") as f:
            plistlib.dump(plist, f)

        codesign = pathlib.Path("/usr/bin/codesign")
        if osacompile.is_file() and codesign.is_file():
            # Updating Info.plist invalidates osacompile's ad-hoc seal on Apple Silicon; re-sign ad-hoc.
            subprocess.run([str(codesign), "--force", "--sign", "-", str(self.app)],
                           capture_output=True, timeout=30, check=False)

    def _lsregister(self, unregister: bool = False, app_path: pathlib.Path | None = None) -> None:
        if self._test_ls_file is not None or not pathlib.Path(LSREGISTER).is_file():
            return
        flag = "-u" if unregister else "-f"
        try:
            subprocess.run([LSREGISTER, flag, str(app_path or self.app)], capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            pass

    def install(self) -> None:
        state = self._state()
        for scheme in self.schemes:
            if scheme in state:
                info(f"Backup of the {scheme}:// handler already exists - keeping it unchanged")
                continue
            current = self._get(scheme)
            entry = None if self._is_ours(current, self.bundle_id) else current
            state[scheme] = {"entry": entry, "forward": entry or ""}
        write_text(self.state_file, json.dumps(state, indent=2) + "\n")
        shutil.copyfile(BRIDGE_SRC, self.bridge)
        self._build_app(usable_python())
        self._lsregister(unregister=False)
        for scheme in self.schemes:
            self._set(scheme, self.bundle_id)
        ok("Registered Anycubic Cloud sign-in bridge (acnext:// -> OrcaSlicer)")

    def uninstall(self) -> None:
        state = self._state()
        had_install = bool(state) or self.app.exists() or self.dir.exists()
        current_by_scheme = {scheme: self._get(scheme) for scheme in self.schemes}
        for app in (self.app, self.legacy_app):
            if app.exists():
                self._lsregister(unregister=True, app_path=app)
                remove(app)
        remove(self.dir)
        for scheme in self.schemes:
            current = current_by_scheme[scheme]
            if current is None:
                continue
            if not self._is_ours(current, self.bundle_id):
                if had_install:
                    info(f"The {scheme}:// handler was changed by another program - leaving it unchanged")
                continue
            previous = (state.get(scheme) or {}).get("entry")
            self._set(scheme, previous)
            ok(f"Restored previous {scheme}:// handler" if previous else f"Removed the {scheme}:// handler")


# ---------------------------------------------------------------- OrcaSlicer data folder


def version_tuple(text: object) -> tuple[int, ...]:
    text = str(text)
    return tuple(int(x) for x in text.split(".")) if re.fullmatch(r"\d+(\.\d+)*", text) else (0,)


class OrcaData:
    """One OrcaSlicer data folder (~/Library/Application Support/OrcaSlicer or portable data_dir)."""

    def __init__(self, root: pathlib.Path) -> None:
        self.root = root
        self.plugins = root / "orca_plugins"
        self.plugin_cfg = self.plugins / "config.json"
        self.system = root / "system"
        self.cache = self.system / "Anycubic.opc"  # OrcaSlicer builds it from the profiles
        self.conf = root / "OrcaSlicer.conf"
        self.backup = root / "anycubic_plugin_backup"
        self.filament_choice = self.backup / "filaments.choice"
        # Full copies of the data folder. Next to it, so that they survive deleting the OrcaSlicer folder.
        real = root.resolve()
        self.full_backups = real.with_name(real.name + "_anycubic_backup")

    # ---- full backup

    def _full_backups(self, kind: str) -> list[pathlib.Path]:
        """Oldest first: the names end with the date and time."""
        if not self.full_backups.is_dir():
            return []
        return sorted(p for p in self.full_backups.iterdir()
                      if p.is_dir() and re.fullmatch(rf"{kind}_\d{{8}}-\d{{9}}", p.name))

    def _new_backup_path(self, kind: str) -> pathlib.Path:
        return self.full_backups / f"{kind}_{datetime.datetime.now().strftime('%Y%m%d-%H%M%S%f')[:-3]}"

    @staticmethod
    def _copy_data(src: pathlib.Path, dst: pathlib.Path) -> None:
        def skip(folder: str, names: list[str]) -> list[str]:
            top = pathlib.Path(folder) == src
            return [n for n in names if top and n in ("log", "OrcaSlicer.conf.lock", "user.lock")]
        shutil.copytree(src, dst, symlinks=True, ignore=skip)

    def backup_all(self) -> None:
        root = self.root.resolve()
        if not root.is_dir() or not any(root.iterdir()):
            return  # OrcaSlicer has not been started yet
        target = self._new_backup_path("before-update" if self.installed() else "before-install")
        partial = self.full_backups / "incomplete"
        try:
            self.full_backups.mkdir(parents=True, exist_ok=True)
            remove(partial)
            self._copy_data(root, partial)
            partial.rename(target)
        except OSError as e:  # shutil.Error is an OSError
            raise InstallError(f"The backup of the OrcaSlicer settings failed, nothing was changed in {root}: {e} "
                               "(--skip-backup installs without it)") from e
        ok(f"Backed up all OrcaSlicer settings to: {target}")
        # Only the newest copy made by updates is kept; copies from before an install are never deleted
        for old in self._full_backups("before-update")[:-1]:
            remove(old)

    def restore_all(self) -> bool:
        """Bring back the state from before the install (or the last update). False: there is no backup."""
        found = self._full_backups("before-install") or self._full_backups("before-update")
        if not found:
            return False
        root = self.root.resolve()
        if root.exists():
            kept = self._new_backup_path("before-restore")
            root.rename(kept)
            ok(f"Kept the current settings in: {kept}")
        self._copy_data(found[-1], root)
        ok(f"Restored: {found[-1]}")
        return True

    # ---- plugin and its settings

    def installed(self) -> list[pathlib.Path]:
        if not self.plugins.is_dir():
            return []
        return [p for p in sorted(self.plugins.iterdir()) if p.is_dir() and p.name.startswith(PLUGIN_PREFIX)]

    def _load_cfg(self) -> dict | None:
        if not self.plugin_cfg.is_file():
            return None
        try:
            doc = json.loads(self.plugin_cfg.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            info(f"Cannot read {self.plugin_cfg} - skipping")
            return None
        return doc if isinstance(doc, dict) and isinstance(doc.get("config"), list) else None

    def _save_cfg(self, doc: dict) -> None:
        write_text(self.plugin_cfg, json.dumps(doc, indent=4, ensure_ascii=False))

    @staticmethod
    def _key(entry: object) -> str:
        return str(entry.get("plugin_key", "")) if isinstance(entry, dict) else ""

    def remove_settings(self) -> None:
        doc = self._load_cfg()
        if not doc:
            return
        keep = [e for e in doc["config"] if not self._key(e).startswith(PLUGIN_PREFIX)]
        if len(keep) != len(doc["config"]):
            doc["config"] = keep
            self._save_cfg(doc)
            ok("Removed saved plugin configuration (including the Anycubic Cloud session)")

    def move_settings(self, installed_keys: list[str]) -> None:
        """OrcaSlicer keys settings by plugin version: carry them over from the version being replaced."""
        doc = self._load_cfg()
        ours = [e for e in doc["config"] if self._key(e).startswith(PLUGIN_PREFIX)] if doc else []
        if not ours:
            return
        new_key = WHEEL_NAME[:-len(".whl")]
        keys = list(dict.fromkeys(self._key(e) for e in ours))
        old_key = next((k for k in keys if k in installed_keys), None) or max(
            keys, key=lambda k: version_tuple(k[len(PLUGIN_PREFIX):].split("-")[0]))
        moved = [e for e in ours if self._key(e) == old_key]
        if RESET_SETTINGS_OLDER_THAN:
            limit = version_tuple(RESET_SETTINGS_OLDER_THAN)
            if any(version_tuple(e.get("plugin_version", "")) < limit for e in moved):
                self.remove_settings()
                info("This version needs new settings - sign in to Anycubic Cloud again")
                return
        if old_key == new_key:
            return
        for e in moved:
            e["plugin_key"] = new_key
        doc["config"] = [e for e in doc["config"] if not self._key(e).startswith(PLUGIN_PREFIX)] + moved
        self._save_cfg(doc)
        ok("Kept plugin settings (including the Anycubic Cloud sign-in)")

    def install_plugin(self, reset_settings: bool) -> None:
        permissions = {
            "fs_read": [], "fs_readwrite": [], "network_http": [], "network_socket": [],
            "process": [], "threading": False, "events": [], "full_access": False,
        }
        installed_keys = []
        for old in self.installed():
            installed_keys.append(old.name[:-len(".whl")] if old.name.endswith(".whl") else old.name)
            try:  # permissions granted earlier (also to an older version) are kept
                state = json.loads((old / ".install_state.json").read_text(encoding="utf-8-sig"))
                permissions = state.get("permissions") or permissions
            except (OSError, ValueError, AttributeError):
                pass
            remove(old)
        target = self.plugins / WHEEL_NAME
        target.mkdir(parents=True)
        shutil.copyfile(WHEEL_SRC, target / WHEEL_NAME)
        write_text(target / ".install_state.json", json.dumps({
            "installed_from": "local",
            "installed_version": PLUGIN_VERSION,
            "plugin_name": "anycubic-orca-plugin",
            "enabled": True,
            "permissions": permissions,
            "capabilities": [
                {"Anycubic Printer Agent": True},
                {"Anycubic Workbench": True},
                {"Anycubic Cloud Login": True},
                {"Anycubic Bed Assets": True},
            ],
        }, indent=4))
        ok(f"Installed plugin to: {target}")
        if reset_settings:
            self.remove_settings()
        else:
            self.move_settings(installed_keys)

    # ---- profiles

    def saved_filament_choice(self) -> str:
        choice = read_text(self.filament_choice).strip() if self.filament_choice.is_file() else ""
        return choice if choice in ("anycubic", "orca") else ""

    def install_profiles(self, filaments: str) -> None:
        marker = self.backup / "profiles.state"
        json_file, folder = self.system / "Anycubic.json", self.system / "Anycubic"
        if marker.is_file():
            info("Backup of the Anycubic profiles already exists - keeping it unchanged")
        else:
            self.backup.mkdir(parents=True, exist_ok=True)
            state = "absent"
            if json_file.is_file():
                shutil.copyfile(json_file, self.backup / "Anycubic.json")
                if folder.is_dir():
                    remove(self.backup / "Anycubic")
                    shutil.copytree(folder, self.backup / "Anycubic")
                state = "saved"
            if self.cache.is_file():
                shutil.copyfile(self.cache, self.backup / self.cache.name)
            write_text(marker, state + "\n")
            ok(f"Recorded pre-install state of the Anycubic profiles ({state})")
        self.system.mkdir(parents=True, exist_ok=True)
        remove(folder)
        remove(self.cache)
        shutil.copyfile(PROFILES_SRC / "Anycubic.json", json_file)
        shutil.copytree(PROFILES_SRC / "Anycubic", folder)
        if filaments == "orca":
            shutil.copytree(ORCA_FILAMENTS_SRC, folder / "filament", dirs_exist_ok=True)
        write_text(self.filament_choice, filaments + "\n")
        ok(f"Installed Anycubic printer profiles to: {self.system}")
        if filaments == "orca":
            ok("Filament settings: OrcaSlicer's own (to change: --filaments anycubic)")
        else:
            ok("Filament settings: corrected Anycubic values (to change: --filaments orca)")

    def restore_profiles(self) -> None:
        marker = self.backup / "profiles.state"
        if not marker.is_file():
            return
        json_file, folder = self.system / "Anycubic.json", self.system / "Anycubic"
        remove(folder)
        remove(json_file)
        remove(self.cache)  # OrcaSlicer has rebuilt it from the plugin profiles
        if (self.backup / self.cache.name).is_file():
            shutil.copyfile(self.backup / self.cache.name, self.cache)
        if read_text(marker).strip() == "saved":
            shutil.copyfile(self.backup / "Anycubic.json", json_file)
            if (self.backup / "Anycubic").is_dir():
                shutil.copytree(self.backup / "Anycubic", folder)
            ok("Restored original Anycubic profiles")
        else:
            ok("Removed plugin profiles - OrcaSlicer restores its bundled Anycubic profiles on next start")
        for name in ("Anycubic.json", "Anycubic", self.cache.name, "profiles.state"):
            remove(self.backup / name)

    # ---- OrcaSlicer.conf

    def _replace_conf(self, restore: bool) -> bool:
        text = original = read_text(self.conf)
        for key, old, new in CONF_SETTINGS:
            marker = self.backup / f"conf_{key}.prev"
            if restore and not marker.is_file():
                continue
            src, dst = (new, old) if restore else (old, new)
            text, count = re.subn(rf'"{key}"\s*:\s*{re.escape(src)}', lambda _: f'"{key}": {dst}', text)
            if count and not restore and not marker.is_file():
                write_text(marker, old + "\n")
        if text != original:
            write_text(self.conf, text)
        return text != original

    def enable_vendor(self) -> None:
        """At every start OrcaSlicer deletes the profiles of vendors that OrcaSlicer.conf does not list.

        List Anycubic with a placeholder model. The setup wizard still opens and replaces it with the chosen printer.
        """
        text = read_text(self.conf)
        if re.search(r'"vendor"\s*:\s*"Anycubic"', text):
            return
        new, count = re.subn(r'("models"\s*:\s*\[)(\s*\])?',
                             lambda m: m[1] + VENDOR_ENTRY + ("]" if m[2] else ","), text, count=1)
        if not count:
            new = re.sub(r"\{", lambda _: '{\n    "models": [' + VENDOR_ENTRY + "],", text, count=1)
        write_text(self.conf, new)
        ok("Enabled the Anycubic printers in OrcaSlicer")

    def update_conf(self) -> None:
        if not self.conf.is_file():  # OrcaSlicer has not been started yet
            write_text(self.conf, json.dumps({"app": {k: json.loads(old) for k, old, _ in CONF_SETTINGS}}, indent=4) + "\n")
        if self._replace_conf(restore=False):
            ok("Updated OrcaSlicer.conf (use_printer_agents, default action 'Print plate')")

    def restore_conf(self) -> None:
        if self.conf.is_file():
            text = read_text(self.conf)
            new = re.sub(rf",\s*{PLACEHOLDER_RE}|{PLACEHOLDER_RE}\s*,?", "", text)
            if new != text:
                write_text(self.conf, new)
        if self.conf.is_file() and self._replace_conf(restore=True):
            ok("Restored previous settings in OrcaSlicer.conf")
        for marker in self.backup.glob("conf_*.prev"):
            marker.unlink()

    # ----

    def uninstall(self, skip_profiles: bool) -> None:
        dirs = self.installed()
        for d in dirs:
            remove(d)
            ok(f"Removed plugin: {d}")
        if not dirs:
            info(f"Plugin was not installed in: {self.plugins}")
        self.remove_settings()
        if not skip_profiles:
            self.restore_profiles()
        self.restore_conf()
        remove(self.filament_choice)
        if self.backup.is_dir() and not any(self.backup.iterdir()):
            self.backup.rmdir()


def orca_data_dirs(custom: str) -> list[pathlib.Path]:
    if custom:
        return [pathlib.Path(custom).expanduser().resolve()]
    home = pathlib.Path.home()
    native = app_support_home() / "OrcaSlicer"
    found = [native]
    # Portable macOS build: "data_dir" next to OrcaSlicer.app (see OrcaSlicer GUI_App::init_app_config).
    for apps_dir in (home / "Applications", pathlib.Path("/Applications")):
        if (apps_dir / "OrcaSlicer.app").is_dir():
            portable = apps_dir / "data_dir"
            if any((portable / n).exists() for n in ("OrcaSlicer.conf", "orca_plugins", "system")):
                found.append(portable)
    unique = {d.resolve(): d for d in found if d.is_dir() and os.access(d, os.W_OK)}
    return list(unique.values()) or [native]


def ask_filaments(targets: list[OrcaData]) -> str:
    """The saved answer, or ask. Without a terminal: the corrected values."""
    saved = next(filter(None, (t.saved_filament_choice() for t in targets)), "")
    if saved or not sys.stdin or not sys.stdin.isatty():
        return saved or "anycubic"
    print("\nThe filament profiles of OrcaSlicer differ from Anycubic's (e.g. PETG at 250 instead of 230 C).\n"
          "Your own profiles are not overwritten; the printer connection works with both choices.")
    try:
        answer = input("Use the corrected Anycubic filament settings? [Y/n]: ")
    except EOFError:
        answer = ""
    return "orca" if answer.strip().lower().startswith("n") else "anycubic"


def orca_is_running() -> bool:
    ps = pathlib.Path("/bin/ps")
    if not ps.is_file():
        return False
    try:
        res = subprocess.run([str(ps), "-axo", "comm="], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    for line in res.stdout.splitlines():
        name = pathlib.Path(line.strip()).name.lower()
        if name in ORCA_PROCESS_NAMES:
            return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Anycubic plugin installer for OrcaSlicer 2.5+ (macOS)")
    ap.add_argument("--uninstall", action="store_true", help="remove the plugin and restore the previous settings")
    ap.add_argument("--restore-backup", action="store_true",
                    help="bring back all OrcaSlicer settings from before the plugin was installed "
                         "(or before its last update); the current ones are kept next to the backup")
    ap.add_argument("--skip-backup", action="store_true", help="install without the full backup")
    ap.add_argument("--filaments", choices=("anycubic", "orca"), default="",
                    help="corrected Anycubic filament values or OrcaSlicer's own (default: ask once and remember)")
    ap.add_argument("--reset-settings", action="store_true",
                    help="install with empty plugin settings (sign in to Anycubic Cloud again)")
    ap.add_argument("--skip-profiles", action="store_true", help="do not install / restore the printer profiles")
    ap.add_argument("--skip-uri-handler", action="store_true", help="do not register / restore the acnext:// handler")
    ap.add_argument("--force", action="store_true", help="skip the check whether OrcaSlicer is running")
    ap.add_argument("--orca-data-dir", default="", metavar="DIR",
                    help="other OrcaSlicer data folder (the acnext:// handler is then left untouched)")
    args = ap.parse_args()

    try:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            raise InstallError("Run this script as your normal user, without sudo.")
        if not args.force and orca_is_running():
            raise InstallError("OrcaSlicer is running. Close it and run this script again.")
        targets = [OrcaData(d) for d in orca_data_dirs(args.orca_data_dir)]
        for t in targets:
            info(f"OrcaSlicer data folder: {t.root}")
        manage_uri = not args.skip_uri_handler and not args.orca_data_dir
        if args.restore_backup:
            print("=== Restoring the OrcaSlicer settings ===")
            if not any([t.restore_all() for t in targets]):
                raise InstallError("No backup found in: " + ", ".join(str(t.full_backups) for t in targets))
            if manage_uri and not any(t.installed() for t in targets):
                UriHandler().uninstall()
            print("\nOrcaSlicer settings restored.")
            return 0
        if args.uninstall:
            print("=== Uninstalling Anycubic OrcaSlicer Plugin ===")
            for t in targets:
                t.uninstall(args.skip_profiles)
            if manage_uri:
                UriHandler().uninstall()
            print("\nUninstall complete.")
            return 0

        print(f"=== Anycubic plugin {PLUGIN_VERSION} installer for OrcaSlicer 2.5+ ===")
        if not WHEEL_SRC.is_file():
            raise InstallError(f"Plugin file not found: {WHEEL_SRC}")
        with_profiles = not args.skip_profiles and (PROFILES_SRC / "Anycubic.json").is_file()
        filaments = (args.filaments or ask_filaments(targets)) if with_profiles else ""
        if not args.skip_backup:
            for t in targets:
                t.backup_all()
        for t in targets:
            t.install_plugin(args.reset_settings)
            t.update_conf()
            if with_profiles:
                t.install_profiles(filaments)
                t.enable_vendor()
        if manage_uri:
            UriHandler().install()
        print("\nInstallation completed successfully!\n"
              "1. Start OrcaSlicer and accept the plugin permissions.\n"
              "2. Select your Anycubic printer.\n"
              "3. 'Anycubic Workbench' tab: 'Sign In with Browser' (Cloud) or 'Scan LAN'.")
        return 0
    except (InstallError, OSError) as e:
        print(f"\n[ERROR] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
