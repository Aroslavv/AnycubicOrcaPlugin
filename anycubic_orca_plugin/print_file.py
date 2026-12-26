"""What a G-code file needs from the printer: its filaments, their ACE slots and the flush volumes."""

from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any, Dict, List, Optional

WHITE = [255, 255, 255]


def plate_gcode(content: bytes, plate_index: int = 0) -> Optional[bytes]:
    """The G-code of a plate in a .3mf file (the first one if the plate is not named); None if there is none."""
    try:
        with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".gcode")]
            wanted = f"Metadata/plate_{int(plate_index or 0)}.gcode"
            plates = [n for n in names if n.lower().startswith("metadata/plate_")]
            for name in ([wanted] if wanted in names else []) + plates + names:
                return zf.read(name) or None
    except zipfile.BadZipFile:
        pass
    return None


def _setting(content: bytes, name: bytes) -> str:
    start = content.rfind(b"\n; " + name + b" = ")
    if start < 0:
        return ""
    end = content.find(b"\n", start + 1)
    line = content[start + 1:end if end >= 0 else len(content)]
    return line.split(b" = ", 1)[1].decode("utf-8", errors="replace").strip()


def _materials(content: bytes) -> List[str]:
    return [t.strip().strip('"') for t in _setting(content, b"filament_type").split(";")]


def used_filaments(content: bytes) -> List[Dict[str, Any]]:
    """The filaments a sliced file really uses, as in paint_info; empty if the file does not say it."""
    if content[:2] == b"PK":
        content = plate_gcode(content) or b""
    types, colors = _materials(content), _setting(content, b"filament_colour").split(";")
    paint = []
    try:
        for index, used in enumerate(_setting(content, b"filament used [mm]").split(",")):
            if float(used or 0) <= 0:
                continue
            color = colors[index].strip().lstrip("#")
            paint.append({
                "material_type": types[index],
                "paint_color": [int(color[i:i + 2], 16) for i in (0, 2, 4)],
                "paint_index": index,
            })
    except (IndexError, ValueError):
        return []
    return paint


def _project_info(content: bytes) -> str:
    """The flush volumes set in OrcaSlicer; "" if the file has none for a printer with one nozzle.

    OrcaSlicer writes the matrix already multiplied by its flush multiplier, so the multiplier here is 1.
    """
    count = len(_materials(content))
    try:
        matrix = [float(v) for v in _setting(content, b"flush_volumes_matrix").split(",")]
        vector = [float(v) for v in (_setting(content, b"flush_volumes_vector") or "0").split(",")]
    except ValueError:
        return ""
    if count < 2 or len(matrix) != count * count:
        return ""
    return json.dumps({
        "flush_multiplier": 1.0,
        "flush_volumes_chan_multipliers": [1.0] * count,
        "flush_volumes_matrix": matrix,
        "flush_volumes_vector": vector if len(vector) == 2 * count else [140.0] * (2 * count),
    }, separators=(",", ":"))


def add_paint_info(content: bytes) -> bytes:
    """Write the used filaments and the flush volumes into a G-code, as Anycubic Slicer Next does.

    OrcaSlicer lists every filament of the project. Without paint_info a print repeated on the printer's
    screen can show the first listed material instead of the used one. Moves and temperatures are not touched.
    """
    header_end = content.find(b"; HEADER_BLOCK_END")
    if header_end < 0 or b"\n; paint_info = " in content:
        return content
    paint = used_filaments(content)
    if not paint:
        return content
    nl = b"\r\n" if b"\r\n" in content[:header_end] else b"\n"
    line = b"; paint_info = " + json.dumps(paint, separators=(",", ":")).encode("utf-8") + nl
    flush = _project_info(content)
    extra = b"" if not flush else (
        b"; project_info = " + flush.encode("ascii") + nl
        + b"; flush_multiplier_calculate_by_acnext: 1" + nl + b"; test_mode: 0" + nl
    )
    tail = nl + b"; ams_info = begin" + nl + line + b"; ams_info = end" + nl
    return content[:header_end] + line + extra + content[header_end:] + tail


# --- Filaments of a file that is already in the Cloud ---

def _rgb(value: Any) -> List[int]:
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if re.fullmatch(r"[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", text):
            return [int(text[i:i + 2], 16) for i in (0, 2, 4)]
        value = value.strip("[] ").split(",")
    try:
        rgb = [max(0, min(255, int(v))) for v in value][:3]
    except (TypeError, ValueError):
        return WHITE
    return rgb if len(rgb) == 3 else WHITE


def filaments_from_info(data: Any, depth: int = 0) -> List[Dict[str, Any]]:
    """The used filaments from the Cloud's description of a file; empty if it does not name them."""
    if isinstance(data, str) and data.lstrip()[:1] in ("{", "["):
        try:
            data = json.loads(data)
        except ValueError:
            return []
    if not isinstance(data, dict) or depth > 4:
        return []
    for key in ("paint_info", "paint_infos"):
        rows = data.get(key)
        if isinstance(rows, str):
            try:
                rows = json.loads(rows)
            except ValueError:
                continue
        found: Dict[int, Dict[str, Any]] = {}
        for row in rows if isinstance(rows, list) else []:
            try:
                if row.get("filament_used") is not None and float(row["filament_used"]) <= 0:
                    continue
                index = int(row["paint_index"])
            except (AttributeError, KeyError, TypeError, ValueError):
                return []  # a list understood only in part must not hide a filament
            found[index] = {"material_type": str(row.get("material_type") or ""),
                            "paint_color": _rgb(row.get("paint_color")), "paint_index": index}
        if found:
            return [found[i] for i in sorted(found)]
    for value in data.values():
        found_below = filaments_from_info(value, depth + 1) if isinstance(value, (dict, str)) else []
        if found_below:
            return found_below
    return []


# --- ACE slots ---

def usable_slots(filaments: Any) -> List[Dict[str, Any]]:
    """Slots of the telemetry that can be used in a print: those with a known filament."""
    return [f for f in filaments or [] if int(f.get("slot", -1)) >= 0 and f.get("available")]


def suggest_slots(used: List[Dict[str, Any]], slots: List[Dict[str, Any]], kind: Any) -> Dict[int, int]:
    """{paint_index: slot} with the same material and the closest color; a filament without its material is left out.
    kind(name) gives the plain material, so that "PLA High Speed" is a PLA."""
    out: Dict[int, int] = {}
    for item in used:
        same = [s for s in slots if kind(str(s.get("type") or "")) == kind(item["material_type"])]
        if same:
            want = item["paint_color"]
            out[item["paint_index"]] = min(same, key=lambda s: (
                int(s["slot"]) in out.values(),
                sum((a - b) ** 2 for a, b in zip(_rgb(s.get("color")), want)),
            ))["slot"]
    return out


def mapping_for(used: List[Dict[str, Any]], slots: List[Dict[str, Any]], choice: Dict[int, int]) -> List[Dict[str, Any]]:
    """The printer's ams_box_mapping for the chosen slots. Raises ValueError if a filament has no usable slot."""
    by_slot = {int(s["slot"]): s for s in slots}
    mapping = []
    for item in used:
        slot = by_slot.get(choice.get(item["paint_index"], -1))
        if slot is None:
            raise ValueError(f"Choose a slot for {filament_name(item)}.")
        color = _rgb(slot.get("color"))
        mapping.append({
            "ams_index": int(slot["slot"]),
            "paint_index": item["paint_index"],
            "material_type": item["material_type"] or str(slot.get("type") or "PLA"),
            "ams_color": color + [255],
            "paint_color": (item["paint_color"] or color) + [255],
        })
    return mapping


def filament_name(item: Dict[str, Any]) -> str:
    color = item.get("paint_color")
    details = [item.get("material_type") or "", "#%02X%02X%02X" % tuple(color) if color else ""]
    text = " ".join(d for d in details if d)
    return f"filament {item['paint_index'] + 1}" + (f" ({text})" if text else "")


def missing_slots(used: List[Dict[str, Any]], mapping: List[Dict[str, Any]], filaments: Any) -> str:
    """Why this print must not start: used filaments without a slot. "" = it may start.

    A print from a single spool without any slot is the external spool. A printer without slots is not checked;
    filaments = None means that its slots could not be read.
    """
    have = {m["paint_index"] for m in mapping}
    missing = [u for u in used if u["paint_index"] not in have]
    if not missing or (not mapping and (len(used) == 1 or (filaments is not None and not usable_slots(filaments)))):
        return ""
    names = ", ".join(filament_name(u) for u in missing)
    return f"The print was not started: no ACE slot is assigned to {names}. Choose a slot for every filament and send it again."
