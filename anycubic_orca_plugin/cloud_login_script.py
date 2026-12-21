"""OrcaSlicer 2.5+ Script capability: quick 'Anycubic Cloud Login' action in Plugins & Speed Dial."""

from __future__ import annotations

from typing import Any, Dict

try:
    import orca
    from orca.script import ScriptPluginCapabilityBase
    HAS_NATIVE_SCRIPT = True
except ImportError:
    orca = None
    HAS_NATIVE_SCRIPT = False

    class ScriptPluginCapabilityBase:
        def __init__(self):
            pass

from .cloud import build_oauth_login_url
from .printer_agent import get_active_agent


LOGIN_DIALOG_HTML = r"""<!DOCTYPE html>
<html lang="en" class="ac-login">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Anycubic Cloud Login</title>
<style>
  html.ac-login, html.ac-login body {
    margin: 0; padding: 0; min-height: 100vh;
    background: #1a1d24 !important; color: #e8ecf3 !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
    font-size: 13px !important; color-scheme: dark;
  }
  html.ac-login[data-orca-theme="light"], html.ac-login[data-orca-theme="light"] body {
    background: #f4f6f9 !important; color: #1b222c !important; color-scheme: light;
  }
  html.ac-login * { box-sizing: border-box; }
  html.ac-login .wrap { padding: 18px; display: flex; flex-direction: column; gap: 14px; }
  html.ac-login .card {
    background: #232731; border: 1px solid #353c4a; border-radius: 10px;
    padding: 14px; display: flex; flex-direction: column; gap: 10px;
  }
  html.ac-login[data-orca-theme="light"] .card { background: #ffffff; border-color: #d6dde8; }
  html.ac-login h2 { margin: 0; font-size: 15px; display: flex; align-items: center; justify-content: space-between; }
  html.ac-login .muted { color: #96a2b5; font-size: 12px; line-height: 1.45; }
  html.ac-login[data-orca-theme="light"] .muted { color: #5c687a; }
  html.ac-login .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  html.ac-login input, html.ac-login select {
    background: #171a20 !important; color: #e8ecf3 !important;
    border: 1px solid #3c4454 !important; border-radius: 6px !important;
    padding: 7px 10px !important; font-size: 12px !important;
  }
  html.ac-login[data-orca-theme="light"] input, html.ac-login[data-orca-theme="light"] select {
    background: #f8fafc !important; color: #1b222c !important; border-color: #cbd5e1 !important;
  }
  html.ac-login button {
    background: #2e3442 !important; color: #e8ecf3 !important;
    border: 1px solid #414a5c !important; border-radius: 6px !important;
    padding: 7px 12px !important; font-size: 12px !important; cursor: pointer; font-weight: 500;
  }
  html.ac-login[data-orca-theme="light"] button {
    background: #eef2f7 !important; color: #1b222c !important; border-color: #cbd5e1 !important;
  }
  html.ac-login button.primary {
    background: #00a896 !important; border-color: #00a896 !important; color: #ffffff !important; font-weight: 600;
  }
  html.ac-login button.danger {
    background: rgba(231,76,60,0.18) !important; border-color: #e74c3c !important; color: #ff9c91 !important;
  }
  html.ac-login .pill {
    padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 600;
    background: #303746; color: #96a2b5;
  }
  html.ac-login .pill.ok { background: rgba(46,204,113,0.18); color: #2ecc71; }
  html.ac-login .url-box {
    font-family: ui-monospace, Consolas, monospace; font-size: 11px; word-break: break-all;
    padding: 8px; border-radius: 6px; background: #14171d; border: 1px solid #303746; color: #8ad8ff;
  }
  html.ac-login[data-orca-theme="light"] .url-box { background: #f1f5f9; border-color: #cbd5e1; color: #0369a1; }
  html.ac-login #statusMsg { font-size: 12px; min-height: 18px; }
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h2>Anycubic Cloud Login <span id="statePill" class="pill">Not signed in</span></h2>
    <div class="row">
      <label class="muted">Region:</label>
      <select id="regionSel" onchange="refreshUrl()">
        <option value="en">Overseas (EN)</option>
        <option value="cn">Mainland (CN)</option>
      </select>
      <button id="autoLoginBtn" class="primary" onclick="startBrowserLogin()">Sign In with Browser</button>
      <button id="cancelLoginBtn" style="display:none;" onclick="cancelBrowserLogin()">Cancel</button>
      <button class="danger" onclick="post({action:'logout'})" style="margin-left:auto;">Sign Out</button>
    </div>
    <div class="muted">
      Click <b>Sign In with Browser</b> to sign in normally with your Anycubic / Makeronline account. When the browser asks to open the Anycubic link, click Allow — OrcaSlicer captures the session token automatically.
    </div>
    <div id="statusMsg" class="muted"></div>
  </div>

  <div class="card">
    <details>
      <summary class="muted" style="cursor:pointer;">Browser did not open? Copy the login link</summary>
      <div style="margin-top:8px; display:flex; flex-direction:column; gap:8px;">
        <div class="muted">Click <b>Sign In with Browser</b> first, then open this link manually. The sign-in is completed automatically by the registered acnext:// handler.</div>
        <div id="oauthUrlBox" class="url-box">Loading login URL...</div>
        <div class="row">
          <button onclick="copyUrl()">Copy Login Link</button>
        </div>
      </div>
    </details>
  </div>
</div>
<script>
const el = (id) => document.getElementById(id);
let currentOauthUrl = '';

function post(data) {
  if (window.orca && typeof window.orca.postMessage === 'function') {
    window.orca.postMessage(data);
  }
}
function refreshUrl() {
  post({ action: 'get_oauth_url', region: el('regionSel').value });
}
function startBrowserLogin() {
  el('autoLoginBtn').disabled = true;
  el('cancelLoginBtn').style.display = 'inline-block';
  el('statusMsg').textContent = 'Opening browser for Anycubic Cloud sign-in...';
  post({ action: 'browser_login', region: el('regionSel').value });
}
function cancelBrowserLogin() {
  post({ action: 'cancel_login' });
  el('autoLoginBtn').disabled = false;
  el('cancelLoginBtn').style.display = 'none';
}
function copyUrl() {
  if (!currentOauthUrl) return;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(currentOauthUrl).then(() => {
      el('statusMsg').textContent = 'Login link copied! Paste it into your browser address bar.';
    }).catch(() => fallbackCopy(currentOauthUrl));
  } else {
    fallbackCopy(currentOauthUrl);
  }
}
function fallbackCopy(txt) {
  const ta = document.createElement('textarea');
  ta.value = txt;
  document.body.appendChild(ta);
  ta.select();
  document.execCommand('copy');
  ta.remove();
  el('statusMsg').textContent = 'Login link copied! Paste it into your browser address bar.';
}
if (window.orca && typeof window.orca.onMessage === 'function') {
  window.orca.onMessage((msg) => {
    if (!msg || typeof msg !== 'object') return;
    if (msg.type === 'oauth_url') {
      currentOauthUrl = msg.url || '';
      el('oauthUrlBox').textContent = currentOauthUrl;
    } else if (msg.type === 'cloud_state') {
      const pill = el('statePill');
      if (msg.configured) {
        const who = msg.user_name ? `${msg.user_name} (${String(msg.region || 'en').toUpperCase()})` : `Signed in (${String(msg.region || 'en').toUpperCase()})`;
        pill.textContent = who;
        pill.className = 'pill ok';
      } else {
        pill.textContent = 'Not signed in';
        pill.className = 'pill';
      }
      if (msg.region) el('regionSel').value = msg.region;
    } else if (msg.type === 'oauth_status') {
      const waiting = Boolean(msg.waiting);
      el('autoLoginBtn').disabled = waiting;
      el('cancelLoginBtn').style.display = waiting ? 'inline-block' : 'none';
      el('statusMsg').textContent = msg.message || '';
    } else if (msg.type === 'status') {
      el('statusMsg').textContent = msg.message || '';
    }
  });
}
window.addEventListener('DOMContentLoaded', () => post({ action: 'init' }));
</script>
</body>
</html>
"""


class AnycubicCloudLoginScript(ScriptPluginCapabilityBase):
    """Quick Speed Dial / Plugins dialog for signing into Anycubic Cloud."""

    def __init__(self) -> None:
        super().__init__()
        self._window: Any = None

    def get_name(self) -> str:
        return "Anycubic Cloud Login"

    def execute(self) -> Any:
        agent = get_active_agent()
        if agent is None:
            return self._result(False, "Anycubic Printer Agent is not loaded.")

        ui = getattr(getattr(orca, "host", None), "ui", None) if orca is not None else None
        if ui is None or not hasattr(ui, "create_window"):
            return self._result(True, "Open the 'Anycubic Workbench' tab -> 'Anycubic Cloud' to sign in.")

        win_ref: Dict[str, Any] = {"win": None}

        def _post(payload: Dict[str, Any]) -> None:
            w = win_ref.get("win")
            if w is not None:
                try:
                    if hasattr(w, "is_open") and not w.is_open():
                        return
                    w.post(payload)
                except Exception:
                    pass

        def _on_message(data: Any) -> None:
            if not isinstance(data, dict):
                return
            action = str(data.get("action") or "")
            if action == "init":
                st = agent.get_cloud_state()
                _post({"type": "cloud_state", **st})
                _post({"type": "oauth_url", "url": build_oauth_login_url(st.get("region", "en"))})
                return
            if action == "get_oauth_url":
                _post({"type": "oauth_url", "url": build_oauth_login_url(str(data.get("region") or "en"))})
                return
            if action == "browser_login":
                try:
                    agent.start_browser_oauth_login(region=str(data.get("region") or "en"), on_status=_post)
                except Exception as exc:
                    _post({"type": "oauth_status", "waiting": False, "message": f"Could not start browser login: {exc}"})
                return
            if action == "cancel_login":
                agent.cancel_browser_oauth_login()
                _post({"type": "oauth_status", "waiting": False, "message": "Browser sign-in cancelled."})
                return
            if action == "logout":
                st = agent.logout_cloud()
                _post({"type": "cloud_state", **st})
                _post({"type": "status", "message": "Signed out of Anycubic Cloud."})
                return

        def _on_close() -> bool:
            win_ref["win"] = None
            self._window = None
            return True

        win = ui.create_window(
            html=LOGIN_DIALOG_HTML,
            title="Anycubic Cloud Login",
            width=540,
            height=450,
            on_message=_on_message,
            on_close=_on_close,
            style=getattr(ui, "WINDOW_MODELESS", 0),
        )
        win_ref["win"] = win
        self._window = win
        return self._result(True, "Opened Anycubic Cloud Login window.")

    @staticmethod
    def _result(ok: bool, message: str) -> Any:
        if orca is not None and hasattr(orca, "ExecutionResult"):
            if ok:
                return orca.ExecutionResult.success(message)
            status = getattr(getattr(orca, "PluginResult", None), "RecoverableError", None)
            if status is not None:
                return orca.ExecutionResult.failure(status, message)
        return {"ok": ok, "message": message}
