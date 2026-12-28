#!/usr/bin/env python3
"""Build the OrcaSlicer 2.5+ plugin wheel (.whl) and the release ZIP (Windows + Linux + macOS).

Usage:
    python build_wheel.py                 # dist/<wheel>.whl + dist/AnycubicOrcaPlugin-<ver>.zip
    python build_wheel.py --wheel-only    # only the wheel

Optional: set ANYCUBIC_PROFILES_SRC to an OrcaSlicer `resources/profiles` folder to
re-export the Anycubic profile pack into ./profiles before building.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
PKG_NAME = "anycubic_orca_plugin"
DIST_NAME = "anycubic-orca-plugin"
VERSION = re.search(
    r'^__version__\s*=\s*"([^"]+)"',
    (ROOT / PKG_NAME / "__init__.py").read_text(encoding="utf-8"),
    re.M,
).group(1)
WHEEL_FILENAME = f"{PKG_NAME}-{VERSION}-py3-none-any.whl"
DIST_INFO = f"{PKG_NAME}-{VERSION}.dist-info"
SUMMARY = (
    "Native Anycubic printer support (LAN SSDP/MQTT, Dual-ACE Pro, Drying, Cloud API, "
    "Workbench UI, Kobra 4/X/S1/3 assets) for OrcaSlicer 2.5+"
)

LAN_PREFIXES = (
    "Anycubic Kobra 4",
    "Anycubic Kobra X",
    "Anycubic Kobra S1",
    "Anycubic Kobra 3",
)

# OrcaSlicer turns the plate selection off for these printers, although they take different plates
# (AnycubicSlicerNext has it on for all of them). Without it only the "High Temp Plate" temperature is used.
MULTI_PLATE_PRINTERS = (
    "Anycubic Kobra 2 0.4 nozzle",
    "Anycubic Kobra 2 Max 0.4 nozzle",
    "Anycubic Kobra 2 Neo 0.4 nozzle",
    "Anycubic Kobra 2 Plus 0.4 nozzle",
    "Anycubic Kobra 2 Pro 0.4 nozzle",
    "Anycubic Kobra 3 0.2 nozzle",
    "Anycubic Kobra 3 0.4 nozzle",
    "Anycubic Kobra 3 0.6 nozzle",
    "Anycubic Kobra 3 0.8 nozzle",
    "Anycubic Kobra S1 0.4 nozzle",
)

# Two Kobra S1 processes were copied from the 0.4 nozzle: lines of 0.42-0.5 mm are too thin for these nozzles,
# and the 0.20 mm one for the 0.8 nozzle used 0.4 mm layers.
LINE_WIDTH_KEYS = (
    "initial_layer_line_width",
    "inner_wall_line_width",
    "internal_solid_infill_line_width",
    "line_width",
    "outer_wall_line_width",
    "sparse_infill_line_width",
    "support_line_width",
    "top_surface_line_width",
)
PROCESS_OVERRIDES = {
    "0.20mm Standard @Anycubic Kobra S1 0.6 nozzle": dict.fromkeys(LINE_WIDTH_KEYS, "0.62"),
    "0.20mm Standard @Anycubic Kobra S1 0.8 nozzle": {**dict.fromkeys(LINE_WIDTH_KEYS, "0.82"), "layer_height": "0.2"},
    # Inherits the layer height from the one above
    "0.40mm Standard @Anycubic Kobra S1 0.8 nozzle": {"layer_height": "0.4"},
}

# OrcaSlicer's own versions of the filament profiles changed by filament_overrides.json. The installers put
# them back when the user does not want the corrected values.
ORIGINALS_DIR = "filaments_orca"

RELEASE_FILES = (
    "Install-AnycubicPlugin.bat",
    "Uninstall-AnycubicPlugin.bat",
    "Restore-OrcaSlicerBackup.bat",
    "Install-AnycubicPlugin.ps1",
    "anycubic_oauth_bridge.vbs",
    "INSTALL.txt",
    "install-linux.sh",
    "install_linux.py",
    "anycubic_oauth_bridge.py",
    "INSTALL-LINUX.txt",
    "install-macos.sh",
    "install_macos.py",
    "INSTALL-MACOS.txt",
)


def sha256_record(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    b64 = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"sha256={b64}"


def build_wheel() -> pathlib.Path:
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    whl_path = dist_dir / WHEEL_FILENAME

    pkg_dir = ROOT / PKG_NAME
    records = []

    metadata_text = (
        "Metadata-Version: 2.1\n"
        f"Name: {DIST_NAME}\n"
        f"Version: {VERSION}\n"
        f"Summary: {SUMMARY}\n"
        "Author: Anycubic OrcaSlicer Plugin\n"
        "License: AGPL-3.0-or-later\n"
        "Requires-Python: >=3.10\n"
    )
    wheel_text = (
        "Wheel-Version: 1.0\n"
        f"Generator: anycubic-orca-plugin-builder {VERSION}\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    )
    top_level_text = f"{PKG_NAME}\n"

    with zipfile.ZipFile(whl_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(pkg_dir.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
                continue
            rel = path.relative_to(ROOT).as_posix()
            data = path.read_bytes()
            zf.writestr(rel, data)
            records.append(f"{rel},{sha256_record(data)},{len(data)}")

        for name, text in (
            (f"{DIST_INFO}/METADATA", metadata_text),
            (f"{DIST_INFO}/WHEEL", wheel_text),
            (f"{DIST_INFO}/top_level.txt", top_level_text),
        ):
            data = text.encode("utf-8")
            zf.writestr(name, data)
            records.append(f"{name},{sha256_record(data)},{len(data)}")

        record_rel = f"{DIST_INFO}/RECORD"
        records.append(f"{record_rel},,")
        zf.writestr(record_rel, ("\n".join(records) + "\n").encode("utf-8"))

    return whl_path


def export_stock_compatible_profiles() -> int:
    """Export Anycubic profiles configured for stock OrcaSlicer 2.5 (printer_agent='anycubic').

    Runs only when ANYCUBIC_PROFILES_SRC points to an OrcaSlicer `resources/profiles` folder.
    Returns the number of LAN machines bound to the agent, or -1 when skipped.
    """
    src = os.environ.get("ANYCUBIC_PROFILES_SRC", "").strip()
    if not src:
        return -1
    src_root = pathlib.Path(src)
    if not (src_root / "Anycubic.json").is_file():
        raise SystemExit(f"ANYCUBIC_PROFILES_SRC does not contain Anycubic.json: {src_root}")

    dst_root = ROOT / "profiles"
    if dst_root.exists():
        shutil.rmtree(dst_root)
    dst_root.mkdir(parents=True, exist_ok=True)

    shutil.copy2(src_root / "Anycubic.json", dst_root / "Anycubic.json")
    shutil.copytree(src_root / "Anycubic", dst_root / "Anycubic")

    updated = 0
    model_ids = {}
    for f in (dst_root / "Anycubic" / "machine").glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("type") == "machine_model":
            model_ids[d["name"]] = d["model_id"]
    for f in sorted((dst_root / "Anycubic" / "machine").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("type") == "machine":
            name = d.get("name", "")
            # Stock OrcaSlicer 2.5 has no 'anycubic' PrintHostType enum value.
            if d.get("host_type") == "anycubic":
                d["host_type"] = "octoprint"
            if any(name.startswith(pref) for pref in LAN_PREFIXES):
                d["printer_agent"] = "anycubic"
                # With an address in the profile OrcaSlicer selects the printer itself, without the access code
                # window. The plugin translates the model to a printer (protocol.MODEL_ADDRESSES).
                d["print_host"] = model_ids[d["printer_model"]]
                d["print_host_webui"] = "https://cloud.anycubic.com"
                updated += 1
            if name in MULTI_PLATE_PRINTERS:
                d["support_multi_bed_types"] = "1"
            f.write_text(json.dumps(d, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, values in PROCESS_OVERRIDES.items():
        f = dst_root / "Anycubic" / "process" / f"{name}.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        d.update(values)
        f.write_text(json.dumps(d, indent="\t", ensure_ascii=False) + "\n", encoding="utf-8")
    originals = ROOT / ORIGINALS_DIR
    if originals.exists():
        shutil.rmtree(originals)
    apply_filament_overrides(dst_root, originals)
    return updated


def apply_filament_overrides(profiles_root: pathlib.Path, originals: pathlib.Path) -> int:
    """Correct filament values of the OrcaSlicer profiles (filament_overrides.json: profile name -> settings).

    OrcaSlicer's Anycubic profiles differ from the ones in AnycubicSlicerNext (e.g. PETG at 250-255 C instead
    of 230 C), and some contain placeholder temperatures because OrcaSlicer does not know Anycubic's
    per-nozzle settings (nozzle_temperature_HS / _BRASS). The unchanged files are copied to `originals`.
    Returns the number of corrected profiles.
    """
    overrides = json.loads((ROOT / "filament_overrides.json").read_text(encoding="utf-8"))
    missing = set(overrides)
    folder = profiles_root / "Anycubic" / "filament"
    for f in sorted(folder.rglob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        values = overrides.get(d.get("name"))
        if values is None:
            continue
        missing.discard(d["name"])
        if any(d.get(key) != value for key, value in values.items()):
            original = originals / f.relative_to(folder)
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, original)
            d.update(values)
            f.write_text(json.dumps(d, indent="\t", ensure_ascii=False) + "\n", encoding="utf-8")
    if missing:
        raise SystemExit(f"filament_overrides.json names unknown profiles: {sorted(missing)}")
    return len(overrides)


def check_installer_version() -> None:
    ps1 = (ROOT / "Install-AnycubicPlugin.ps1").read_text(encoding="utf-8")
    m = re.search(r'^\$PluginVersion\s*=\s*"([^"]+)"', ps1, re.M)
    if not m or m.group(1) != VERSION:
        found = m.group(1) if m else "?"
        raise SystemExit(
            f"Install-AnycubicPlugin.ps1 has $PluginVersion={found}, but the package version is {VERSION}."
        )
    linux = (ROOT / "install_linux.py").read_text(encoding="utf-8")
    if f'PLUGIN_VERSION = "{VERSION}"' not in linux:
        raise SystemExit(f"install_linux.py has a different PLUGIN_VERSION than the package ({VERSION}).")
    macos = (ROOT / "install_macos.py").read_text(encoding="utf-8")
    if f'PLUGIN_VERSION = "{VERSION}"' not in macos:
        raise SystemExit(f"install_macos.py has a different PLUGIN_VERSION than the package ({VERSION}).")


def build_release_zip(whl: pathlib.Path) -> pathlib.Path:
    """Release archive for Windows, Linux and macOS: installers + wheel + profile pack under one top-level folder."""
    top = f"AnycubicOrcaPlugin-{VERSION}"
    zip_path = ROOT / "dist" / f"{top}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in RELEASE_FILES:
            data = (ROOT / name).read_bytes()
            item = zipfile.ZipInfo.from_file(ROOT / name, f"{top}/{name}")
            item.compress_type = zipfile.ZIP_DEFLATED
            if name.endswith((".sh", ".py")) or name in ("INSTALL-LINUX.txt", "INSTALL-MACOS.txt"):  # also correct when built on Windows
                data = data.replace(b"\r\n", b"\n")
                item.create_system = 3  # Unix: keep the permission bits
                item.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            zf.writestr(item, data)
        zf.write(whl, f"{top}/dist/{whl.name}")
        for path in sorted([*(ROOT / "profiles").rglob("*"), *(ROOT / ORIGINALS_DIR).rglob("*")]):
            if path.is_file():
                zf.write(path, f"{top}/{path.relative_to(ROOT).as_posix()}")
    return zip_path


def main() -> None:
    check_installer_version()
    n_prof = export_stock_compatible_profiles()
    if n_prof >= 0:
        print(f"Exported Anycubic profile pack ({n_prof} LAN machines bound to printer_agent='anycubic')")
    whl = build_wheel()
    print(f"Built wheel: {whl} ({whl.stat().st_size:,} bytes)")
    if "--wheel-only" not in sys.argv[1:]:
        z = build_release_zip(whl)
        print(f"Built release: {z} ({z.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
