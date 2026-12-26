"""User table that assigns OrcaSlicer filaments to ACE slots, by the SKU of the RFID tag or by material and color."""

from __future__ import annotations

import json
import pathlib
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

MAX_RULES = 200

_lock = threading.Lock()
_rules: List[Dict[str, str]] = []


def _text(value: Any, limit: int = 80) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _color(value: Any) -> str:
    text = str(value or "").strip().lstrip("#").upper()
    return f"#{text[:6]}" if re.fullmatch(r"[0-9A-F]{6}([0-9A-F]{2})?", text) else ""


def clean_rule(raw: Any) -> Optional[Dict[str, str]]:
    """A complete rule, or None. An empty field (sku, material, color) means "any"."""
    if not isinstance(raw, dict):
        return None
    rule = {
        "sku": _text(raw.get("sku")).upper(),
        "material": _text(raw.get("material")).upper(),
        "color": _color(raw.get("color")),
        "profile": _text(raw.get("profile"), 160),
        "filament_id": _text(raw.get("filament_id"), 32),
        "filament_type": _text(raw.get("filament_type"), 32),
    }
    if not (rule["sku"] or rule["material"]):
        return None
    if not (rule["profile"] and rule["filament_id"] and rule["filament_type"]):
        return None
    return rule


def rule_key(rule: Dict[str, str]) -> Tuple[str, str, str]:
    return rule["sku"], rule["material"], rule["color"]


def clean_rules(raw: Any) -> List[Dict[str, str]]:
    """Valid rules in order; a later rule replaces an earlier one with the same conditions."""
    found: Dict[Tuple[str, str, str], Dict[str, str]] = {}
    for item in raw if isinstance(raw, list) else []:
        rule = clean_rule(item)
        if rule is not None:
            found[rule_key(rule)] = rule
    return list(found.values())[:MAX_RULES]


def set_rules(raw: Any) -> List[Dict[str, str]]:
    global _rules
    rules = clean_rules(raw)
    with _lock:
        _rules = rules
    return [dict(r) for r in rules]


def get_rules() -> List[Dict[str, str]]:
    with _lock:
        return [dict(r) for r in _rules]


def find_rule(slot: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The most specific rule of a slot: SKU counts more than material, and both more than color."""
    sku = _text(slot.get("sku")).upper()
    material = _text(slot.get("type")).upper()
    color = _color(slot.get("color"))
    best, best_score = None, 0
    for rule in get_rules():
        if any(want and want != have for want, have in zip(rule_key(rule), (sku, material, color))):
            continue
        score = 4 * bool(rule["sku"]) + 2 * bool(rule["material"]) + bool(rule["color"])
        if score > best_score:
            best, best_score = rule, score
    return best


def slot_details(raw: Dict[str, Any], material: str, color: str, box_id: int = 0) -> Dict[str, Any]:
    """Extra telemetry of a slot: its SKU, the assigned profile and the unchanged report of the printer.

    edit_status: 0 = read from an RFID tag, 1 = set by hand, 2 = unknown. A slot set by hand can still carry the SKU
    of an earlier spool. The spool holder of the Kobra X (box -1) never reports 0, not even for a tag.
    """
    by_tag = box_id < 0 or str(raw.get("edit_status", 0)) in ("0", "0.0", "None", "")
    sku = _text(raw.get("sku")) if by_tag else ""
    rule = find_rule({"sku": sku, "type": material, "color": color})
    return {"sku": sku, "profile": rule["profile"] if rule else "", "raw": raw}


# --- Filaments OrcaSlicer can select by id ---

def _read(path: pathlib.Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class _SystemIds:
    """filament_id of system profiles. Python plugins cannot read it from the preset, only from the profile files."""

    def __init__(self) -> None:
        self._files: Dict[pathlib.Path, Dict[str, pathlib.Path]] = {}

    def _find(self, vendor: pathlib.Path, name: str) -> Optional[pathlib.Path]:
        for folder in (vendor, vendor.parent / "OrcaFilamentLibrary"):
            if folder not in self._files:
                self._files[folder] = {p.stem: p for p in (folder / "filament").rglob("*.json")}
            if name in self._files[folder]:
                return self._files[folder][name]
        return None

    def get(self, file: str, name: str) -> str:
        parts = pathlib.Path(file).parts
        if "system" not in parts:
            return ""
        at = len(parts) - 1 - parts[::-1].index("system")
        if at + 1 >= len(parts):
            return ""
        vendor = pathlib.Path(*parts[: at + 2])
        for _ in range(12):  # profiles inherit the id from their base
            path = self._find(vendor, name)
            data = _read(path) if path else {}
            if data.get("filament_id"):
                return str(data["filament_id"])
            name = str(data.get("inherits") or "")
            if not name:
                break
        return ""


def list_filaments() -> List[Dict[str, str]]:
    """Filaments for the printer selected in OrcaSlicer: [{profile, filament_id, filament_type}].

    OrcaSlicer matches a slot only to system filaments and to filaments the user created as new ones. A user
    profile based on another profile is never matched, so it is not listed.
    """
    import orca

    presets = orca.host.preset_bundle().filaments
    system_ids = _SystemIds()
    found: Dict[str, Dict[str, str]] = {}
    for i in range(presets.size()):
        preset = presets.preset(i)
        if preset.is_default or not preset.is_compatible or not preset.file:
            continue
        if preset.is_system:
            fid = system_ids.get(preset.file, preset.name)
        elif preset.is_user() and not (preset.config_value("inherits") or "").strip('"'):
            fid = str(_read(pathlib.Path(preset.file)).get("filament_id") or "")
        else:
            continue
        kind = (preset.config_value("filament_type") or "").split(";")[0].strip('" ')
        if fid and kind and fid not in found:
            found[fid] = {"profile": preset.name.split("@")[0].strip(), "filament_id": fid, "filament_type": kind}
    return sorted(found.values(), key=lambda f: f["profile"].lower())
