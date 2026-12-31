"""OrcaSlicer 2.5+ native Pages capability: Anycubic Workbench dashboard over window.orca IPC."""

from __future__ import annotations

import base64
import json
import threading
import time
import uuid
from typing import Any, Callable, Dict, List

try:
    from orca.pages import PagesPluginCapabilityBase
except ImportError:
    class PagesPluginCapabilityBase:
        def __init__(self):
            self._posted = []

        def post_message(self, data: Any) -> None:
            self._posted.append(data)

from . import __version__
from .cloud import (
    add_cloud_log_listener,
    build_oauth_login_url,
    clear_cloud_logs,
    get_cloud_logs,
    orca_filament,
    remove_cloud_log_listener,
)
from .print_file import mapping_for, suggest_slots, usable_slots, used_filaments
from .printer_agent import get_active_agent
from .printer_profiles import ProfileError
from .protocol import discover_printers_ssdp
from .tag_rules import get_rules, list_filaments


MAX_CLOUD_UPLOAD_BYTES = 150 * 1024 * 1024  # 150 MB safety cap


COMMAND_LABELS = {
    "pause": "Pause", "resume": "Resume", "stop": "Stop", "speed": "Print speed",
    "temp": "Temperature", "preheat": "Preheat", "fan": "Fan", "light": "Light",
    "home": "Home", "jog": "Move", "motor_off": "Motors off", "auto_level": "Auto level",
    "calibrate": "Calibration", "assist": "Print assist", "flush_volume": "Flush volume",
    "z_offset": "Z-offset", "airpure": "Air purifier", "extrude": "Extruder", "extrude_stop": "Stop extruder", "gcode": "G-code",
    "feed": "Feed", "unfeed": "Retract", "set_dry": "ACE drying",
    "aux_fan": "Aux fan", "box_fan": "Chamber fan", "auto_feed": "Spool auto-switch", "ai_detect": "AI detection",
    "list_files": "File list", "print_file": "Print", "delete_file": "Delete file",
}


WORKBENCH_HTML = r"""<!DOCTYPE html>
<html lang="en" class="ac-wb">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Anycubic Workbench</title>
<style>
  /* High-specificity theme tokens so OrcaSlicer's injected orca-plugin-defaults
     (appended at head beforeend) never forces a white background in dark mode. */
  html.ac-wb {
    --bg: #161920;
    --surface: #1f242d;
    --surface-2: #272d38;
    --surface-3: #14171d;
    --border: #343c4b;
    --text: #e8ecf3;
    --muted: #93a0b4;
    --accent: #00a896;
    --accent-hover: #00bfa9;
    --accent-2: #2ea8ff;
    --ok: #2ecc71;
    --warn: #f39c12;
    --danger: #e74c3c;
    color-scheme: dark;
  }
  html.ac-wb[data-orca-theme="light"] {
    --bg: #f1f4f8;
    --surface: #ffffff;
    --surface-2: #f4f6fa;
    --surface-3: #e9eef5;
    --border: #d3dbe6;
    --text: #1b222c;
    --muted: #5c687a;
    --accent: #00897b;
    --accent-hover: #009c8c;
    --accent-2: #0284c7;
    color-scheme: light;
  }

  html.ac-wb, html.ac-wb body {
    margin: 0 !important;
    padding: 0 !important;
    min-height: 100vh !important;
    background: var(--bg) !important;
    color: var(--text) !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
    font-size: 13px !important;
    line-height: 1.4 !important;
  }
  html.ac-wb * { box-sizing: border-box; }

  /* Sticky Header */
  html.ac-wb header.topbar {
    position: sticky; top: 0; z-index: 20;
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
    padding: 10px 16px;
    background: var(--surface) !important;
    border-bottom: 1px solid var(--border);
  }
  html.ac-wb .brand { display: flex; flex-direction: column; gap: 2px; min-width: 210px; }
  html.ac-wb .brand-row { display: flex; align-items: center; gap: 8px; }
  html.ac-wb .brand h1 { margin: 0 !important; font-size: 15px !important; font-weight: 700 !important; color: var(--text) !important; }
  html.ac-wb .conn-bar { display: flex; flex-wrap: wrap; gap: 6px; margin-left: auto; align-items: center; }

  /* Navigation Tabs */
  html.ac-wb nav.subtabs {
    display: flex; gap: 4px; align-items: center;
    padding: 8px 16px 0 16px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }
  html.ac-wb nav.subtabs button.tab-btn {
    background: transparent !important;
    color: var(--muted) !important;
    border: none !important;
    border-bottom: 2px solid transparent !important;
    border-radius: 6px 6px 0 0 !important;
    padding: 8px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    cursor: pointer;
  }
  html.ac-wb nav.subtabs button.tab-btn:hover {
    color: var(--text) !important;
    background: var(--surface-2) !important;
  }
  html.ac-wb nav.subtabs button.tab-btn.active {
    color: var(--accent-hover) !important;
    border-bottom-color: var(--accent) !important;
    background: var(--bg) !important;
  }

  /* Controls override (higher specificity than orca-plugin-defaults) */
  html.ac-wb input, html.ac-wb select, html.ac-wb textarea {
    background: var(--surface-3) !important;
    color: var(--text) !important;
    border: 1px solid var(--border) !important;
    border-radius: 6px !important;
    padding: 6px 9px !important;
    font-size: 12px !important;
    font-family: inherit !important;
  }
  html.ac-wb input[type="checkbox"] {
    width: auto !important; padding: 0 !important; accent-color: var(--accent);
  }
  html.ac-wb input:focus, html.ac-wb select:focus, html.ac-wb textarea:focus {
    outline: none !important;
    border-color: var(--accent) !important;
  }
  html.ac-wb button {
    background: var(--surface-2) !important;
    color: var(--text) !important;
    border: 1px solid var(--border) !important;
    border-radius: 6px !important;
    padding: 6px 11px !important;
    font-size: 12px !important;
    font-weight: 500 !important;
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
  }
  html.ac-wb button:hover:not(:disabled) { border-color: var(--accent) !important; }
  html.ac-wb button:disabled, html.ac-wb select:disabled, html.ac-wb input:disabled { opacity: 0.42; cursor: not-allowed; }
  html.ac-wb button.current { border-color: var(--accent) !important; }
  html.ac-wb [hidden] { display: none !important; }
  html.ac-wb button.primary {
    background: var(--accent) !important;
    border-color: var(--accent) !important;
    color: #ffffff !important;
    font-weight: 600 !important;
  }
  html.ac-wb button.primary:hover:not(:disabled) {
    background: var(--accent-hover) !important;
    border-color: var(--accent-hover) !important;
  }
  html.ac-wb button.danger {
    background: rgba(231,76,60,0.16) !important;
    border-color: var(--danger) !important;
    color: #ff9c91 !important;
  }
  html.ac-wb[data-orca-theme="light"] button.danger { color: #b91c1c !important; }

  /* Layout Grids */
  html.ac-wb .tab-panel { display: none; padding: 14px 16px 24px 16px; }
  html.ac-wb .tab-panel.active { display: block; }
  html.ac-wb .grid-2 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
    gap: 14px;
    align-items: start;
  }
  html.ac-wb .col-stack { display: flex; flex-direction: column; gap: 14px; }

  html.ac-wb .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  html.ac-wb .card h2 {
    margin: 0 !important;
    font-size: 14px !important;
    font-weight: 600 !important;
    color: var(--text) !important;
    border-bottom: 1px solid var(--border);
    padding-bottom: 8px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }
  html.ac-wb .divider { border-top: 1px solid var(--border); padding-top: 10px; }
  html.ac-wb .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  html.ac-wb .muted { color: var(--muted); font-size: 12px; }
  html.ac-wb .pill {
    display: inline-flex; align-items: center;
    padding: 2px 9px; border-radius: 999px;
    font-size: 11px; font-weight: 600;
    background: var(--surface-2); color: var(--muted);
    border: 1px solid var(--border);
  }
  html.ac-wb .pill.ok { background: rgba(46,204,113,0.16); border-color: rgba(46,204,113,0.4); color: var(--ok); }
  html.ac-wb .pill.err { background: rgba(231,76,60,0.16); border-color: rgba(231,76,60,0.4); color: var(--danger); }

  /* KPI Stats & Progress */
  html.ac-wb .stat-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  html.ac-wb .stat-grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  html.ac-wb .stat { background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 9px 10px; }
  html.ac-wb .stat .lbl { font-size: 11px; color: var(--muted); }
  html.ac-wb .stat .val { font-size: 17px; font-weight: 700; margin-top: 2px; color: var(--text); }
  html.ac-wb .prog-wrap { height: 10px; background: var(--surface-3); border: 1px solid var(--border); border-radius: 999px; overflow: hidden; }
  html.ac-wb .prog-bar { height: 100%; width: 0%; background: linear-gradient(90deg, var(--accent-2), var(--accent)); transition: width 0.25s; }

  /* Camera Viewport */
  html.ac-wb .cam-stage {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: #0b0d12;
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  html.ac-wb .cam-stage img, html.ac-wb .cam-stage video {
    width: 100%; height: 100%; object-fit: contain; display: none; background: #000;
  }
  html.ac-wb .cam-overlay {
    position: absolute; inset: 0;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 6px; padding: 14px; text-align: center;
    color: #9aa7bc; font-size: 12px;
    background: radial-gradient(circle at center, rgba(28,34,46,0.55), rgba(11,13,18,0.92));
  }
  html.ac-wb .cam-overlay code {
    color: #8ad8ff; font-size: 11px; word-break: break-all; max-width: 95%;
  }

  /* ACE Slots & File Lists */
  html.ac-wb .slots { display: grid; grid-template-columns: repeat(auto-fill, minmax(155px, 1fr)); gap: 8px; }
  html.ac-wb .slot { background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 9px; display: flex; flex-direction: column; gap: 6px; }
  html.ac-wb .slot-head { display: flex; align-items: center; gap: 7px; font-weight: 600; font-size: 12px; }
  html.ac-wb .swatch { display: inline-block; width: 20px; height: 20px; border-radius: 5px; border: 1px solid rgba(255,255,255,0.38); box-shadow: inset 0 0 0 1px rgba(0,0,0,0.28); flex-shrink: 0; }
  html.ac-wb .file-list { max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; }
  html.ac-wb .file-item {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    padding: 7px 9px; background: var(--surface-2); border: 1px solid var(--border); border-radius: 7px; font-size: 12px;
  }
  html.ac-wb .url-box {
    font-family: ui-monospace, Consolas, monospace; font-size: 11px; word-break: break-all;
    padding: 8px; border-radius: 6px; background: var(--surface-3); border: 1px solid var(--border); color: var(--accent-2);
  }
  html.ac-wb .jog-grid { display: grid; grid-template-columns: repeat(3, minmax(74px, 1fr)); gap: 6px; max-width: 280px; }

  /* Functions without a cloud equivalent are not offered while connected through Anycubic Cloud */
  html.ac-wb[data-conn="cloud"] .lan-only { display: none !important; }
  html.ac-wb:not([data-conn="cloud"]) .cloud-only { display: none !important; }

  html.ac-wb #toast {
    position: fixed; right: 16px; bottom: 16px; z-index: 99;
    background: var(--surface); color: var(--text);
    border: 1px solid var(--accent); padding: 9px 13px; border-radius: 8px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.45); display: none; max-width: 420px;
  }
</style>
</head>
<body>

<header class="topbar">
  <div class="brand">
    <div class="brand-row">
      <h1>Anycubic Workbench</h1>
      <span id="connPill" class="pill">Disconnected</span>
    </div>
    <span id="modelMeta" class="muted">No LAN printer connected</span>
  </div>
  <div class="conn-bar">
    <button id="btnScan" onclick="scanLan()">Scan LAN</button>
    <select id="discoveredSelect" onchange="pickDiscovered()" style="max-width:210px;"><option value="">Discovered printers...</option></select>
    <input id="ipInput" placeholder="Printer LAN IP (e.g. 192.168.1.50)" style="width:185px" oninput="refreshControls()" />
    <button id="btnConnect" class="primary" onclick="connectIp()">Connect</button>
    <button id="btnDisconnect" onclick="send('disconnect')">Disconnect</button>
  </div>
</header>

<nav class="subtabs">
  <button class="tab-btn active" data-tab="dashboard" onclick="switchTab('dashboard')">Dashboard &amp; Camera</button>
  <button class="tab-btn" data-tab="motion" onclick="switchTab('motion')">Motion &amp; Files</button>
  <button class="tab-btn" data-tab="cloud" onclick="switchTab('cloud')">Anycubic Cloud <span id="cloudTabDot" class="pill" style="margin-left:4px;">OFF</span></button>
</nav>

<!-- TAB 1: DASHBOARD & CAMERA -->
<div id="tab-dashboard" class="tab-panel active">
  <div class="grid-2">
    <div class="col-stack">
      <!-- Camera Preview -->
      <section class="card">
        <h2>
          <span>Camera Preview</span>
          <span class="row">
            <span id="camStatePill" class="pill">Stopped</span>
            <button id="camPlayBtn" class="primary" onclick="startCamera()">&#9654; Play</button>
            <button id="camStopBtn" onclick="stopCamera()" disabled>&#9632; Stop</button>
          </span>
        </h2>
        <div class="cam-stage">
          <img id="camImg" alt="Anycubic Camera Stream" />
          <video id="camVideo" autoplay muted playsinline controls></video>
          <iframe id="camPlayerFrame" style="display:none; width:100%; height:100%; border:0; background:#0d0f14;" allow="autoplay; encrypted-media"></iframe>
          <div id="camOverlay" class="cam-overlay">
            <div id="camOverlayTitle">Camera preview stopped</div>
            <div id="camOverlayHint" class="muted">Click "&#9654; Play" to start live video (supports Anycubic Cloud WebRTC &amp; LAN HTTP-FLV / MJPEG).</div>
            <code id="camOverlayUrl"></code>
            <button id="camBrowserBtn" class="primary" style="display:none;" onclick="openCameraInBrowser()">Open camera in browser</button>
          </div>
        </div>
        <div class="row">
          <select id="camModeSel" onchange="if(camActive && customCamUrl) renderCustomCameraUrl(customCamUrl)">
            <option value="auto" selected>Mode: Auto (Cloud WebRTC / LAN FLV)</option>
            <option value="mjpeg">Custom MJPEG (IMG)</option>
            <option value="video">Custom Video (MP4/HTTP)</option>
            <option value="snapshot">Custom Snapshot (1.5s)</option>
          </select>
          <input id="camUrlInput" placeholder="Optional custom stream URL (leave empty for native Cloud / LAN camera)" style="flex:1; min-width:180px;" />
          <button onclick="applyCustomCamUrl()">Apply</button>
          <button id="btnCopyCam" onclick="copyCameraUrl()">Copy URL</button>
        </div>
      </section>

      <!-- Print Job & Speed -->
      <section class="card">
        <h2><span>Print Status</span> <span id="jobState" class="pill">IDLE</span></h2>
        <div id="jobName" class="muted">Ready</div>
        <div class="prog-wrap"><div id="progBar" class="prog-bar"></div></div>
        <div class="stat-grid-3">
          <div class="stat"><div class="lbl">Progress</div><div id="progVal" class="val">0%</div></div>
          <div class="stat"><div class="lbl">Layer</div><div id="layerVal" class="val">0 / 0</div></div>
          <div class="stat"><div class="lbl">Remaining</div><div id="remainVal" class="val">--</div></div>
        </div>
        <div class="row">
          <button id="btnPause" data-req="job" onclick="ctrl('pause')">Pause</button>
          <button id="btnResume" data-req="job" onclick="ctrl('resume')">Resume</button>
          <button id="btnStop" class="danger" data-req="job" onclick="ctrl('stop')">Stop</button>
          <select id="speedSel" data-req="job" onchange="ctrl('speed', {mode: Number(this.value)})" style="margin-left:auto;">
            <option value="1">Speed: Quiet</option>
            <option value="2" selected>Speed: Standard</option>
            <option value="3">Speed: Sport</option>
            <option value="4">Speed: Ludicrous</option>
          </select>
        </div>
        <div id="alertBox" class="muted"></div>
      </section>
    </div>

    <div class="col-stack">
      <!-- ACE Pro / Multi-Color Box (top-right for immediate visibility) -->
      <section class="card">
        <h2><span>ACE Pro / Multi-Color Box</span> <button data-req="session" onclick="send('refresh')">Refresh</button></h2>
        <div id="slotsWrap" class="slots"><div class="muted">No ACE Pro slots reported yet.</div></div>
        <div id="aceControls" class="divider" style="display:flex; flex-direction:column; gap:10px;" hidden>
          <div class="row">
            <label class="muted">Unit:</label>
            <select id="dryBox" onchange="refreshControls()"></select>
            <label class="muted">Drying:</label>
            <input id="dryTemp" type="number" min="35" max="65" value="45" style="width:62px" title="Temp °C" />
            <input id="dryDur" type="number" min="30" max="720" value="240" style="width:70px" title="Minutes" />
            <button id="btnDryStart" class="primary" data-req="conn" onclick="ctrl('set_dry', {box_id:aceId(), status:1, target_temp:Number(el('dryTemp').value), duration:Number(el('dryDur').value)})">Start Dry</button>
            <button id="btnDryStop" data-req="conn" onclick="ctrl('set_dry', {box_id:aceId(), status:0, target_temp:0, duration:0})">Stop Dry</button>
          </div>
          <div class="row">
            <label class="muted" title="When a spool runs out, continue from another slot with the same filament">Auto-switch spool on runout:</label>
            <button id="btnFeedOn" data-req="conn" onclick="ctrl('auto_feed', {box_id:aceId(), status:1})">On</button>
            <button id="btnFeedOff" data-req="conn" onclick="ctrl('auto_feed', {box_id:aceId(), status:0})">Off</button>
          </div>
          <div id="flushRow" class="row">
            <label class="muted" title="Filament purged on every color change, 0-600">Flush volume:</label>
            <input id="flushInput" type="number" min="0" max="600" step="10" placeholder="0-600" style="width:80px" oninput="refreshControls()" />
            <button id="btnFlush" data-req="conn" onclick="ctrl('flush_volume', {value:Number(el('flushInput').value)})">Set Flush</button>
            <span id="flushNow" class="muted"></span>
          </div>
        </div>
        <div id="dryStatus" class="muted"></div>
      </section>

      <!-- RFID tags: which OrcaSlicer filament belongs to a slot -->
      <section class="card">
        <h2><span>RFID Tags / Filament Assignment</span>
          <span class="row">
            <button onclick="copySlotReport()" title="Copy what the printer reports about the slots, to send it with a problem report">Copy slot report</button>
            <button onclick="openTagForm({})">Add</button>
          </span>
        </h2>
        <div class="muted">Choose which OrcaSlicer filament is used for a tag SKU, or for a material and color. Slots without an entry are matched by material.</div>
        <div id="tagForm" class="divider" style="display:flex; flex-direction:column; gap:8px;" hidden>
          <div class="row">
            <input id="tagSku" placeholder="SKU (e.g. AHPLLB-103)" maxlength="80" style="width:170px" />
            <input id="tagMaterial" placeholder="Material (e.g. PLA)" maxlength="80" style="width:140px" />
            <label class="muted"><input id="tagUseColor" type="checkbox" /> Only this color</label>
            <input id="tagColor" type="color" value="#ffffff" style="width:44px; padding:2px;" oninput="el('tagUseColor').checked = true" />
          </div>
          <div class="row">
            <select id="tagProfile" style="max-width:260px;"><option value="">Loading filaments...</option></select>
            <button class="primary" onclick="saveTagRule()">Save</button>
            <button onclick="closeTagForm()">Cancel</button>
          </div>
          <div class="muted">The list shows filaments for the printer selected in OrcaSlicer. OrcaSlicer cannot select a profile that is based on another one, so of your own profiles only filaments made with "Create Filament" are listed.</div>
        </div>
        <div id="tagRules" class="file-list"><div class="muted">No entries yet.</div></div>
      </section>

      <!-- Temperatures & Aux -->
      <section class="card">
        <h2><span>Temperatures &amp; Controls</span></h2>
        <div class="stat-grid">
          <div class="stat"><div class="lbl">Nozzle</div><div id="nozzleVal" class="val">0.0 / 0 °C</div></div>
          <div class="stat"><div class="lbl">Hotbed</div><div id="bedVal" class="val">0.0 / 0 °C</div></div>
        </div>
        <div class="row">
          <input id="nozzleInput" type="number" min="0" max="320" value="210" style="width:74px" />
          <button data-req="heat" onclick="ctrl('temp', {heater:'nozzle', value:Number(el('nozzleInput').value)})">Set Nozzle</button>
          <input id="bedInput" type="number" min="0" max="120" value="60" style="width:74px" />
          <button data-req="heat" onclick="ctrl('temp', {heater:'bed', value:Number(el('bedInput').value)})">Set Bed</button>
        </div>
        <div class="row">
          <span class="muted">Presets:</span>
          <button data-req="heat" onclick="preheat(210,60)">PLA (210/60)</button>
          <button data-req="heat" onclick="preheat(240,75)">PETG (240/75)</button>
          <button data-req="heat" onclick="preheat(260,100)">ABS (260/100)</button>
          <button data-req="heat" onclick="preheat(0,0)">Cooldown</button>
        </div>
        <div class="row divider">
          <label class="muted">Fan %</label>
          <input id="fanInput" type="number" min="0" max="100" value="0" style="width:66px" />
          <button data-req="conn" onclick="ctrl('fan', {value:Number(el('fanInput').value)})">Set Fan</button>
          <span id="chamberFans" class="row" hidden>
            <label class="muted">Aux %</label>
            <input id="auxFanInput" type="number" min="0" max="100" value="0" style="width:66px" />
            <button data-req="conn" onclick="ctrl('aux_fan', {value:Number(el('auxFanInput').value)})">Set Aux</button>
            <label class="muted">Chamber %</label>
            <input id="boxFanInput" type="number" min="0" max="100" value="0" style="width:66px" />
            <button data-req="conn" onclick="ctrl('box_fan', {value:Number(el('boxFanInput').value)})">Set Chamber</button>
          </span>
        </div>
        <div class="row">
          <button id="btnLightOn" data-req="conn" onclick="ctrl('light', {status:1})">Light On</button>
          <button id="btnLightOff" data-req="conn" onclick="ctrl('light', {status:0})">Light Off</button>
          <span class="row cloud-only">
            <label class="muted" style="margin-left:8px;">AI failure detection:</label>
            <button id="btnAiOn" data-req="conn" onclick="ctrl('ai_detect', {status:1})">On</button>
            <button id="btnAiOff" data-req="conn" onclick="ctrl('ai_detect', {status:0})">Off</button>
          </span>
        </div>
        <div class="row lan-only">
          <button data-req="conn" onclick="ctrl('airpure', {status:1})">Air Purifier On</button>
          <button data-req="conn" onclick="ctrl('airpure', {status:0})">Air Purifier Off</button>
          <label class="muted">Z-Offset (mm)</label>
          <input id="zoffInput" type="number" step="0.01" value="0.00" style="width:78px" />
          <button data-req="conn" onclick="ctrl('z_offset', {offset:Number(el('zoffInput').value)})">Apply Z-Offset</button>
        </div>
        <div id="assistRow" class="row divider" hidden>
          <span class="muted">Print assist:</span>
          <label title="Pause the print when the filament runs out or breaks"><input type="checkbox" data-assist="3" onchange="setAssist(this)" /> Break alert</label>
          <label title="Pause the print when the nozzle is blocked"><input type="checkbox" data-assist="4" onchange="setAssist(this)" /> Jam alert</label>
          <label title="Monitor the filament left in each slot"><input type="checkbox" data-assist="5" onchange="setAssist(this)" /> Remaining filament</label>
          <label title="Warn about a loose or slipping belt"><input type="checkbox" data-assist="0" onchange="setAssist(this)" /> Belt detection</label>
        </div>
        <div class="muted cloud-only">Z-offset and the air purifier can only be set over LAN or on the printer itself.</div>
      </section>
    </div>
  </div>
</div>

<!-- TAB 2: MOTION & FILES -->
<div id="tab-motion" class="tab-panel">
  <div class="grid-2">
    <section class="card">
      <h2><span>Motion &amp; Extruder</span></h2>
      <div class="row">
        <button class="lan-only" data-req="motion" onclick="ctrl('home', {axis:'XYZ'})">Home XYZ</button>
        <button data-req="motion" onclick="ctrl('home', {axis:'Z'})">Home Z</button>
        <button data-req="motion" onclick="ctrl('motor_off')">Motors Off</button>
        <select id="stepSel" style="margin-left:auto;">
          <option value="1">Step: 1 mm</option>
          <option value="10" selected>Step: 10 mm</option>
          <option value="50">Step: 50 mm</option>
        </select>
      </div>
      <div class="row">
        <div class="jog-grid">
          <span></span><button data-req="motion" onclick="jog('Y',1)">Y+</button><button data-req="motion" onclick="jog('Z',1)">Z+</button>
          <button data-req="motion" onclick="jog('X',-1)">X-</button><button data-req="motion" onclick="ctrl('home',{axis:'XY'})">Home XY</button><button data-req="motion" onclick="jog('X',1)">X+</button>
          <span></span><button data-req="motion" onclick="jog('Y',-1)">Y-</button><button data-req="motion" onclick="jog('Z',-1)">Z-</button>
        </div>
        <div class="col-stack lan-only" style="margin-left:12px;">
          <button data-req="motion" onclick="ctrl('extrude', {dir:'extrude', dist:15})">Extrude 15 mm</button>
          <button data-req="motion" onclick="ctrl('extrude', {dir:'retract', dist:15})">Retract 15 mm</button>
        </div>
        <div id="cloudExtruder" class="col-stack cloud-only" style="margin-left:12px;">
          <button data-req="motion" onclick="ctrl('extrude', {dir:'extrude'})">Extrude</button>
          <button data-req="motion" onclick="ctrl('extrude', {dir:'retract'})">Retract</button>
          <button id="btnExtStop" class="danger" data-req="extstop" onclick="ctrl('extrude_stop')">Stop Extruder</button>
        </div>
      </div>
      <div class="muted cloud-only">Home XY first, then Home Z. Motion buttons stay locked for 20 seconds after homing. The printer refuses moves on an axis that has not been homed.<span id="cloudExtruderHelp"> Extrude and Retract heat the nozzle first; the printer sets the length itself.</span></div>
      <div class="divider lan-only">
        <div class="muted" style="margin-bottom:6px;">Custom G-code console:</div>
        <textarea id="gcodeBox" rows="4" style="width:100%;" placeholder="Enter G-code commands to run on printer (e.g. G28)"></textarea>
        <div class="row" style="margin-top:8px;">
          <button class="primary" data-req="idle" onclick="runGcode()">Run G-code</button>
          <button onclick="el('gcodeBox').value=''">Clear</button>
        </div>
      </div>
    </section>

    <div class="col-stack">
    <section id="calibCard" class="card">
      <h2><span>Calibration</span></h2>
      <div class="row">
        <label title="Measures the bed and compensates for unevenness"><input type="checkbox" data-calib="auto_leveling" checked onchange="refreshControls()" /> Auto leveling (~5 min)</label>
        <label title="Measures and suppresses mechanical resonance"><input type="checkbox" data-calib="shaper_calibration" onchange="refreshControls()" /> Resonance (~2 min)</label>
        <label title="Tunes nozzle and bed temperature control"><input type="checkbox" data-calib="pid_calibration" onchange="refreshControls()" /> PID (~12 min)</label>
        <label title="Reduces motor noise"><input type="checkbox" data-calib="active_noise_reduction" onchange="refreshControls()" /> Motor noise (~16 min)</label>
      </div>
      <div class="row"><button id="btnCalib" class="primary" data-req="motion" onclick="startCalibration()">Start Calibration</button></div>
      <div class="muted">Clear the build plate first. The nozzle and bed may heat up.</div>
    </section>

    <section class="card lan-only">
      <h2>
        <span>Printer Files</span>
        <span class="row">
          <button data-req="conn" onclick="listFiles('local')">Local</button>
          <button data-req="conn" onclick="listFiles('udisk')">USB</button>
          <button data-req="conn" onclick="listFiles('video')">Video</button>
        </span>
      </h2>
      <div id="filesList" class="file-list"><div class="muted">Click Local, USB, or Video to list files on the connected LAN printer.</div></div>
    </section>
    </div>
  </div>
</div>

<!-- TAB 3: ANYCUBIC CLOUD -->
<div id="tab-cloud" class="tab-panel">
  <div class="grid-2">
    <div class="col-stack">
      <!-- Cloud Account Login -->
      <section class="card">
        <h2><span>Anycubic Cloud Account</span> <span id="cloudPill" class="pill">Not signed in</span></h2>
        <div class="row">
          <label class="muted">Region:</label>
          <select id="cloudRegion" onchange="requestOauthUrl()">
            <option value="en">Overseas (EN)</option>
            <option value="cn">Mainland (CN)</option>
          </select>
          <button id="cloudAutoLoginBtn" class="primary" onclick="startBrowserCloudLogin()">Sign In with Browser</button>
          <button id="cloudCancelLoginBtn" style="display:none;" onclick="cancelBrowserCloudLogin()">Cancel</button>
          <button id="cloudLogoutBtn" class="danger" hidden onclick="send('cloud_logout')" style="margin-left:auto;">Sign Out</button>
        </div>
        <div id="cloudExpiredNote" class="stat" style="font-size:12px;" hidden>Your Anycubic Cloud session has ended, for example because another program (such as Anycubic Slicer Next) signed in to the same account.
          <span id="cloudReconnectRow"><button id="cloudReconnectBtn" class="primary" onclick="reconnectCloud()">Reconnect</button> <span class="muted">This can sign the other program out.</span></span></div>
        <div id="cloudOauthBanner" class="stat" style="display:none; font-size:12px;"></div>

        <details id="cloudLoginHelp" class="divider">
          <summary class="muted" style="cursor:pointer;">Browser did not open? Copy the login link</summary>
          <div style="margin-top:8px; display:flex; flex-direction:column; gap:8px;">
            <div class="muted">Click <b>Sign In with Browser</b> first, then open this link manually. The sign-in is completed automatically by the registered acnext:// handler.</div>
            <div id="cloudOauthUrlBox" class="url-box">Loading OAuth URL...</div>
            <div class="row">
              <button onclick="copyOauthUrl()">Copy Login Link</button>
            </div>
          </div>
        </details>
      </section>

      <!-- Cloud Printers List -->
      <section class="card">
        <h2><span>Cloud Printers</span> <button data-req="signed" onclick="send('cloud_printers')">Refresh List</button></h2>
        <div id="cloudList" class="file-list"><div class="muted">Sign in above and click "Refresh List" to view printers bound to your Anycubic Cloud account.</div></div>
      </section>
    </div>

    <div class="col-stack">
      <!-- Upload & print through the Cloud (status and controls live in the Dashboard) -->
      <section class="card">
        <h2><span>Cloud Print</span></h2>
        <div id="cloudSelectedMeta" class="muted">No cloud printer selected.</div>

        <div class="divider row">
          <span class="muted">Extra options for OrcaSlicer Print Plate:</span>
          <label class="muted"><input id="defVibCali" type="checkbox" onchange="savePrintDefaults()" /> Vibration Comp</label>
          <label class="muted"><input id="defAiDetect" type="checkbox" onchange="savePrintDefaults()" /> AI Detection</label>
        </div>

        <div class="divider" style="display:flex; flex-direction:column; gap:8px;">
          <div class="row">
            <label class="muted">File (.gcode / .gcode.3mf):</label>
            <input id="cloudFileInput" type="file" accept=".gcode,.3mf" style="flex:1;" />
          </div>
          <div class="row">
            <label class="muted"><input id="cloudAutoLevel" type="checkbox" checked /> Auto Leveling</label>
            <label class="muted"><input id="cloudVibCali" type="checkbox" /> Vibration Comp</label>
            <label class="muted"><input id="cloudFlowCali" type="checkbox" /> Flow Calibration</label>
            <label class="muted"><input id="cloudTimelapse" type="checkbox" /> Timelapse</label>
          </div>
          <div class="row">
            <button id="cloudUploadPrintBtn" class="primary" data-req="cloudprint" onclick="startCloudUpload(true)">Upload &amp; Print (Cloud)</button>
            <button id="cloudUploadOnlyBtn" data-req="upload" onclick="startCloudUpload(false)">Upload Only</button>
          </div>
          <div id="cloudUploadProgWrap" class="prog-wrap" style="display:none;"><div id="cloudUploadProgBar" class="prog-bar"></div></div>
          <div id="cloudUploadStatus" class="muted"></div>
        </div>
      </section>

      <!-- ACE slots of a Cloud print -->
      <section id="slotForm" class="card" hidden>
        <h2><span>Choose Filament Slots</span></h2>
        <div id="slotFormInfo" class="muted"></div>
        <div id="slotRows" style="display:flex; flex-direction:column; gap:6px;"></div>
        <div class="row">
          <button id="slotStartBtn" class="primary" onclick="confirmSlots()">Start Print</button>
          <button onclick="cancelSlots()">Cancel</button>
        </div>
      </section>

      <!-- Cloud Storage Files -->
      <section class="card">
        <h2><span>Cloud Storage Files</span> <button data-req="signed" onclick="send('cloud_files')">Load Cloud Files</button></h2>
        <div id="cloudFilesList" class="file-list"><div class="muted">Click "Load Cloud Files" to view files stored in your Anycubic Cloud account.</div></div>
      </section>

      <!-- Cloud Diagnostic Log -->
      <section class="card">
        <h2>
          <span>Cloud Diagnostic Log</span>
          <span class="row">
            <button onclick="copyCloudLogs()">Copy Log</button>
            <button onclick="send('cloud_logs_clear')">Clear</button>
          </span>
        </h2>
        <pre id="cloudLogBox" class="url-box" style="margin:0; max-height:180px; overflow-y:auto; white-space:pre-wrap; color:var(--muted);">No Cloud events logged yet.</pre>
      </section>
    </div>
  </div>
</div>

<footer class="muted" style="text-align:center; padding:10px 0 14px; font-size:11px;">Anycubic plugin v@PLUGIN_VERSION@</footer>

<div id="toast"></div>

<script>
const el = (id) => document.getElementById(id);
let filesSource = 'local';
let lastTelemetry = {};
let scanning = false;
let cloudSignedIn = false;
let camState = 'stopped';
let motionLockUntil = 0;
let extrudeUntil = 0;
let calib = null;
let calibConfirmUntil = 0;
let cloudPrinters = [];
let selectedCloudPrinterId = 0;
let selectedCloudPrinterName = '';
let cloudBusy = false;
let currentOauthUrl = '';
let printerCamUrl = '';
let customCamUrl = '';
let camActive = false;
let camSessionSeq = 0;
let snapshotTimer = null;
let pendingPlayerPayload = null;
let playerFrameReady = false;

function escHtml(s) {
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function jsArg(v) {
  return JSON.stringify(v).replace(/&/g, '&amp;').replace(/'/g, '&#39;').replace(/</g, '\\u003c');
}
function toast(msg) {
  const t = el('toast');
  t.textContent = msg;
  t.style.display = 'block';
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => { t.style.display = 'none'; }, 3800);
}
function copyText(txt, okMsg) {
  if (!txt) { toast('Nothing to copy.'); return; }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(() => toast(okMsg)).catch(() => fallbackCopy(txt, okMsg));
  } else {
    fallbackCopy(txt, okMsg);
  }
}
function fallbackCopy(txt, okMsg) {
  const ta = document.createElement('textarea');
  ta.value = txt;
  document.body.appendChild(ta);
  ta.select();
  document.execCommand('copy');
  ta.remove();
  toast(okMsg);
}

function switchTab(name) {
  document.querySelectorAll('.tab-panel').forEach((p) => p.classList.remove('active'));
  document.querySelectorAll('nav.subtabs .tab-btn').forEach((b) => b.classList.remove('active'));
  const panel = el('tab-' + name);
  const btn = document.querySelector(`nav.subtabs .tab-btn[data-tab="${name}"]`);
  if (panel) panel.classList.add('active');
  if (btn) btn.classList.add('active');
}

function send(action, data = {}) {
  if (window.orca && typeof window.orca.postMessage === 'function') {
    window.orca.postMessage({ action, ...data });
  } else {
    toast('OrcaSlicer IPC bridge not detected');
  }
}

// Every command locks the other function buttons until the plugin reports its result
let commandSeq = 0;
const pendingCommands = new Map();
function ctrl(command, params = {}) {
  const req = ++commandSeq;
  const timer = setTimeout(() => { pendingCommands.delete(req); refreshControls(); }, 45000);
  pendingCommands.set(req, { command, params, timer });
  send('control', { command, ...params, req });
  refreshControls();
}
function commandDone(msg) {
  const cmd = pendingCommands.get(msg.req);
  if (!cmd) return;
  clearTimeout(cmd.timer);
  pendingCommands.delete(msg.req);
  if (msg.ok) noteCommandResult(cmd.command, cmd.params);
  refreshControls();
}
function runGcode() { const gcode = el('gcodeBox').value.trim(); if (gcode) ctrl('gcode', { gcode }); else toast('Enter a G-code command first.'); }
function scanLan() {
  scanning = true; refreshControls(); send('discover');
  setTimeout(() => { scanning = false; refreshControls(); }, 10000);
}
function connectIp() { const ip = el('ipInput').value.trim(); if (ip) send('connect', { ip }); }
function pickDiscovered() { const ip = el('discoveredSelect').value; if (ip) { el('ipInput').value = ip; send('connect', { ip }); } }
function preheat(n, b) { ctrl('preheat', { nozzle: n, bed: b }); }
function listFiles(source) { filesSource = source; ctrl('list_files', { source }); }
function jog(axis, sign) { const d = Number(el('stepSel').value) * sign; ctrl('jog', { axis, delta: d }); }

function formatSeconds(sec) {
  const s = Number(sec || 0);
  if (s <= 0) return '--';
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

// --- Camera Preview (Cloud AWS KVS WebRTC + Agora WebRTC + LAN HTTP-FLV + Custom MJPEG) ---
function activeCameraUrl() {
  return (customCamUrl || printerCamUrl || '').trim();
}
function setCamButtonsState(state, label) {
  const pill = el('camStatePill');
  pill.textContent = label || state;
  pill.className = state === 'live' ? 'pill ok' : (state === 'error' ? 'pill err' : 'pill');
  camState = state;
  refreshControls();
}
function clearSnapshotTimer() {
  if (snapshotTimer) { clearInterval(snapshotTimer); snapshotTimer = null; }
}
function teardownActivePlayers() {
  clearSnapshotTimer();
  pendingPlayerPayload = null;
  const frame = el('camPlayerFrame');
  if (frame) {
    try {
      if (frame.contentWindow) {
        frame.contentWindow.postMessage({ target: 'anycubic-cam-player', action: 'stop' }, '*');
      }
    } catch (_) {}
    frame.style.display = 'none';
  }
  const vid = el('camVideo');
  const img = el('camImg');
  if (vid) {
    try { vid.pause(); } catch (_) {}
    vid.srcObject = null;
    vid.removeAttribute('src');
    vid.load();
  }
  if (img) {
    img.onerror = null;
    img.removeAttribute('src');
  }
}
function showCamOverlay(title, hint, urlText = '') {
  el('camImg').style.display = 'none';
  el('camVideo').style.display = 'none';
  const frame = el('camPlayerFrame');
  if (frame) frame.style.display = 'none';
  el('camOverlay').style.display = 'flex';
  el('camOverlayTitle').textContent = title;
  el('camOverlayHint').textContent = hint;
  el('camOverlayUrl').textContent = urlText;
  el('camBrowserBtn').style.display = 'none';
}
function showCameraInBrowser(url) {
  setCamButtonsState('live', 'ON (browser)');
  showCamOverlay('The camera is on at this address', 'Open it in your web browser. Recommended: Chromium or Chrome. Firefox may need an extra video codec (H.264). Stop turns the camera off.', url);
  el('camBrowserBtn').style.display = '';
}
function openCameraInBrowser() {
  send('camera_browser');
}
function launchInSecurePlayer(playerUrl, payload) {
  const frame = el('camPlayerFrame');
  if (!frame || !playerUrl) return;
  pendingPlayerPayload = payload;
  el('camImg').style.display = 'none';
  el('camVideo').style.display = 'none';
  if (frame.getAttribute('src') !== playerUrl) {
    playerFrameReady = false;
    frame.src = playerUrl;
  } else if (playerFrameReady && frame.contentWindow) {
    frame.contentWindow.postMessage(Object.assign({ target: 'anycubic-cam-player', action: 'play' }, payload), '*');
    pendingPlayerPayload = null;
  }
}
window.addEventListener('message', (ev) => {
  const msg = ev.data || {};
  if (msg.source !== 'anycubic-cam-player') return;
  const frame = el('camPlayerFrame');
  if (msg.type === 'ready') {
    playerFrameReady = true;
    if (pendingPlayerPayload && camActive && frame && frame.contentWindow) {
      frame.contentWindow.postMessage(Object.assign({ target: 'anycubic-cam-player', action: 'play' }, pendingPlayerPayload), '*');
      pendingPlayerPayload = null;
    }
    return;
  }
  if (!camActive) return;
  if (msg.type === 'status') {
    setCamButtonsState('connecting', 'Connecting...');
    showCamOverlay(msg.title || 'Connecting...', msg.hint || '');
    if (frame) frame.style.display = 'block'; // under the message: some web views load no video in a hidden frame
  } else if (msg.type === 'live') {
    el('camOverlay').style.display = 'none';
    if (frame) frame.style.display = 'block';
    camLiveSince = Date.now();
    setCamButtonsState('live', msg.label || 'LIVE');
  } else if (msg.type === 'error') {
    cameraFailed(msg.title || 'Camera failed', msg.hint || 'Could not play camera stream.', msg.retry !== false);
  }
});

// The picture broke off or never came: try again a few times, each time with new access data.
const CAM_RETRY_MS = [2000, 5000, 10000];
let camRetries = 0;
let camRetryTimer = null;
let camLiveSince = 0;
function cameraFailed(title, hint, retry) {
  if (camLiveSince && Date.now() - camLiveSince > 60000) camRetries = 0;
  camLiveSince = 0;
  clearTimeout(camRetryTimer);
  if (!retry || camRetries >= CAM_RETRY_MS.length) {
    setCamButtonsState('error', 'Error');
    showCamOverlay(title, retry ? `${hint} Click Play to try again.` : hint);
    return;
  }
  const wait = CAM_RETRY_MS[camRetries++];
  setCamButtonsState('connecting', 'Reconnecting...');
  showCamOverlay(title, `${hint} Trying again (${camRetries} of ${CAM_RETRY_MS.length})...`);
  camRetryTimer = setTimeout(() => { if (camActive) startCamera(true); }, wait);
}

function renderCustomCameraUrl(url) {
  teardownActivePlayers();
  const low = url.toLowerCase();
  const mode = el('camModeSel').value;
  const img = el('camImg');
  const vid = el('camVideo');

  if (low.startsWith('rtsp://')) {
    setCamButtonsState('live', 'RTSP (Device Tab)');
    showCamOverlay('RTSP Stream Configured', 'OrcaSlicer plays this RTSP stream natively in the Device tab.', url);
    return;
  }
  if (mode === 'auto' && /(\.flv|\/flv)(\?|$)/i.test(low)) {
    const snapBase = (window._playerUrl || '').trim();
    if (snapBase) {
      launchInSecurePlayer(snapBase, { mode: 'lan_flv', url });
      return;
    }
  }
  const isSnapshot = mode === 'snapshot' || (mode === 'auto' && /(\.jpe?g|snapshot|capture)(\?|$)/i.test(low));
  const isMjpeg = mode === 'mjpeg' || (mode === 'auto' && /(mjpg|mjpeg|action=stream|webcam|:8080)/i.test(low));
  setCamButtonsState('live', 'LIVE (Custom)');

  if (isSnapshot) {
    vid.style.display = 'none';
    el('camOverlay').style.display = 'none';
    img.style.display = 'block';
    const loadFrame = () => {
      const sep = url.includes('?') ? '&' : '?';
      img.src = `${url}${sep}_t=${Date.now()}`;
    };
    img.onerror = () => { setCamButtonsState('error', 'Error'); showCamOverlay('Snapshot load failed', 'Check camera URL.', url); };
    loadFrame();
    snapshotTimer = setInterval(loadFrame, 1500);
    return;
  }
  if (isMjpeg) {
    vid.style.display = 'none';
    el('camOverlay').style.display = 'none';
    img.style.display = 'block';
    img.onerror = () => { setCamButtonsState('error', 'Error'); showCamOverlay('MJPEG stream unavailable', 'Check camera URL.', url); };
    img.src = url;
    return;
  }
  img.style.display = 'none';
  el('camOverlay').style.display = 'none';
  vid.style.display = 'block';
  vid.onerror = () => { setCamButtonsState('error', 'Error'); showCamOverlay('Video stream unavailable', 'Check custom stream URL.', url); };
  vid.src = url;
  vid.play().catch(() => {});
}

function startCamera(again, auto) {
  camActive = true;
  clearTimeout(camRetryTimer);
  if (!again) { camRetries = 0; camLiveSince = 0; }
  const seq = ++camSessionSeq;
  teardownActivePlayers();
  if (customCamUrl) {
    renderCustomCameraUrl(customCamUrl);
    return;
  }
  setCamButtonsState('connecting', 'Connecting...');
  showCamOverlay('Starting camera stream...', 'Requesting live stream from Anycubic printer...');
  send('camera_play', { seq, auto: !!auto, webrtc: typeof RTCPeerConnection !== 'undefined' });
}
function stopCamera() {
  camActive = false;
  clearTimeout(camRetryTimer);
  camSessionSeq++;
  teardownActivePlayers();
  send('camera_stop');
  setCamButtonsState('stopped', 'Stopped');
  showCamOverlay('Camera preview stopped', 'Click "\u25B6 Play" to start live video.');
}
function applyCustomCamUrl() {
  customCamUrl = el('camUrlInput').value.trim();
  send('set_camera_url', { url: customCamUrl });
  if (camActive) startCamera();
}
function copyCameraUrl() {
  copyText(activeCameraUrl(), 'Camera URL copied to clipboard.');
}

// --- Cloud Helpers ---
function requestOauthUrl() {
  send('cloud_get_oauth_url', { region: el('cloudRegion').value });
}
function startBrowserCloudLogin() {
  el('cloudAutoLoginBtn').disabled = true;
  el('cloudCancelLoginBtn').style.display = 'inline-block';
  el('cloudOauthBanner').style.display = 'block';
  el('cloudOauthBanner').textContent = 'Opening browser for Anycubic Cloud sign-in...';
  send('cloud_oauth_browser_login', { region: el('cloudRegion').value });
}
function cancelBrowserCloudLogin() {
  send('cloud_oauth_cancel');
  el('cloudAutoLoginBtn').disabled = false;
  el('cloudCancelLoginBtn').style.display = 'none';
  el('cloudOauthBanner').style.display = 'none';
}
function copyOauthUrl() {
  copyText(currentOauthUrl, 'Login link copied! Open it in your browser to sign in.');
}
function copyCloudLogs() {
  copyText(el('cloudLogBox').textContent || '', 'Cloud diagnostic log copied to clipboard.');
}
function selectCloudPrinter(printerId, printerName) {
  selectedCloudPrinterId = Number(printerId || 0);
  selectedCloudPrinterName = String(printerName || '');
  updateCloudSelectedMeta();
  send('cloud_select_printer', { printer_id: selectedCloudPrinterId, printer_name: selectedCloudPrinterName });
}
const profileNotes = {};
function addPrinterProfile(printerId) {
  send('cloud_add_profile', { printer_id: Number(printerId || 0) });
}
function updateCloudSelectedMeta() {
  el('cloudSelectedMeta').textContent = selectedCloudPrinterId > 0
    ? `Selected: ${selectedCloudPrinterName || 'Printer'} (#${selectedCloudPrinterId})`
    : 'No cloud printer selected.';
}
function savePrintDefaults() {
  send('set_print_defaults', {
    vibration_compensation: !!el('defVibCali').checked,
    ai_detect: !!el('defAiDetect').checked,
  });
}
function getCloudTaskSettings() {
  return {
    auto_leveling: !!el('cloudAutoLevel').checked,
    vibration_compensation: !!el('cloudVibCali').checked,
    flow_calibration: !!el('cloudFlowCali').checked,
    timelapse: !!el('cloudTimelapse').checked,
    ai_detect: !!el('defAiDetect').checked,
  };
}
function bytesToBase64(uint8) {
  let binary = '';
  const step = 8192;
  for (let i = 0; i < uint8.length; i += step) {
    binary += String.fromCharCode.apply(null, uint8.subarray(i, i + step));
  }
  return btoa(binary);
}
function setCloudUploadProgress(pct, message, showBar = true) {
  el('cloudUploadProgWrap').style.display = showBar ? 'block' : 'none';
  el('cloudUploadProgBar').style.width = `${Math.max(0, Math.min(100, Number(pct || 0)))}%`;
  el('cloudUploadStatus').textContent = message || '';
}
async function startCloudUpload(startAfter) {
  if (cloudBusy) { toast('Cloud upload already in progress.'); return; }
  const input = el('cloudFileInput');
  const file = input && input.files && input.files[0];
  if (!file) { toast('Choose a .gcode or .gcode.3mf file first.'); return; }
  if (startAfter && !selectedCloudPrinterId) { toast('Select a Cloud printer first.'); return; }

  cloudBusy = true;
  refreshControls();
  const uploadId = `cu_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  try {
    setCloudUploadProgress(2, `Reading ${file.name}...`, true);
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    const chunkSize = 262144;
    const totalChunks = Math.max(1, Math.ceil(bytes.length / chunkSize));
    send('cloud_upload_begin', { upload_id: uploadId, filename: file.name, size: bytes.length, total_chunks: totalChunks });
    for (let i = 0; i < totalChunks; i++) {
      const slice = bytes.subarray(i * chunkSize, Math.min(bytes.length, (i + 1) * chunkSize));
      send('cloud_upload_chunk', { upload_id: uploadId, index: i, b64: bytesToBase64(slice) });
      const pct = Math.round(((i + 1) / totalChunks) * 35);
      setCloudUploadProgress(pct, `Transferring ${file.name} (${i + 1}/${totalChunks})...`, true);
      await new Promise((r) => setTimeout(r, 0));
    }
    send('cloud_upload_finish', {
      upload_id: uploadId,
      printer_id: selectedCloudPrinterId,
      start_after: !!startAfter,
      task_settings: getCloudTaskSettings(),
    });
  } catch (err) {
    cloudBusy = false;
      refreshControls();
    setCloudUploadProgress(0, `Error: ${err}`, false);
    toast(`Cloud upload error: ${err}`);
  }
}
// --- ACE slots of a Cloud print: the plugin asks, the print starts only after the choice ---
let slotJob = null;
function askSlots(msg) {
  slotJob = msg;
  el('slotFormInfo').textContent = msg.known
    ? `${msg.filename}: choose a slot for every filament of this file.`
    : `${msg.filename}: Anycubic Cloud does not say which filaments this file uses. Choose a slot for every filament number the file uses; a filament left out can print with the wrong color.`;
  const none = msg.known ? (msg.filaments.length === 1 ? 'External spool' : 'Choose a slot') : 'Not used';
  el('slotRows').innerHTML = msg.filaments.map((f) => `<div class="row">
      ${f.color ? `<span class="swatch" style="background-color:${escHtml(f.color)} !important;"></span>` : ''}
      <span style="min-width:120px;">Filament ${Number(f.paint_index) + 1}${f.material_type ? ` (${escHtml(f.material_type)})` : ''}</span>
      <select data-paint="${Number(f.paint_index)}" onchange="refreshSlotForm()">
        <option value="-1">${none}</option>
        ${msg.slots.map((s) => `<option value="${Number(s.slot)}"${s.slot === f.slot ? ' selected' : ''}>${escHtml(s.label)}: ${escHtml(s.type)} ${escHtml(s.color)}</option>`).join('')}
      </select>
      <span class="swatch" data-chosen="${Number(f.paint_index)}"></span>
      <span class="muted" data-note="${Number(f.paint_index)}"></span>
    </div>`).join('');
  el('slotForm').hidden = false;
  refreshSlotForm();
  el('slotForm').scrollIntoView({ block: 'center' });
}
function chosenSlots() {
  return Object.fromEntries([...document.querySelectorAll('#slotRows select')].map((s) => [s.dataset.paint, Number(s.value)]));
}
function refreshSlotForm() {
  if (!slotJob) return;
  const chosen = chosenSlots();
  slotJob.filaments.forEach((f) => {
    const slot = slotJob.slots.find((s) => s.slot === chosen[f.paint_index]);
    document.querySelector(`[data-chosen="${f.paint_index}"]`).style.cssText = slot ? `background-color:${slot.color} !important` : 'visibility:hidden';
    document.querySelector(`[data-note="${f.paint_index}"]`).textContent = slot && f.kind && slot.kind !== f.kind ? 'Different material!' : '';
  });
  const values = Object.values(chosen);
  el('slotStartBtn').disabled = slotJob.known ? values.length > 1 && values.includes(-1) : !values.some((v) => v >= 0);
}
function closeSlots() {
  slotJob = null;
  el('slotForm').hidden = true;
}
function confirmSlots() {
  if (!slotJob) return;
  send('cloud_slots_chosen', { job: slotJob.job, slots: chosenSlots() });
  closeSlots();
}
function cancelSlots() {
  if (!slotJob) return;
  send('cloud_slots_cancel', { job: slotJob.job });
  closeSlots();
}
function reconnectCloud() {
  el('cloudReconnectBtn').disabled = true;
  send('cloud_reconnect');
}
function cloudPrintExisting(fileId, fileName, gcodeId) {
  if (!selectedCloudPrinterId) { toast('Select a Cloud printer first.'); return; }
  send('cloud_print_file', {
    printer_id: selectedCloudPrinterId,
    file_id: fileId,
    gcode_id: gcodeId,
    filename: fileName,
    task_settings: getCloudTaskSettings(),
  });
}

// --- Control availability ---
const ACTIVE_STATES = ['printing', 'busy', 'heating', 'preheating', 'auto_leveling', 'leveling', 'downloading', 'checking', 'slicing'];
// Printer state arrives a few seconds after a command. Until it does (or 12 s pass), show the commanded state.
// Light and AI detection are never reported over Cloud, so there the last choice is only highlighted, not locked.
const expected = {};
const lastChoice = {};
function noteCommandResult(command, p) {
  const until = Date.now() + (command === 'stop' ? 30000 : 12000);
  if (command === 'pause') expected.state = { value: 'paused', until };
  else if (command === 'resume') expected.state = { value: 'printing', until };
  else if (command === 'stop') expected.state = { value: 'stopping', until };
  else if (command === 'set_dry') expected['dry' + p.box_id] = { value: Boolean(p.status), until };
  else if (command === 'auto_feed') expected['feed' + p.box_id] = { value: Boolean(p.status), until };
  else if (command === 'light') { lastChoice.light = Boolean(p.status); expected.light = { value: Boolean(p.status), until }; }
  else if (command === 'ai_detect') lastChoice.ai = Boolean(p.status);
  else if (command === 'home') { motionLockUntil = Date.now() + 20000; setTimeout(refreshControls, 20050); }
  else if (command === 'calibrate') {
    // A started calibration shows up as a busy printer; without that within 90 s it was refused
    const minutes = p.items.reduce((sum, name) => sum + CALIB_MINUTES[name], 0);
    calib = { until: Date.now() + minutes * 60000 + 120000, giveUp: Date.now() + 90000, busy: false };
    setTimeout(refreshControls, 90050);
  }
  else if (command === 'assist') expected['assist' + p.option] = { value: Boolean(p.status), until: Date.now() + 25000 };
  else if (command === 'extrude' && lastTelemetry.connection_mode === 'cloud') {
    // Progress is not reported over Cloud: allow time for heating, Stop Extruder unlocks at once
    motionLockUntil = Date.now() + 90000; extrudeUntil = Date.now() + 180000;
    setTimeout(refreshControls, 90050); setTimeout(refreshControls, 180050);
  }
  else if (command === 'extrude_stop') { motionLockUntil = 0; extrudeUntil = 0; }
  setTimeout(refreshControls, (command === 'assist' ? 25000 : until - Date.now()) + 50);
}
function settle(key, reported) {
  const e = expected[key];
  if (!e) return reported;
  if (reported === e.value || Date.now() > e.until) { delete expected[key]; return reported; }
  return e.value;
}
function jobState() {
  const raw = String(lastTelemetry.state || 'idle').toLowerCase();
  const reported = raw === 'pause' ? 'paused' : raw;
  if (expected.state && expected.state.value === 'stopping' && reported !== 'paused' && !ACTIVE_STATES.includes(reported)) delete expected.state;
  if (expected.state && expected.state.value === 'printing' && ACTIVE_STATES.includes(reported)) delete expected.state;
  return settle('state', reported);
}
const CALIB_MINUTES = { auto_leveling: 5, shaper_calibration: 2, pid_calibration: 12, active_noise_reduction: 16 };
function calibRunning(state) {
  if (!calib) return false;
  const active = ACTIVE_STATES.includes(state);
  if (active) calib.busy = true;
  if (Date.now() > calib.until || (calib.busy && !active) || (!calib.busy && Date.now() > calib.giveUp)) calib = null;
  return calib !== null;
}
function calibItems() {
  return [...document.querySelectorAll('[data-calib]')].filter((b) => b.checked && !b.parentElement.hidden).map((b) => b.dataset.calib);
}
function startCalibration() {
  // It cannot be cancelled, so the first click only asks for confirmation
  if (Date.now() < calibConfirmUntil) { calibConfirmUntil = 0; ctrl('calibrate', { items: calibItems() }); return; }
  calibConfirmUntil = Date.now() + 6000;
  setTimeout(refreshControls, 6050);
  refreshControls();
}
function setAssist(box) { ctrl('assist', { option: Number(box.dataset.assist), status: box.checked ? 1 : 0 }); }
function aceId() { return Number(el('dryBox').value || 0); }
function lockIf(id, cond) { if (cond) el(id).disabled = true; }

function refreshControls() {
  const t = lastTelemetry;
  const connected = Boolean(t.connected);
  const isCloud = t.connection_mode === 'cloud';
  const state = jobState();
  const paused = state === 'paused';
  const stopping = state === 'stopping';
  const active = ACTIVE_STATES.includes(state);
  const idle = connected && !active && !paused && !stopping;
  const waiting = pendingCommands.size > 0;
  const calibrating = calibRunning(state);
  document.documentElement.dataset.conn = isCloud ? 'cloud' : 'lan';

  const allowed = {
    session: Boolean(t.ip),
    conn: connected && !waiting,
    heat: connected && !waiting && !calibrating,
    idle: idle && !waiting && !calibrating,
    motion: idle && !waiting && !calibrating && Date.now() >= motionLockUntil,
    extstop: connected && !waiting && Date.now() < extrudeUntil,
    notprinting: connected && !active && !stopping && !waiting && !calibrating && Date.now() >= motionLockUntil,
    // LAN state names differ between firmwares, so an unknown LAN state never locks the job buttons
    job: connected && !waiting && !stopping && !calibrating && (!isCloud || active || paused),
    signed: cloudSignedIn,
    upload: cloudSignedIn && !cloudBusy,
    cloudprint: cloudSignedIn && !cloudBusy && selectedCloudPrinterId > 0 && (!isCloud || !t.ip || (idle && !calibrating)),
  };
  document.querySelectorAll('[data-req]').forEach((b) => { b.disabled = !allowed[b.dataset.req] || b.dataset.lock === '1'; });
  lockIf('btnPause', paused);
  lockIf('btnResume', active);
  // Stop stays available while another command is still being sent
  const stopPending = [...pendingCommands.values()].some((p) => p.command === 'stop');
  if (connected && !stopPending && !stopping && !calibrating && (!isCloud || active || paused)) el('btnStop').disabled = false;

  el('cloudExtruder').hidden = el('cloudExtruderHelp').hidden = t.extrude_supported === false;

  // Calibration: LAN firmware that does not report its properties only gets the classic auto leveling
  let anyCalib = false;
  document.querySelectorAll('[data-calib]').forEach((b) => {
    const known = t.calibrations || {};
    const show = isCloud ? known[b.dataset.calib] !== false : b.dataset.calib === 'auto_leveling' || Boolean(t.calibrations);
    b.parentElement.hidden = !show;
    b.disabled = !allowed.motion;
    anyCalib = anyCalib || show;
  });
  el('calibCard').hidden = !anyCalib;
  const items = calibItems();
  const minutes = items.reduce((sum, name) => sum + CALIB_MINUTES[name], 0);
  const confirming = Date.now() < calibConfirmUntil;
  lockIf('btnCalib', !items.length);
  el('btnCalib').classList.toggle('danger', confirming);
  el('btnCalib').textContent = calibrating ? 'Calibrating...' : confirming ? `Confirm: about ${minutes} min, cannot be cancelled` : `Start Calibration${minutes ? ` (~${minutes} min)` : ''}`;
  if (calibrating) el('jobState').textContent = 'CALIBRATING';

  // Print assist: only the options this printer has
  const assist = t.assist || {};
  el('assistRow').hidden = !connected || !Object.keys(assist).length;
  document.querySelectorAll('[data-assist]').forEach((b) => {
    const id = b.dataset.assist;
    b.parentElement.hidden = !(id in assist);
    b.disabled = !allowed.conn;
    const sending = [...pendingCommands.values()].some((c) => c.command === 'assist' && String(c.params.option) === id);
    if (!sending) b.checked = Boolean(settle('assist' + id, assist[id]));
  });
  el('flushRow').hidden = !isCloud && !t.assist;
  const flush = el('flushInput').value;
  lockIf('btnFlush', flush === '' || !(Number(flush) >= 0 && Number(flush) <= 600));
  el('flushNow').textContent = t.flush_volume === null || t.flush_volume === undefined ? '' : `now ${t.flush_volume}`;

  // ACE unit: only what the selected unit can do right now
  const boxes = t.ace_boxes || [];
  el('aceControls').hidden = !connected || !boxes.length;
  const box = boxes.find((b) => b.id === aceId());
  const dry = (t.drying_status || []).find((d) => d.box_id === aceId());
  const drying = settle('dry' + aceId(), dry ? Boolean(dry.status) : undefined);
  lockIf('btnDryStart', drying === true);
  lockIf('btnDryStop', drying === false);
  el('dryTemp').disabled = el('dryDur').disabled = drying === true;
  const autoFeed = settle('feed' + aceId(), box && box.auto_feed !== null ? box.auto_feed : undefined);
  lockIf('btnFeedOn', autoFeed === true);
  lockIf('btnFeedOff', autoFeed === false);

  const light = !isCloud && t.light_known ? settle('light', Boolean(t.light)) : undefined;
  lockIf('btnLightOn', light === true);
  lockIf('btnLightOff', light === false);
  const shownLight = light === undefined ? lastChoice.light : light;
  el('btnLightOn').classList.toggle('current', shownLight === true);
  el('btnLightOff').classList.toggle('current', shownLight === false);
  el('btnAiOn').classList.toggle('current', lastChoice.ai === true);
  el('btnAiOff').classList.toggle('current', lastChoice.ai === false);
  el('chamberFans').hidden = !/\bS1\b/i.test(`${t.model || ''} ${t.device_name || ''}`) && !['20025', '20029', '20031'].includes(String(t.model_id || ''));

  // Connection, camera and account
  const ip = el('ipInput').value.trim();
  el('btnScan').disabled = scanning;
  el('btnConnect').disabled = !ip || (connected && !isCloud && ip === t.ip);
  el('btnDisconnect').disabled = !t.ip;
  el('camPlayBtn').disabled = camState === 'connecting' || camState === 'live' || !(connected || customCamUrl);
  el('camStopBtn').disabled = camState === 'stopped';
  el('btnCopyCam').disabled = !activeCameraUrl();
  el('cloudAutoLoginBtn').hidden = cloudSignedIn;
  el('cloudLoginHelp').hidden = cloudSignedIn;
  el('cloudLogoutBtn').hidden = !cloudSignedIn;
  el('cloudRegion').disabled = cloudSignedIn;
}

// --- Telemetry Rendering ---
function renderTelemetry(t) {
  if (!t) return;
  const printerChanged = String(t.ip || '') !== String(lastTelemetry.ip || '');
  if (printerChanged) {
    [expected, lastChoice].forEach((o) => Object.keys(o).forEach((k) => delete o[k]));
    motionLockUntil = 0;
    extrudeUntil = 0;
    calib = null;
    calibConfirmUntil = 0;
  }
  lastTelemetry = t;
  const isCloud = t.connection_mode === 'cloud';
  const pill = el('connPill');
  pill.textContent = t.connected ? (isCloud ? (t.live ? 'Connected (Cloud, live)' : 'Connected (Cloud)') : 'Connected (LAN)') : (isCloud ? (t.last_error ? 'No connection (Cloud)' : 'Printer offline (Cloud)') : 'Disconnected');
  pill.className = 'pill ' + (t.connected ? 'ok' : 'err');
  const titlePart = t.device_name && t.model && t.device_name !== t.model ? `${t.device_name} · ${t.model}` : (t.model || t.device_name || 'Anycubic');
  el('modelMeta').textContent = `${titlePart} (${t.ip || '-'}) ${t.firmware ? '· FW ' + t.firmware : ''}`;
  if (!isCloud && t.ip && !el('ipInput').value) el('ipInput').value = t.ip;
  el('jobState').textContent = String(t.state || 'idle').toUpperCase();
  el('jobName').textContent = t.job_name || 'Ready';
  const pct = Number(t.progress || 0);
  el('progBar').style.width = `${Math.max(0, Math.min(100, pct))}%`;
  el('progVal').textContent = `${pct}%`;
  el('layerVal').textContent = `${t.curr_layer || 0} / ${t.total_layers || 0}`;
  el('remainVal').textContent = formatSeconds(t.remain_time);
  el('nozzleVal').textContent = `${Number(t.nozzle_temp || 0).toFixed(1)} / ${Number(t.target_nozzle_temp || 0).toFixed(0)} °C`;
  el('bedVal').textContent = `${Number(t.bed_temp || 0).toFixed(1)} / ${Number(t.target_bed_temp || 0).toFixed(0)} °C`;
  if (t.speed_mode && document.activeElement !== el('speedSel')) el('speedSel').value = String(t.speed_mode);
  el('alertBox').textContent = t.last_error ? `Alert${t.last_error_code ? ' (' + t.last_error_code + ')' : ''}: ${t.last_error}` : '';

  const newCamUrl = String(t.camera_url || '').trim();
  if (newCamUrl && newCamUrl !== printerCamUrl) {
    printerCamUrl = newCamUrl;
  }

  const slots = t.filaments || [];
  const wrap = el('slotsWrap');
  if (!slots.length) {
    wrap.innerHTML = '<div class="muted">No ACE Pro slots reported yet.</div>';
  } else {
    wrap.innerHTML = slots.map((s) => {
      const col = escHtml(s.color || '#afafaf');
      const unit = (t.ace_boxes || []).find((b) => b.id === s.box_id);
      const noFeed = s.loaded || s.available === false ? '1' : '';
      const noRetract = unit && unit.loaded_known && !s.loaded ? '1' : '';
      const title = s.source === 'external' ? 'External' : s.source === 'rack' && s.box_id < 0 ? `Holder ${s.box_slot + 1}` : `ACE ${(s.box_id >= 0 ? s.box_id + 1 : 1)} Slot ${s.box_slot + 1}`;
      return `<div class="slot" style="border-top:4px solid ${col} !important;">
        <div class="slot-head"><span class="swatch" style="background-color:${col} !important;"></span><span>${escHtml(title)}</span>${s.loaded ? '<span class="pill ok" style="margin-left:auto;">Loaded</span>' : ''}</div>
        <div class="muted"><b>${escHtml(s.type || '?')}</b> &middot; ${escHtml(s.brand || 'Anycubic')} &middot; <code>${col.toUpperCase()}</code></div>
        ${s.sku ? `<div class="muted">SKU: <code>${escHtml(s.sku)}</code></div>` : ''}
        ${s.profile ? `<div class="muted">Filament: <b>${escHtml(s.profile)}</b></div>` : ''}
        ${isCloud && s.box_id < 0 ? '' : `<div class="row">
          <button data-req="notprinting" data-lock="${noFeed}" onclick='ctrl("feed", {box_id:${Number(s.box_id)}, slot:${Number(s.box_slot)}, type:${jsArg(s.type)}})'>Feed</button>
          <button data-req="notprinting" data-lock="${noRetract}" onclick='ctrl("unfeed", {box_id:${Number(s.box_id)}, slot:${Number(s.box_slot)}})'>Retract</button>
        </div>`}
        ${s.source !== 'external' && s.available !== false ? `<div class="row"><button onclick='openTagForm(${jsArg(slotRule(s))})'>Assign filament</button></div>` : ''}
      </div>`;
    }).join('');
  }

  const dry = t.drying_status || [];
  el('dryStatus').textContent = dry.length
    ? dry.map((d) => {
        const unit = (t.ace_boxes || []).find((b) => b.id === d.box_id) || {};
        const now = [unit.temp ? `${Math.round(unit.temp)}°C` : '', unit.humidity ? `humidity ${Math.round(unit.humidity)}%` : ''].filter(Boolean).join(', ');
        return `ACE ${d.box_id + 1}: ${d.status ? 'DRYING ' + d.target_temp + '°C (' + d.remain_time + 'm left)' : 'Idle'}${now ? ` (${now})` : ''}`;
      }).join(' | ')
    : '';

  const files = (t.files && t.files[filesSource]) || [];
  if (files.length) {
    el('filesList').innerHTML = files.map((f) => {
      const fn = typeof f === 'string' ? f : (f.filename || f.name || JSON.stringify(f));
      const print = filesSource === 'video' ? '' : `<button class="primary" data-req="idle" onclick='ctrl("print_file", {filename:${jsArg(fn)}, source:${jsArg(filesSource)}})'>Print</button>`;
      return `<div class="file-item"><span>${escHtml(fn)}</span><span class="row">${print}
        <button class="danger" data-req="idle" onclick='ctrl("delete_file", {filename:${jsArg(fn)}, source:${jsArg(filesSource)}})'>Del</button>
      </span></div>`;
    }).join('');
  } else {
    el('filesList').innerHTML = '<div class="muted">No files listed. Click Local, USB, or Video to read them from the printer.</div>';
  }
  const units = (t.ace_boxes || []).map((b) => b.id);
  const sel = el('dryBox');
  if (sel.dataset.units !== units.join()) {
    const prev = sel.value;
    sel.dataset.units = units.join();
    sel.innerHTML = units.map((id) => `<option value="${Number(id)}">ACE ${Number(id) + 1}</option>`).join('');
    if (units.includes(Number(prev)) && prev !== '') sel.value = prev;
  }
  if (printerChanged && cloudPrinters.length) renderCloudPrinters();
  else showActivePrinterOnline();
  refreshControls();
}

// --- RFID tags / filament assignment ---
let tagRules = [];
let tagFilaments = [];
let tagEdited = null;
let tagWanted = '';
function slotRule(s) {
  return { sku: s.sku || '', material: s.sku ? '' : (s.type || ''), color: s.color || '' };
}
function openTagForm(rule, edited = null) {
  tagEdited = edited;
  tagWanted = rule.filament_id || '';
  el('tagSku').value = rule.sku || '';
  el('tagMaterial').value = rule.material || '';
  el('tagUseColor').checked = Boolean(rule.color);
  el('tagColor').value = String(rule.color || '#ffffff').slice(0, 7).toLowerCase();
  el('tagForm').hidden = false;
  el('tagForm').style.display = 'flex';
  el('tagForm').scrollIntoView({ block: 'nearest' });
  send('tag_filaments');
}
function closeTagForm() {
  tagEdited = null;
  el('tagForm').hidden = true;
  el('tagForm').style.display = 'none';
}
function renderTagFilaments() {
  // An edited entry may use a filament that does not suit the printer selected now
  const kept = tagEdited && !tagFilaments.some((f) => f.filament_id === tagEdited.filament_id) ? [tagEdited] : [];
  const list = kept.concat(tagFilaments);
  el('tagProfile').innerHTML = `<option value="">${list.length ? 'Choose a filament...' : 'No filaments found'}</option>` +
    list.map((f) => `<option value="${escHtml(f.filament_id)}">${escHtml(f.profile)} (${escHtml(f.filament_type)})</option>`).join('');
  el('tagProfile').value = tagWanted;
}
function saveTagRule() {
  const id = el('tagProfile').value;
  const f = tagFilaments.find((x) => x.filament_id === id) || (tagEdited && tagEdited.filament_id === id ? tagEdited : null);
  if (!f) { toast('Choose a filament.'); return; }
  const rule = {
    sku: el('tagSku').value.trim(), material: el('tagMaterial').value.trim(),
    color: el('tagUseColor').checked ? el('tagColor').value : '',
    profile: f.profile, filament_id: f.filament_id, filament_type: f.filament_type,
  };
  if (!rule.sku && !rule.material) { toast('Enter a SKU or a material.'); return; }
  send('tag_rule_save', { rule, replaces: tagEdited });
}
function renderTagRules() {
  el('tagRules').innerHTML = tagRules.length ? tagRules.map((r, i) => {
    const when = [r.sku, r.material].filter(Boolean).map((x) => `<code>${escHtml(x)}</code>`).join(' + ');
    const col = r.color ? `<span class="swatch" style="display:inline-block; vertical-align:middle; background-color:${escHtml(r.color)} !important;"></span> <code>${escHtml(r.color)}</code>` : 'any color';
    return `<div class="file-item"><span>${when} &middot; ${col} &rarr; <b>${escHtml(r.profile)}</b></span><span class="row">
      <button onclick="openTagForm(tagRules[${i}], tagRules[${i}])">Edit</button>
      <button class="danger" onclick="send('tag_rule_delete', { rule: tagRules[${i}] })">Del</button>
    </span></div>`;
  }).join('') : '<div class="muted">No entries yet.</div>';
}
function copySlotReport() {
  const t = lastTelemetry;
  const slots = (t.filaments || []).filter((s) => s.raw).map((s) => ({ ace: s.box_id + 1, slot: s.box_slot + 1, assigned: s.profile || '', reported: s.raw }));
  if (!slots.length) { toast('No ACE slots reported yet.'); return; }
  copyText(JSON.stringify({ plugin: '@PLUGIN_VERSION@', mode: t.connection_mode === 'cloud' ? (t.live ? 'cloud live' : 'cloud') : 'lan', model: t.model || '', firmware: t.firmware || '', slots }, null, 2), 'Slot report copied.');
}

// "status" is 1 for printers that are off as well, so it counts only when the entry has nothing better.
// The active printer is read every few seconds and is newer than the list.
function cloudPrinterOnline(p) {
  const t = lastTelemetry;
  if (t.connection_mode === 'cloud' && String(t.device_id) === String(p.id || p.printer_id) && (t.connected || (t.model_id && !t.last_error))) return Boolean(t.connected);
  const value = [p.device_status, p.online, p.status].find((v) => v !== undefined && v !== null);
  return ['1', 'true'].includes(String(value).toLowerCase());
}
// Only the label: drawing the whole list again would swallow a click on it
function showActivePrinterOnline() {
  const p = cloudPrinters.find((x) => String(x.id || x.printer_id) === String(lastTelemetry.device_id));
  const label = p && el(`cloudOnline${Number(p.id || p.printer_id)}`);
  if (!label) return;
  const online = cloudPrinterOnline(p);
  label.textContent = online ? 'Online' : 'Offline';
  label.className = 'pill ' + (online ? 'ok' : '');
}
function renderCloudPrinters() {
  el('cloudList').innerHTML = cloudPrinters.length
    ? cloudPrinters.map((p) => {
        const pid = Number(p.id || p.printer_id || 0);
        const pname = String(p.name || p.printer_name || p.device_name || 'Printer');
        const model = String(p.model || p.machine_name || '');
        const online = cloudPrinterOnline(p);
        const active = pid > 0 && lastTelemetry.connection_mode === 'cloud' && String(lastTelemetry.device_id) === String(pid);
        return `<div class="file-item">
          <span><b>${escHtml(pname)}</b> (#${pid}) ${model ? '&middot; ' + escHtml(model) : ''}</span>
          <span class="row">
            <span id="cloudOnline${pid}" class="pill ${online ? 'ok' : ''}">${online ? 'Online' : 'Offline'}</span>
            <button id="addProfile${pid}" title="Adds this printer to the printer list in Prepare as a separate profile. Existing profiles are not changed." onclick="addPrinterProfile(${pid})">${escHtml(profileNotes[pid] || 'Add to printer list')}</button>
            <button ${active ? 'disabled' : ''} onclick='selectCloudPrinter(${pid}, ${jsArg(pname)})'>${active ? 'Active' : 'Select'}</button>
          </span>
        </div>`;
      }).join('')
    : '<div class="muted">No printers returned.</div>';
}

function handleMessage(msg) {
  if (!msg || typeof msg !== 'object') return;
  if (msg.type === 'telemetry') renderTelemetry(msg.data);
  else if (msg.type === 'toast') toast(msg.message || '');
  else if (msg.type === 'profile_added') {
    profileNotes[msg.printer_id] = msg.created ? 'Added - restart OrcaSlicer' : 'On the printer list';
    const button = el(`addProfile${msg.printer_id}`);  // not the whole list: that would swallow a click on the next printer
    if (button) button.textContent = profileNotes[msg.printer_id];
    toast(msg.message || '');
  }
  else if (msg.type === 'command_done') commandDone(msg);
  else if (msg.type === 'connection') {
    if (!msg.connected) {
      el('connPill').textContent = 'Not connected';
      el('connPill').className = 'pill err';
      el('modelMeta').textContent = `${msg.ip || ''}: ${msg.message || 'connection failed'}`;
    }
  }
  else if (msg.type === 'oauth_url') {
    currentOauthUrl = msg.url || '';
    el('cloudOauthUrlBox').textContent = currentOauthUrl;
  } else if (msg.type === 'oauth_status') {
    const waiting = Boolean(msg.waiting);
    el('cloudAutoLoginBtn').disabled = waiting;
    el('cloudCancelLoginBtn').style.display = waiting ? 'inline-block' : 'none';
    const banner = el('cloudOauthBanner');
    banner.style.display = msg.message ? 'block' : 'none';
    banner.textContent = msg.message || '';
    if (!waiting && msg.message) toast(msg.message);
  } else if (msg.type === 'camera_config') {
    customCamUrl = String(msg.custom_camera_url || '').trim();
    el('camUrlInput').value = customCamUrl;
    refreshControls();
  } else if (msg.type === 'tag_rules') {
    tagRules = msg.rules || [];
    renderTagRules();
    if (msg.saved) closeTagForm();
  } else if (msg.type === 'tag_filaments') {
    tagFilaments = msg.filaments || [];
    renderTagFilaments();
  } else if (msg.type === 'print_defaults') {
    if (el('defVibCali')) el('defVibCali').checked = Boolean(msg.vibration_compensation);
    if (el('defAiDetect')) el('defAiDetect').checked = Boolean(msg.ai_detect);
  } else if (msg.type === 'discovered') {
    scanning = false;
    refreshControls();
    const sel = el('discoveredSelect');
    const list = msg.printers || [];
    sel.innerHTML = '<option value="">Discovered (' + list.length + ')</option>' +
      list.map((p) => `<option value="${escHtml(p.ip)}">${escHtml(p.dev_name)} (${escHtml(p.ip)})</option>`).join('');
    if (list.length) toast(`Found ${list.length} Anycubic printer(s) on LAN`);
  } else if (msg.type === 'cloud_state') {
    const pill = el('cloudPill');
    const dot = el('cloudTabDot');
    el('cloudExpiredNote').hidden = !msg.expired;
    el('cloudReconnectRow').hidden = !msg.can_reconnect;
    el('cloudReconnectBtn').disabled = false;
    if (msg.expired) {
      pill.textContent = msg.can_reconnect ? 'Session ended' : 'Session ended - sign in again';
      pill.className = 'pill err';
      dot.textContent = 'EXPIRED';
      dot.className = 'pill err';
    } else if (msg.configured) {
      const reg = String(msg.region || 'en').toUpperCase();
      pill.textContent = msg.user_name ? `${msg.user_name} (${reg})` : `Signed in (${reg})`;
      pill.className = 'pill ok';
      dot.textContent = 'ON';
      dot.className = 'pill ok';
    } else {
      pill.textContent = 'Not signed in';
      pill.className = 'pill';
      dot.textContent = 'OFF';
      dot.className = 'pill';
    }
    if (msg.region) el('cloudRegion').value = msg.region;
    selectedCloudPrinterId = Number(msg.printer_id || 0);
    selectedCloudPrinterName = String(msg.printer_name || '');
    updateCloudSelectedMeta();
    cloudSignedIn = Boolean(msg.configured) && !msg.expired;
    if (!cloudSignedIn) {
      cloudPrinters = [];
      el('cloudList').innerHTML = '<div class="muted">Sign in above to view printers bound to your Anycubic Cloud account.</div>';
      el('cloudFilesList').innerHTML = '<div class="muted">Sign in to view files stored in your Anycubic Cloud account.</div>';
    }
    if (cloudPrinters.length) renderCloudPrinters();
    refreshControls();
  } else if (msg.type === 'cloud_printers') {
    cloudPrinters = msg.printers || [];
    renderCloudPrinters();
  } else if (msg.type === 'cloud_files') {
    const files = msg.files || [];
    el('cloudFilesList').innerHTML = files.length
      ? files.map((f) => {
          const fid = f.id ?? f.file_id ?? f.gcode_id ?? '';
          const fname = String(f.name || f.filename || f.old_filename || `File #${fid}`);
          return `<div class="file-item">
            <span>${escHtml(fname)}</span>
            <button class="primary" data-req="cloudprint" onclick='cloudPrintExisting(${jsArg(fid)}, ${jsArg(fname)}, ${jsArg(Number(f.gcode_id) || 0)})'>Print</button>
          </div>`;
        }).join('')
      : '<div class="muted">No cloud files found.</div>';
    refreshControls();
  } else if (msg.type === 'choose_slots') {
    askSlots(msg);
  } else if (msg.type === 'cloud_logs') {
    const lines = msg.lines || [];
    el('cloudLogBox').textContent = lines.length ? lines.join('\n') : 'No Cloud events logged yet.';
    el('cloudLogBox').scrollTop = el('cloudLogBox').scrollHeight;
  } else if (msg.type === 'cloud_log_line') {
    const box = el('cloudLogBox');
    const prev = box.textContent === 'No Cloud events logged yet.' ? '' : box.textContent;
    box.textContent = prev ? (prev + '\n' + msg.line) : msg.line;
    box.scrollTop = box.scrollHeight;
  } else if (msg.type === 'camera_stream_config') {
    if (!camActive) return;
    if (msg.player_url) window._playerUrl = msg.player_url;
    if (msg.mode === 'cloud_webrtc' && msg.creds && msg.player_url) {
      launchInSecurePlayer(msg.player_url, { mode: 'cloud_webrtc', creds: msg.creds });
    } else if (msg.mode === 'lan_flv' && msg.url) {
      printerCamUrl = msg.url;
      if (/(\.flv|\/flv)(\?|$)/i.test(msg.url) && msg.player_url) {
        launchInSecurePlayer(msg.player_url, { mode: 'lan_flv', url: msg.url });
      } else {
        renderCustomCameraUrl(msg.url);
      }
    }
  } else if (msg.type === 'camera_browser_only') {
    if (camActive && msg.url) showCameraInBrowser(msg.url);
    else if (camActive) stopCamera();
  } else if (msg.type === 'camera_browser_result') {
    if (el('camBrowserBtn').style.display !== 'none') el('camOverlayHint').textContent = msg.message;
  } else if (msg.type === 'camera_error') {
    if (!camActive) return;
    cameraFailed('Camera unavailable', String(msg.message || 'Could not start camera stream.'), camRetries > 0);
  } else if (msg.type === 'camera_command') {
    if (msg.command === 'play' && !camActive) startCamera(false, true);
    else if (msg.command === 'stop' && camActive) stopCamera();
  } else if (msg.type === 'cloud_upload_progress') {
    const pct = Number(msg.pct || 0);
    setCloudUploadProgress(pct, msg.message || '', !msg.done || pct > 0);
    if (msg.done) {
      cloudBusy = false;
      refreshControls();
      if (msg.error) toast(`Cloud error: ${msg.error}`);
      else if (msg.message) toast(msg.message);
    }
  }
}

if (window.orca && typeof window.orca.onMessage === 'function') {
  window.orca.onMessage(handleMessage);
}
window.addEventListener('DOMContentLoaded', () => { refreshControls(); send('init'); });
</script>
</body>
</html>
""".replace("@PLUGIN_VERSION@", __version__)


class AnycubicWorkbenchPage(PagesPluginCapabilityBase):
    """Native OrcaSlicer 2.5+ main-window tab providing full Anycubic Workbench controls."""

    def __init__(self) -> None:
        super().__init__()
        self._listener_attached = False
        self._upload_lock = threading.Lock()
        self._cloud_uploads: Dict[str, Dict[str, Any]] = {}
        self._waiting_prints: Dict[str, Dict[str, Any]] = {}  # Cloud prints for which the page asks for ACE slots

    def get_name(self) -> str:
        return "Anycubic Workbench"

    def get_ui(self) -> str:
        agent = get_active_agent()
        if agent is not None:
            wb_url = agent.get_workbench_server_url()
            if wb_url:
                # Redirect top-level WebView to http://127.0.0.1:<port>/workbench.html so Chromium/WebView2
                # treats the document as a true Secure Context (enabling window.crypto.subtle for Agora & AWS WebRTC).
                return (
                    '<!DOCTYPE html><html><head><meta charset="utf-8" />'
                    '<style>html,body{margin:0;height:100%;background:#161920;color:#e6eaf2;'
                    'font-family:sans-serif;display:flex;align-items:center;justify-content:center;}</style>'
                    '</head><body><div>Loading Anycubic Workbench...</div>'
                    f'<script>window.location.replace({json.dumps(wb_url)});</script>'
                    '</body></html>'
                )
        return WORKBENCH_HTML

    def get_icon(self) -> str:
        # Image bundled with OrcaSlicer. In a narrow window OrcaSlicer shows tabs as icons only,
        # so without an icon the tab becomes invisible.
        return "tab_multi_active"

    def on_load(self) -> None:
        self._attach_listener()
        add_cloud_log_listener(self._on_cloud_log_line)

    def on_unload(self) -> None:
        remove_cloud_log_listener(self._on_cloud_log_line)
        with self._upload_lock:
            self._cloud_uploads.clear()
            self._waiting_prints.clear()
        agent = get_active_agent()
        if agent and self._listener_attached:
            agent.remove_page_listener(self._on_agent_event)
            self._listener_attached = False

    def _on_cloud_log_line(self, line: str) -> None:
        try:
            self.post_message({"type": "cloud_log_line", "line": line})
        except Exception:
            pass

    def _attach_listener(self) -> None:
        agent = get_active_agent()
        if agent and not self._listener_attached:
            agent.add_page_listener(self._on_agent_event)
            self._listener_attached = True

    def _on_agent_event(self, event: Dict[str, Any]) -> None:
        try:
            self.post_message(event)
        except Exception:
            pass

    def _print_with_slots(self, agent: Any, client: Any, printer_id: int, filename: str, used: List[Dict[str, Any]],
                          start: Callable[[List[Dict[str, Any]]], None], cancelled: Callable[[], None]) -> None:
        """start(mapping) at once if the printer has no filled slots, otherwise after the user has chosen them.
        used = the filaments of the file; empty = not known."""
        slots = usable_slots(agent.print_filaments(client, printer_id))
        if not slots:
            start([])
            return
        suggested = suggest_slots(used, slots, lambda name: orca_filament(name)[0].upper())
        ask = used or [{"paint_index": i, "material_type": "", "paint_color": None} for i in range(max(4, len(slots)))]
        job = uuid.uuid4().hex
        with self._upload_lock:
            replaced = list(self._waiting_prints.values())  # only the last question is on the screen
            self._waiting_prints.clear()
            self._waiting_prints[job] = {"start": start, "cancelled": cancelled, "ask": ask, "slots": slots, "known": bool(used)}
        for old in replaced:
            old["cancelled"]()
        self.post_message({
            "type": "choose_slots", "job": job, "filename": filename, "known": bool(used),
            "filaments": [{
                "paint_index": f["paint_index"], "material_type": f["material_type"],
                "kind": orca_filament(f["material_type"])[0].upper() if f["material_type"] else "",
                "color": "#%02X%02X%02X" % tuple(f["paint_color"]) if f["paint_color"] else "",
                "slot": suggested.get(f["paint_index"], -1),
            } for f in ask],
            "slots": [{
                "slot": int(s["slot"]), "type": str(s.get("type") or ""), "color": str(s.get("color") or ""),
                "kind": orca_filament(str(s.get("type") or ""))[0].upper(),
                "label": f"Holder {int(s['box_slot']) + 1}" if int(s.get("box_id", 0)) < 0
                else f"ACE {int(s['box_id']) + 1} Slot {int(s['box_slot']) + 1}",
            } for s in slots],
        })

    def _slots_answered(self, data: Dict[str, Any], start: bool) -> None:
        with self._upload_lock:
            job = self._waiting_prints.pop(str(data.get("job") or ""), None)
        if job is None:
            if start:
                self.post_message({"type": "toast", "message": "This print is no longer waiting. Start it again."})
            return
        if not start:
            job["cancelled"]()
            return
        raw = data.get("slots") if isinstance(data.get("slots"), dict) else {}
        chosen = {int(paint): int(slot) for paint, slot in raw.items() if int(slot) >= 0}
        used = job["ask"] if job["known"] else [f for f in job["ask"] if f["paint_index"] in chosen]
        try:
            # A single filament without a slot is the external spool
            mapping = [] if job["known"] and len(used) == 1 and not chosen else mapping_for(used, job["slots"], chosen)
            if not mapping and not job["known"]:
                raise ValueError("Choose at least one slot.")
        except ValueError as exc:
            job["cancelled"]()
            self.post_message({"type": "toast", "message": str(exc)})
            return
        threading.Thread(target=job["start"], args=(mapping,), daemon=True).start()

    def on_message(self, data: Any) -> None:
        self._attach_listener()
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except Exception:
                return
        if not isinstance(data, dict):
            return

        action = str(data.get("action") or "")
        agent = get_active_agent()
        if agent is None:
            self.post_message({"type": "toast", "message": "Anycubic Printer Agent is not loaded."})
            return

        if action == "init":  # a new page starts with the camera stopped
            agent.set_browser_camera(False)
        if action == "init" or action == "refresh":
            cstate = agent.get_cloud_state()
            self.post_message({"type": "cloud_state", **cstate})
            self.post_message({"type": "oauth_url", "url": build_oauth_login_url(cstate.get("region", "en"))})
            self.post_message({"type": "camera_config", "custom_camera_url": agent.get_custom_camera_url()})
            self.post_message({"type": "print_defaults", **agent.get_print_defaults()})
            self.post_message({"type": "tag_rules", "rules": get_rules()})
            self.post_message({"type": "cloud_logs", "lines": get_cloud_logs()})
            if action == "init" and agent.consume_pending_device_play():
                self.post_message({"type": "camera_command", "command": "play"})
            session = agent.get_session()
            if session:
                session.query_all()
                self.post_message({"type": "telemetry", "data": session.public_telemetry()})
            else:
                csess = agent.get_cloud_session()
                if csess is not None:
                    self.post_message({"type": "telemetry", "data": csess.public_telemetry()})
                    if action == "refresh":
                        csess.refresh_async()
                elif cstate.get("configured") and int(cstate.get("printer_id") or 0) > 0:
                    agent.connect_cloud_printer(int(cstate["printer_id"]), str(cstate.get("printer_name") or ""))
            if cstate.get("configured"):
                client = agent.get_cloud_client()
                if client is not None and action == "init":
                    def _init_printers() -> None:
                        try:
                            printers = client.list_printers()
                            agent.update_cached_cloud_printers(printers)
                            self.post_message({"type": "cloud_printers", "printers": printers})
                        except Exception:
                            pass
                    threading.Thread(target=_init_printers, daemon=True).start()
            return

        if action == "cloud_logs_clear":
            clear_cloud_logs()
            self.post_message({"type": "cloud_logs", "lines": []})
            return

        if action == "set_print_defaults":
            res = agent.set_print_defaults(
                vibration_compensation=bool(data.get("vibration_compensation", False)),
                ai_detect=bool(data.get("ai_detect", False)),
            )
            self.post_message({"type": "print_defaults", **res})
            self.post_message({"type": "toast", "message": "Saved extra Anycubic Print Plate options."})
            return

        if action == "tag_filaments":
            try:
                found = list_filaments()
            except Exception as exc:
                found = []
                self.post_message({"type": "toast", "message": f"The filament list could not be read: {exc}"})
            self.post_message({"type": "tag_filaments", "filaments": found})
            return

        if action in ("tag_rule_save", "tag_rule_delete"):
            saving = action == "tag_rule_save"
            try:
                rules = agent.save_tag_rule(data.get("rule"), data.get("replaces")) if saving else agent.delete_tag_rule(data.get("rule"))
            except ValueError as exc:
                self.post_message({"type": "toast", "message": str(exc)})
                return
            self.post_message({"type": "tag_rules", "rules": rules, "saved": saving})
            return

        if action == "set_camera_url":
            saved = agent.set_custom_camera_url(str(data.get("url") or ""))
            self.post_message({"type": "camera_config", "custom_camera_url": saved})
            self.post_message({"type": "toast", "message": "Camera URL updated." if saved else "Reverted to automatic printer camera URL."})
            return

        if action == "discover":
            def _scan() -> None:
                try:
                    found = discover_printers_ssdp(timeout=2.5)
                except Exception as exc:
                    found = []
                    self.post_message({"type": "toast", "message": f"LAN scan failed: {exc}"})
                self.post_message({"type": "discovered", "printers": found})
            threading.Thread(target=_scan, daemon=True).start()
            return

        if action == "connect":
            ip = str(data.get("ip") or "").strip()
            if ip:
                agent.connect_lan_ip(ip)
                self.post_message({"type": "toast", "message": f"Connecting to Anycubic printer at {ip}..."})
            return

        if action == "disconnect":
            agent.disconnect_printer()
            self.post_message({"type": "telemetry", "data": {"connected": False}})
            self.post_message({"type": "toast", "message": "Disconnected from Anycubic printer."})
            return

        if action == "cloud_get_oauth_url":
            region = str(data.get("region") or "en")
            self.post_message({"type": "oauth_url", "url": build_oauth_login_url(region)})
            return

        if action == "cloud_oauth_browser_login":
            region = str(data.get("region") or "en")
            try:
                agent.start_browser_oauth_login(region=region)
            except Exception as exc:
                self.post_message({
                    "type": "oauth_status",
                    "waiting": False,
                    "success": False,
                    "message": f"Could not start browser login: {exc}",
                })
            return

        if action == "cloud_oauth_cancel":
            agent.cancel_browser_oauth_login()
            self.post_message({"type": "oauth_status", "waiting": False, "message": "Browser sign-in cancelled."})
            return

        if action == "cloud_reconnect":
            def _reconnect() -> None:
                try:
                    state = agent.renew_cloud_session()
                    message = "Connected to Anycubic Cloud again."
                    client = agent.get_cloud_client()
                    if client is not None:
                        printers = client.list_printers()
                        agent.update_cached_cloud_printers(printers)
                        self.post_message({"type": "cloud_printers", "printers": printers})
                except Exception as exc:
                    state, message = agent.get_cloud_state(), str(exc)
                self.post_message({"type": "cloud_state", **state})
                self.post_message({"type": "toast", "message": message})
            threading.Thread(target=_reconnect, daemon=True).start()
            return

        if action in ("cloud_slots_chosen", "cloud_slots_cancel"):
            self._slots_answered(data, start=action == "cloud_slots_chosen")
            return

        if action == "cloud_logout":
            res = agent.logout_cloud()
            self.post_message({"type": "cloud_state", **res})
            if agent.get_session() is None:
                self.post_message({"type": "telemetry", "data": {"connected": False}})
            self.post_message({"type": "toast", "message": "Signed out of Anycubic Cloud."})
            return

        if action == "cloud_select_printer":
            pid = int(data.get("printer_id") or 0)
            pname = str(data.get("printer_name") or "")
            res = agent.select_cloud_printer(pid, pname)
            self.post_message({"type": "cloud_state", **res})
            self.post_message({"type": "toast", "message": f"Switched to Cloud printer: {pname or pid}"})
            return

        if action == "cloud_add_profile":
            pid = int(data.get("printer_id") or 0)
            try:
                res = agent.add_printer_profile(pid)
            except ProfileError as exc:
                self.post_message({"type": "toast", "message": str(exc)})
                return
            self.post_message({
                "type": "profile_added", "printer_id": pid, **res,
                "message": f"Added \"{res['name']}\". Restart OrcaSlicer to see it on the printer list." if res["created"]
                else f"This printer is already on the printer list as \"{res['name']}\". A new profile appears after a restart of OrcaSlicer.",
            })
            return

        if action == "cloud_printers":
            client = agent.get_cloud_client()
            if client is None:
                self.post_message({"type": "toast", "message": "Sign in to Anycubic Cloud first."})
                return
            def _fetch_cloud() -> None:
                try:
                    printers = client.list_printers()
                    agent.update_cached_cloud_printers(printers)
                    self.post_message({"type": "cloud_printers", "printers": printers})
                except Exception as exc:
                    self.post_message({"type": "toast", "message": f"Cloud error: {exc}"})
            threading.Thread(target=_fetch_cloud, daemon=True).start()
            return

        if action == "cloud_files":
            client = agent.get_cloud_client()
            if client is None:
                self.post_message({"type": "toast", "message": "Sign in to Anycubic Cloud first."})
                return
            def _fetch_files() -> None:
                try:
                    files = client.list_user_files(page=1, limit=20)
                    self.post_message({"type": "cloud_files", "files": files})
                except Exception as exc:
                    self.post_message({"type": "toast", "message": f"Cloud files error: {exc}"})
            threading.Thread(target=_fetch_files, daemon=True).start()
            return

        if action == "cloud_print_file":
            client = agent.get_cloud_client()
            if client is None:
                self.post_message({"type": "toast", "message": "Sign in to Anycubic Cloud first."})
                return
            pid = int(data.get("printer_id") or agent.get_cloud_state().get("printer_id") or 0)
            file_id = data.get("file_id")
            fname = str(data.get("filename") or file_id or "")
            task_settings = data.get("task_settings") if isinstance(data.get("task_settings"), dict) else {}
            if pid <= 0 or file_id is None or str(file_id).strip() == "":
                self.post_message({"type": "toast", "message": "Select a Cloud printer and valid Cloud file."})
                return
            gcode_id = int(data.get("gcode_id") or 0)
            def _start(mapping: List[Dict[str, Any]]) -> None:
                try:
                    now = agent.cloud_client_for_print() or client
                    now.start_print(printer_id=pid, file_id=file_id, ams_box_mapping=mapping, task_settings=task_settings)
                    self.post_message({"type": "toast", "message": f"Started Cloud print: {fname}"})
                except Exception as exc:
                    self.post_message({"type": "toast", "message": f"Cloud print error: {exc}"})
            def _start_existing() -> None:
                try:
                    now = agent.cloud_client_for_print() or client
                    self._print_with_slots(agent, now, pid, fname, now.get_file_filaments(gcode_id), _start, lambda: None)
                except Exception as exc:
                    self.post_message({"type": "toast", "message": f"Cloud print error: {exc}"})
            threading.Thread(target=_start_existing, daemon=True).start()
            return

        if action == "cloud_upload_begin":
            upload_id = str(data.get("upload_id") or "").strip()
            filename = str(data.get("filename") or "print.gcode").strip()
            size = int(data.get("size") or 0)
            total_chunks = int(data.get("total_chunks") or 0)
            if not upload_id or size <= 0 or size > MAX_CLOUD_UPLOAD_BYTES or total_chunks <= 0:
                self.post_message({
                    "type": "cloud_upload_progress",
                    "pct": 0,
                    "done": True,
                    "error": f"Invalid upload size (max {MAX_CLOUD_UPLOAD_BYTES // (1024 * 1024)} MB).",
                })
                return
            with self._upload_lock:
                self._cloud_uploads[upload_id] = {
                    "filename": filename,
                    "size": size,
                    "total_chunks": total_chunks,
                    "chunks": {},
                    "received_bytes": 0,
                }
            return

        if action == "cloud_upload_chunk":
            upload_id = str(data.get("upload_id") or "").strip()
            idx = int(data.get("index", -1))
            b64 = str(data.get("b64") or "")
            try:
                raw = base64.b64decode(b64)
            except Exception as exc:
                with self._upload_lock:
                    self._cloud_uploads.pop(upload_id, None)
                self.post_message({"type": "cloud_upload_progress", "pct": 0, "done": True, "error": f"Bad chunk: {exc}"})
                return
            with self._upload_lock:
                entry = self._cloud_uploads.get(upload_id)
                if not entry:
                    return
                entry["received_bytes"] += len(raw)
                if entry["received_bytes"] > MAX_CLOUD_UPLOAD_BYTES:
                    self._cloud_uploads.pop(upload_id, None)
                    self.post_message({"type": "cloud_upload_progress", "pct": 0, "done": True, "error": "File exceeds size limit."})
                    return
                entry["chunks"][idx] = raw
            return

        if action == "cloud_upload_finish":
            upload_id = str(data.get("upload_id") or "").strip()
            with self._upload_lock:
                entry = self._cloud_uploads.pop(upload_id, None)
            if not entry:
                self.post_message({"type": "cloud_upload_progress", "pct": 0, "done": True, "error": "Upload session not found."})
                return

            client = agent.get_cloud_client()
            if client is None:
                self.post_message({"type": "cloud_upload_progress", "pct": 0, "done": True, "error": "Sign in to Anycubic Cloud first."})
                return

            start_after = bool(data.get("start_after", True))
            pid = int(data.get("printer_id") or agent.get_cloud_state().get("printer_id") or 0)
            if start_after and pid <= 0:
                self.post_message({"type": "cloud_upload_progress", "pct": 0, "done": True, "error": "Select a Cloud printer first."})
                return

            chunks_map: Dict[int, bytes] = entry["chunks"]
            total_chunks = int(entry["total_chunks"])
            if len(chunks_map) != total_chunks:
                self.post_message({"type": "cloud_upload_progress", "pct": 0, "done": True, "error": "Incomplete file transfer."})
                return
            content = b"".join(chunks_map[i] for i in range(total_chunks))
            filename = str(entry["filename"])
            task_settings = data.get("task_settings") if isinstance(data.get("task_settings"), dict) else {}

            def _prog(pct: int, msg_text: str) -> None:
                scaled = 35 + int(pct * 0.65)
                self.post_message({"type": "cloud_upload_progress", "pct": min(99, scaled), "message": msg_text, "done": False})

            def _done(message: str, error: str = "", pct: int = 0) -> None:
                self.post_message({"type": "cloud_upload_progress", "pct": pct, "done": True, "message": message,
                                   **({"error": error} if error else {})})

            def _upload_and_print(mapping: List[Dict[str, Any]]) -> None:
                try:
                    res = (agent.cloud_client_for_print() or client).upload_and_print_bytes(
                        printer_id=pid, filename=filename, content=content, ams_box_mapping=mapping,
                        task_settings=task_settings, progress_cb=_prog,
                    )
                    fid = (res.get("uploaded") or {}).get("file_id")
                    _done(f"Cloud print started: {filename} (file #{fid}) on printer #{pid}", pct=100)
                except Exception as exc:
                    _done(f"Cloud upload failed: {exc}", str(exc) or type(exc).__name__)

            def _do_cloud_upload() -> None:
                try:
                    if start_after:
                        now = agent.cloud_client_for_print() or client
                        self._print_with_slots(agent, now, pid, filename, used_filaments(content), _upload_and_print,
                                               lambda: _done("Print cancelled."))
                    else:
                        res = client.upload_bytes(filename=filename, content=content, progress_cb=_prog)
                        _done(f"Uploaded to Anycubic Cloud: {filename} (file #{res.get('file_id')})", pct=100)
                except Exception as exc:
                    _done(f"Cloud upload failed: {exc}", str(exc) or type(exc).__name__)

            threading.Thread(target=_do_cloud_upload, daemon=True).start()
            return

        if action == "camera_frame":
            b64 = str(data.get("b64") or "")
            if b64:
                try:
                    agent.update_camera_snapshot(base64.b64decode(b64))
                except Exception:
                    pass
            return

        if action == "camera_stop":
            agent.set_browser_camera(False)
            agent.clear_camera_snapshot()
            lan_sess = agent.get_session()
            if lan_sess is not None and lan_sess.public_telemetry().get("connected"):
                lan_sess.stop_camera()
            return

        if action == "camera_browser":
            def _open_browser() -> None:
                try:
                    agent.open_camera_in_browser()
                    message = "The camera opens in your browser. Stop turns it off."
                except PermissionError:  # OrcaSlicer asks the user now, but has already refused this attempt
                    message = "Allow OrcaSlicer to open the browser, then click the button again."
                except Exception as exc:
                    message = f"Could not open the browser: {exc}"
                self.post_message({"type": "camera_browser_result", "message": message})

            threading.Thread(target=_open_browser, daemon=True).start()
            return

        if action == "camera_play":
            snap_url = agent.get_snapshot_server_url()
            player_url = snap_url.replace("/snapshot.jpg", "/player.html") if snap_url else ""
            lan_sess = agent.get_session()
            if lan_sess is not None and lan_sess.public_telemetry().get("connected"):
                def _start_lan_cam() -> None:
                    lan_sess.start_camera()
                    cam_url = ""
                    for _ in range(12):
                        cam_url = str(lan_sess.public_telemetry().get("camera_url") or "").strip()
                        if cam_url and not cam_url.lower().startswith("rtsp://"):
                            break
                        time.sleep(0.1)
                    if not cam_url or cam_url.lower().startswith("rtsp://"):
                        cam_url = f"http://{lan_sess.ip}:18088/flv"
                    self.post_message({
                        "type": "camera_stream_config",
                        "mode": "lan_flv",
                        "url": cam_url,
                        "player_url": player_url,
                    })

                threading.Thread(target=_start_lan_cam, daemon=True).start()
                return

            client = agent.get_cloud_client()
            cstate = agent.get_cloud_state()
            pid = int(cstate.get("printer_id") or 0)
            if client is not None and pid > 0:
                if data.get("webrtc") is False:
                    # Not when the Device tab asks (auto): it cannot show the picture from the browser
                    self.post_message({"type": "camera_browser_only", "url": "" if data.get("auto") else agent.set_browser_camera(True)})
                    return

                def _start_cloud_cam() -> None:
                    try:
                        creds = agent.get_cloud_camera(pid)
                        self.post_message({
                            "type": "camera_stream_config",
                            "mode": "cloud_webrtc",
                            "creds": creds,
                            "player_url": player_url,
                        })
                    except Exception as exc:
                        self.post_message({"type": "camera_error", "message": str(exc)})

                threading.Thread(target=_start_cloud_cam, daemon=True).start()
                return

            self.post_message({"type": "camera_error", "message": "Select an Anycubic Cloud printer or connect via LAN first."})
            return

        if action == "control":
            cmd = str(data.get("command") or "")
            def _run_command() -> None:
                try:
                    ok, err = agent.run_command(cmd, data)
                except Exception as exc:  # always answer, the page keeps its buttons locked until it hears back
                    ok, err = False, str(exc) or type(exc).__name__
                self.post_message({"type": "command_done", "req": data.get("req"), "ok": ok})
                self.post_message({"type": "toast", "message": f"{COMMAND_LABELS.get(cmd, cmd)}: sent" if ok else err})

            # LAN commands are instant MQTT publishes (kept in click order); uploads and Cloud requests may take seconds
            if agent.get_session() is not None and cmd not in ("gcode", "extrude", "print_file"):
                _run_command()
            else:
                threading.Thread(target=_run_command, daemon=True).start()
