#!/bin/bash
# Launcher script for Dictator voice assistant.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

if [ ! -d "$VENV_DIR" ]; then
    echo "Error: Virtual environment not found at $VENV_DIR"
    echo "Run 'make install' or './install.sh' first."
    exit 1
fi

export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
export QT_LOGGING_RULES="${QT_LOGGING_RULES:-*.warning=false}"

if [ "${1:-}" = "--settings" ]; then
    exec "$VENV_DIR/bin/dictator-config"
fi

exec "$VENV_DIR/bin/dictator" "$@"
