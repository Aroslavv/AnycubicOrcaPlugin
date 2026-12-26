#!/usr/bin/env python3
"""Installer / uninstaller of the Anycubic plugin for OrcaSlicer 2.5+ (Linux).

Linux counterpart of Install-AnycubicPlugin.ps1: the same steps, backups and restore rules.
Do not run it as root: everything is installed for the current user.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

PLUGIN_VERSION = "2.2.91"
PLUGIN_PREFIX = "anycubic_orca_plugin-"
# Keep equal to $ResetSettingsOlderThan in Install-AnycubicPlugin.ps1 (explained there).
RESET_SETTINGS_OLDER_THAN = ""
WHEEL_NAME = f"{PLUGIN_PREFIX}{PLUGIN_VERSION}-py3-none-any.whl"
FLATPAK_ID = "com.orcaslicer.OrcaSlicer"
# Names in /proc/<pid>/comm. OrcaSlicer 2.5 renames its main thread to "orcaslicer_main" after start.
ORCA_PROCESS_NAMES = ("orca-slicer", "orcaslicer", "orcaslicer_main")

ROOT = pathlib.Path(__file__).resolve().parent
WHEEL_SRC = ROOT / "dist" / WHEEL_NAME
BRIDGE_SRC = ROOT / "anycubic_oauth_bridge.py"
PROFILES_SRC = ROOT / "profiles"
ORCA_FILAMENTS_SRC = ROOT / "filaments_orca"

SCHEMES = ("acnext", "acnextcn")
DESKTOP_ID = "anycubic-orca-oauth-bridge.desktop"
DEFAULTS_SECTION = "[Default Applications]"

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


def xdg_dir(variable: str, default: str) -> pathlib.Path:
    value = os.environ.get(variable, "")
    return pathlib.Path(value) if os.path.isabs(value) else pathlib.Path.home() / default


def config_home() -> pathlib.Path:
    return xdg_dir("XDG_CONFIG_HOME", ".config")


def data_home() -> pathlib.Path:
    return xdg_dir("XDG_DATA_HOME", ".local/share")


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


# ---------------------------------------------------------------- acnext:// handler


class UriHandler:
    """Registers the sign-in bridge for acnext:// and acnextcn:// in the user's mimeapps.list."""

    def __init__(self) -> None:
        self.dir = data_home() / "anycubic-orca-plugin"
        self.bridge = self.dir / "anycubic_oauth_bridge.py"
        self.state_file = self.dir / "handlers.json"  # also read by the bridge
        self.desktop = data_home() / "applications" / DESKTOP_ID
        self.mimeapps = config_home() / "mimeapps.list"

    @staticmethod
    def _find(lines: list[str], mime: str) -> tuple[int, int]:
        """Return (index of the [Default Applications] header, index of the mime line); -1 = missing."""
        header, section = -1, ""
        for i, line in enumerate(lines):
            s = line.strip()
            if s.startswith("["):
                section = s
                if s == DEFAULTS_SECTION and header < 0:
                    header = i
            elif section == DEFAULTS_SECTION and s.split("=", 1)[0].strip() == mime:
                return header, i
        return header, -1

    def _lines(self) -> list[str]:
        return read_text(self.mimeapps).splitlines() if self.mimeapps.is_file() else []

    def _get(self, scheme: str) -> str | None:
        lines = self._lines()
        _, i = self._find(lines, f"x-scheme-handler/{scheme}")
        return lines[i].split("=", 1)[1].strip() if i >= 0 and "=" in lines[i] else None

    def _set(self, scheme: str, value: str | None) -> None:
        mime = f"x-scheme-handler/{scheme}"
        lines = self._lines()
        header, i = self._find(lines, mime)
        if i >= 0:
            lines[i:i + 1] = [] if value is None else [f"{mime}={value}"]
        elif value is not None:
            if header < 0:
                lines += [DEFAULTS_SECTION]
                header = len(lines) - 1
            lines.insert(header + 1, f"{mime}={value}")
        else:
            return
        write_text(self.mimeapps, "\n".join(lines) + "\n")

    @staticmethod
    def _system_default(scheme: str) -> str:
        """Handler used now, also when it is only declared by an installed application."""
        try:
            res = subprocess.run(["xdg-mime", "query", "default", f"x-scheme-handler/{scheme}"],
                                 capture_output=True, text=True, timeout=15, check=False)
            return res.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    def _state(self) -> dict:
        try:
            state = json.loads(read_text(self.state_file))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def _refresh(self) -> None:
        try:
            subprocess.run(["update-desktop-database", str(self.desktop.parent)],
                           capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            pass  # optional: mimeapps.list alone is enough

    def install(self) -> None:
        state = self._state()
        for scheme in SCHEMES:
            if scheme in state:
                info(f"Backup of the {scheme}:// handler already exists - keeping it unchanged")
                continue
            entry = self._get(scheme)
            entry = None if entry and DESKTOP_ID in entry else entry
            forward = (entry or "").split(";")[0] or self._system_default(scheme)
            state[scheme] = {"entry": entry, "forward": "" if forward == DESKTOP_ID else forward}
        write_text(self.state_file, json.dumps(state, indent=2) + "\n")
        shutil.copyfile(BRIDGE_SRC, self.bridge)
        python = shutil.which("python3") or sys.executable
        # Quoting rules of the Desktop Entry Specification for Exec=
        quoted = re.sub(r'(["`$\\])', r"\\\1", str(self.bridge)).replace("\\", "\\\\").replace("%", "%%")
        write_text(self.desktop, (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Anycubic sign-in for OrcaSlicer\n"
            f'Exec="{python}" "{quoted}" %u\n'
            "NoDisplay=true\n"
            "Terminal=false\n"
            "StartupNotify=false\n"
            f"MimeType={''.join(f'x-scheme-handler/{s};' for s in SCHEMES)}\n"
        ))
        for scheme in SCHEMES:
            self._set(scheme, DESKTOP_ID)
        self._refresh()
        ok("Registered Anycubic Cloud sign-in bridge (acnext:// -> OrcaSlicer)")

    def uninstall(self) -> None:
        state = self._state()
        for scheme in SCHEMES:
            current = self._get(scheme)
            if current is None:
                continue
            if DESKTOP_ID not in current:
                info(f"The {scheme}:// handler was changed by another program - leaving it unchanged")
                continue
            previous = (state.get(scheme) or {}).get("entry")
            self._set(scheme, previous)
            ok(f"Restored previous {scheme}:// handler" if previous else f"Removed the {scheme}:// handler")
        remove(self.desktop)
        remove(self.dir)
        self._refresh()


# ---------------------------------------------------------------- OrcaSlicer data folder


def version_tuple(text: object) -> tuple[int, ...]:
    text = str(text)
    return tuple(int(x) for x in text.split(".")) if re.fullmatch(r"\d+(\.\d+)*", text) else (0,)


class OrcaData:
    """One OrcaSlicer data folder (AppImage / distribution package or Flatpak)."""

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
    # The folder does not depend on the distribution or package manager: deb, rpm, AUR and AppImage builds
    # all use the first one. Only sandboxed and portable builds keep their data elsewhere.
    home = pathlib.Path.home()
    native = config_home() / "OrcaSlicer"
    found = [native, home / ".var/app" / FLATPAK_ID / "config/OrcaSlicer"]
    found += sorted(home.glob("snap/*orca*/current/.config/OrcaSlicer"))
    for name in ("orca-slicer", "OrcaSlicer"):  # portable build: "data_dir" next to the program
        exe = shutil.which(name)
        if exe:
            found.append(pathlib.Path(exe).resolve().parent / "data_dir")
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
    for comm in pathlib.Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text().strip().lower() in ORCA_PROCESS_NAMES:
                return True
        except OSError:
            continue
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Anycubic plugin installer for OrcaSlicer 2.5+ (Linux)")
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
