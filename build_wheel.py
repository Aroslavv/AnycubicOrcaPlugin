#!/usr/bin/env python3
"""Build the OrcaSlicer 2.5+ plugin wheel (.whl) and the release ZIP (Windows + Linux).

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

RELEASE_FILES = (
    "Install-AnycubicPlugin.bat",
    "Uninstall-AnycubicPlugin.bat",
    "Install-AnycubicPlugin.ps1",
    "anycubic_oauth_bridge.vbs",
    "INSTALL.txt",
    "install-linux.sh",
    "install_linux.py",
    "anycubic_oauth_bridge.py",
    "INSTALL-LINUX.txt",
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
            f.write_text(json.dumps(d, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    return updated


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


def build_release_zip(whl: pathlib.Path) -> pathlib.Path:
    """Release archive for Windows and Linux: installers + wheel + profile pack under one top-level folder."""
    top = f"AnycubicOrcaPlugin-{VERSION}"
    zip_path = ROOT / "dist" / f"{top}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in RELEASE_FILES:
            data = (ROOT / name).read_bytes()
            item = zipfile.ZipInfo.from_file(ROOT / name, f"{top}/{name}")
            item.compress_type = zipfile.ZIP_DEFLATED
            if name.endswith((".sh", ".py")):  # also correct when built on Windows
                data = data.replace(b"\r\n", b"\n")
                item.create_system = 3  # Unix: keep the permission bits
                item.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            zf.writestr(item, data)
        zf.write(whl, f"{top}/dist/{whl.name}")
        for path in sorted((ROOT / "profiles").rglob("*")):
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
