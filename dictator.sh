#!/bin/bash
# Launcher script for Dictator voice assistant.
# Paths are resolved relative to the script's location.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

if [ ! -d "$VENV_DIR" ]; then
    echo "Error: Virtual environment not found at $VENV_DIR"
    echo "Run 'make install' or './install.sh' first."
    exit 1
fi

source "$VENV_DIR/bin/activate"
cd "$SCRIPT_DIR"

# Qt: force xcb (X11/XWayland) so overlays support positioning, opacity and
# always-on-top reliably; silence non-warning Qt noise.
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
export QT_LOGGING_RULES="${QT_LOGGING_RULES:-*.warning=false}"

# --settings launches the configuration app instead of the daemon
if [ "$1" == "--settings" ]; then
    exec python -m src.settings_app
fi

exec python -u dictate.py "$@"
