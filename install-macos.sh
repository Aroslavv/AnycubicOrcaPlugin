#!/bin/sh
# Install: sh install-macos.sh    Uninstall: sh install-macos.sh --uninstall    Options: --help
PYTHON=""
for candidate in "$(command -v python3 2>/dev/null)" \
    /Applications/OrcaSlicer.app/Contents/Resources/python/bin/python3 \
    "$HOME/Applications/OrcaSlicer.app/Contents/Resources/python/bin/python3" \
    /opt/homebrew/bin/python3 \
    /usr/local/bin/python3 \
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
    /usr/bin/python3; do
    [ -n "$candidate" ] && [ -x "$candidate" ] || continue
    if [ "$candidate" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1; then
        continue
    fi
    if "$candidate" -c "" >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    echo "[ERROR] python3 is required. Run 'xcode-select --install' or install Python 3 from python.org / Homebrew." >&2
    exit 1
fi
exec "$PYTHON" "$(dirname -- "$0")/install_macos.py" "$@"
