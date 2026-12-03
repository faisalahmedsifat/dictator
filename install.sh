#!/bin/bash
# Universal Dictator Installer for Linux & macOS (supports both local clone and `curl ... | bash`)
set -euo pipefail

REPO_URL="${DICTATOR_REPO_URL:-https://github.com/faisalahmedsifat/dictator.git}"
INSTALL_DIR="${DICTATOR_HOME:-$HOME/.local/share/dictator/app}"
MODEL="${DICTATOR_MODEL:-moonshine-small}"
OS="$(uname -s)"

# If executed from inside a local git checkout (has pyproject.toml), install in place;
# otherwise (e.g., `curl -fsSL ... | bash`) clone/update cleanly into ~/.local/share/dictator/app
SCRIPT_SOURCE="${BASH_SOURCE[0]:-}"
if [ -n "$SCRIPT_SOURCE" ] && [ -f "$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)/pyproject.toml" ]; then
    APP_DIR="$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)"
else
    echo "Installing Dictator into $INSTALL_DIR..."
    mkdir -p "$(dirname "$INSTALL_DIR")"
    if [ -d "$INSTALL_DIR/.git" ]; then
        git -C "$INSTALL_DIR" pull --ff-only
    else
        git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
    fi
    APP_DIR="$INSTALL_DIR"
fi

cd "$APP_DIR"
VENV_DIR="$APP_DIR/.venv"

echo "========================================="
echo " Dictator v2.1 Installer ($OS)"
echo "========================================="

# --- 1. OS Dependencies ---
echo ""
echo "[1/5] Checking system dependencies..."
if [ "$OS" = "Linux" ]; then
    MISSING=()
    for cmd in xdotool xclip; do
        if ! command -v "$cmd" &>/dev/null; then
            MISSING+=("$cmd")
        fi
    done
    if [ ${#MISSING[@]} -gt 0 ]; then
        echo "  Missing required X11 tools: ${MISSING[*]}"
        if command -v apt &>/dev/null; then
            echo "  Install with: sudo apt install xdotool xclip libportaudio2 libxcb-cursor0 libxcb-xinerama0 libxkbcommon-x11-0"
        elif command -v dnf &>/dev/null; then
            echo "  Install with: sudo dnf install xdotool xclip portaudio"
        elif command -v pacman &>/dev/null; then
            echo "  Install with: sudo pacman -S xdotool xclip portaudio"
        fi
        if [ -t 0 ]; then
            read -rp "  Press Enter to continue or Ctrl+C to abort..."
        fi
    else
        echo "  xdotool & xclip: OK"
    fi
elif [ "$OS" = "Darwin" ]; then
    echo "  macOS detected."
    if command -v brew &>/dev/null && ! brew list portaudio &>/dev/null 2>&1; then
        echo "  Tip: if PortAudio isn't found, run: brew install portaudio"
    fi
    echo "  Note: Grant Microphone & Accessibility permissions when macOS prompts."
fi

# --- 2. Ensure uv is installed ---
echo ""
echo "[2/5] Checking uv..."
if ! command -v uv &>/dev/null; then
    echo "  Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi
echo "  Using: $(command -v uv) ($(uv --version))"

# --- 3. Provision Python 3.12+ venv & install Dictator ---
echo ""
echo "[3/5] Installing Dictator into $VENV_DIR..."
if [ ! -d "$VENV_DIR" ]; then
    uv venv --python 3.12 "$VENV_DIR"
else
    echo "  Reusing existing virtual environment."
fi

uv pip install --python "$VENV_DIR/bin/python" -e "$APP_DIR"
uv pip install --python "$VENV_DIR/bin/python" openwakeword --no-deps || true

mkdir -p "$HOME/.local/bin"
ln -sf "$VENV_DIR/bin/dictator" "$HOME/.local/bin/dictator"
ln -sf "$VENV_DIR/bin/dictator-config" "$HOME/.local/bin/dictator-config"
echo "  Linked dictator & dictator-config -> ~/.local/bin/"

# --- 4. Download default speech model ---
echo ""
echo "[4/5] Preparing speech model ($MODEL)..."
"$VENV_DIR/bin/dictator" setup --model "$MODEL" --no-service

# --- 5. Install & start native background service ---
echo ""
echo "[5/5] Installing background service & app launcher..."
"$VENV_DIR/bin/dictator" service install

echo ""
echo "========================================="
echo " Dictator v2.1 Installed!"
echo "========================================="
echo ""
echo "  Open Settings:      Click tray icon, capsule gear, or press Ctrl+Alt+,"
echo "  CLI Settings:       dictator-config"
echo "  Health check:       dictator doctor"
echo "  List microphones:   dictator devices"
echo "  Manage models:      dictator models"
echo ""
echo "  Hotkeys:"
echo "    F9 / Ctrl+Space   Toggle continuous dictation"
echo "    F8 (hold)         Push-to-Talk dictation"
echo "    Ctrl+Alt+,        Open embedded Settings & Audio Studio"
echo "    F10               Toggle Agent mode"
echo ""
