#!/usr/bin/env python3
"""Linux URI bridge for acnext:// and acnextcn:// OAuth callbacks (see anycubic_oauth_bridge.vbs).

Login links go to OrcaSlicer when the Anycubic plugin is waiting on 127.0.0.1:18923.
Everything else goes to the program that handled the link before the plugin was installed.
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.request

CALLBACK_URL = "http://127.0.0.1:18923/callback"


def deliver_to_orca(url: str) -> bool:
    req = urllib.request.Request(CALLBACK_URL, data=url.encode("utf-8"),
                                 headers={"Content-Type": "text/plain; charset=utf-8"})
    try:
        # No proxy: the plugin listens on this computer
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3) as res:
            return res.status == 200
    except (OSError, ValueError):
        return False


def forward(scheme: str, url: str) -> None:
    try:
        state = json.loads(pathlib.Path(__file__).with_name("handlers.json").read_text(encoding="utf-8"))
        desktop_id = state[scheme]["forward"]
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not desktop_id:
        return
    if shutil.which("gtk-launch"):
        subprocess.Popen(["gtk-launch", desktop_id, url])
    elif shutil.which("gio"):  # desktops without GTK tools
        data_dirs = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
        data_dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
        for folder in data_dirs:
            desktop = pathlib.Path(folder) / "applications" / desktop_id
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
