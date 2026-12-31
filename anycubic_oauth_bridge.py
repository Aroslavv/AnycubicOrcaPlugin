#!/usr/bin/env python3
"""URI bridge for acnext:// and acnextcn:// OAuth callbacks (Windows, Linux and macOS).

Login links go to OrcaSlicer when the Anycubic plugin is waiting on 127.0.0.1:18923.
Everything else goes to the program that handled the link before the plugin was installed.
"""

import http.client
import json
import os
import pathlib
import shutil
import subprocess
import sys

CALLBACK_ADDRESS = ("127.0.0.1", 18923)
WINDOWS_STATE_KEY = r"Software\AnycubicOrcaPlugin"  # written by Install-AnycubicPlugin.ps1


def deliver_to_orca(url: str) -> bool:
    # Windows needs 2 seconds to report a closed port, so the connection itself gets a short limit
    conn = http.client.HTTPConnection(*CALLBACK_ADDRESS, timeout=0.6)
    try:
        conn.connect()
        conn.sock.settimeout(3)
        conn.request("POST", "/callback", url.encode("utf-8"), {"Content-Type": "text/plain; charset=utf-8"})
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def forward_windows(scheme: str, url: str) -> None:
    import winreg

    # The user's handler from before the plugin was installed, else the one installed for all users
    for root, key, name in (
        (winreg.HKEY_CURRENT_USER, WINDOWS_STATE_KEY, f"PrevHandler_{scheme}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"Software\Classes\{scheme}\shell\open\command", ""),
    ):
        try:
            with winreg.OpenKey(root, key) as k:
                command = str(winreg.QueryValueEx(k, name)[0] or "")
        except OSError:
            continue
        if not command:
            continue
        if "anycubic_oauth_bridge." in command.lower():
            return
        command = winreg.ExpandEnvironmentStrings(command)
        url = url.replace('"', "%22")  # must not end the quoted argument
        command = command.replace("%1", url) if "%1" in command else f'{command} "{url}"'
        try:
            subprocess.Popen(command)
        except OSError:
            pass
        return


def forward(scheme: str, url: str) -> None:
    if sys.platform == "win32":
        forward_windows(scheme, url)
        return
    try:
        state = json.loads(pathlib.Path(__file__).with_name("handlers.json").read_text(encoding="utf-8"))
        target = state[scheme]["forward"]
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not target:
        return
    if sys.platform == "darwin":
        open_bin = shutil.which("open") or "/usr/bin/open"
        subprocess.Popen([open_bin, "-b", target, url],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    elif shutil.which("gtk-launch"):
        subprocess.Popen(["gtk-launch", target, url])
    elif shutil.which("gio"):  # desktops without GTK tools
        data_dirs = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
        data_dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
        for folder in data_dirs:
            desktop = pathlib.Path(folder) / "applications" / target
            if desktop.is_file():
                subprocess.Popen(["gio", "launch", str(desktop), url])
                return


def main() -> None:
    url = sys.argv[1].strip() if len(sys.argv) > 1 else ""
    scheme, sep, rest = url.partition("://")
    scheme = scheme.lower()
    if not sep or scheme not in ("acnext", "acnextcn"):
        return
    if rest.lower().startswith("login") and deliver_to_orca(url):
        return
    forward(scheme, url)


if __name__ == "__main__":
    main()
