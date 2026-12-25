#!/bin/sh
# Install: ./install-linux.sh    Uninstall: ./install-linux.sh --uninstall    Options: --help
if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERROR] python3 is required. Install it with your package manager." >&2
    exit 1
fi
exec python3 "$(dirname -- "$0")/install_linux.py" "$@"
