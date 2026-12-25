"""Adds a Cloud printer to OrcaSlicer's own printer list as an ordinary user profile."""

from __future__ import annotations

import json
import os
import pathlib
import re
from typing import Any, Dict, List, Optional

from .protocol import MODEL_ADDRESSES, cloud_address


class ProfileError(RuntimeError):
    """A message for the user."""


def orca_data_dir() -> pathlib.Path:
    """The data folder of the running OrcaSlicer: the plugin is installed in <data folder>/orca_plugins."""
    for parent in pathlib.Path(__file__).absolute().parents:
        if parent.name == "orca_plugins":
            return parent.parent
    raise ProfileError("The OrcaSlicer data folder was not found.")


def user_folder(data_dir: pathlib.Path) -> pathlib.Path:
    """The folder with the profiles of the current user: user/default, or user/<id> after a sign-in to OrcaSlicer."""
    root = data_dir / "user"
    signed_in: Optional[bool] = None
    try:
        import orca

        bundle = orca.host.preset_bundle()
        for presets in (bundle.printers, bundle.prints, bundle.filaments):
            for i in range(presets.size()):
                preset = presets.preset(i)
                if not preset.is_user() or preset.is_from_bundle() or not preset.file:
                    continue
                try:
                    return root / pathlib.Path(preset.file).relative_to(root).parts[0]
                except (ValueError, IndexError):
                    continue
        info = orca.host.app_info()
        signed_in = bool(info.get("is_signed_in") or info.get("is_bambu_signed_in"))
    except Exception:
        pass
    accounts = [p for p in root.iterdir() if p.is_dir() and p.name != "default"] if root.is_dir() else []
    if signed_in is False or not accounts:
        return root / "default"
    if signed_in and len(accounts) == 1:
        return accounts[0]
    raise ProfileError("Save any printer profile in OrcaSlicer once, then try again.")


def _read(path: pathlib.Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _file_name(name: str) -> str:
    """A profile name OrcaSlicer accepts."""
    name = re.sub(r'[<>\[\]:/\\|?*"\x00-\x1f\x7f]', " ", name)
    return re.sub(r"\s+", " ", name).strip(" .")[:80].strip(" .")


def add_printer_profile(printer_id: int, printer_name: str, address: str) -> Dict[str, Any]:
    """Create a user profile that belongs to one printer. Existing profiles are never changed.

    OrcaSlicer reads user profiles only when it starts, so the new one appears after a restart.
    """
    pid = int(printer_id)
    if pid <= 0 or address not in MODEL_ADDRESSES:
        raise ProfileError("There is no OrcaSlicer profile for this printer model.")
    model = MODEL_ADDRESSES[address]
    data_dir = orca_data_dir()
    parent = f"{model} 0.4 nozzle"
    system = data_dir / "system"
    if not (system / "Anycubic" / "machine" / f"{parent}.json").is_file():
        raise ProfileError(f"The profile \"{parent}\" is missing. Run the plugin installer again.")

    folder = user_folder(data_dir) / "machine"
    existing: List[pathlib.Path] = sorted(folder.glob("*.json")) if folder.is_dir() else []
    for path in existing:
        if str(_read(path).get("print_host") or "") == cloud_address(pid):
            return {"name": path.stem, "created": False}

    # The name ends with the nozzle size like OrcaSlicer's own: when the size is changed, OrcaSlicer replaces it in
    # the name to find the other profile, and a name without it makes the change do nothing.
    size = "0.4 nozzle"
    taken = {p.stem.lower() for p in existing} | {p.stem.lower() for p in (system / "Anycubic" / "machine").glob("*.json")}
    base = _file_name(printer_name) or model
    if f"{base} {size}".lower() in taken:
        base = f"{base} (#{pid})"
    name = f"{base} {size}"
    profile = {
        "from": "User",
        "inherits": parent,
        "name": name,
        "print_host": cloud_address(pid),
        "printer_settings_id": name,
        "version": str(_read(system / "Anycubic.json").get("version") or "2.4.0.0"),
    }
    os.makedirs(folder, exist_ok=True)
    try:
        with open(folder / f"{name}.json", "x", encoding="utf-8") as fh:
            json.dump(profile, fh, indent=4, ensure_ascii=False)
    except FileExistsError:
        raise ProfileError(f"A profile named \"{name}\" already exists.") from None
    except OSError as exc:
        raise ProfileError(f"The profile could not be saved: {exc}") from exc
    return {"name": name, "created": True}
