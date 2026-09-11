#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "==================================="
echo " Dictator Installer"
echo "==================================="

# --- Configuration ---
VENV_DIR=".venv"

# --- 1. System Dependencies ---
echo ""
echo "[1/4] Checking system dependencies..."

MISSING=""
for cmd in ffmpeg xdotool claude; do
    if ! command -v "$cmd" &>/dev/null; then
        MISSING+=" $cmd"
    fi
done

if [ -n "$MISSING" ]; then
    echo "  Missing:$MISSING"
    echo "  Install with: sudo apt install ffmpeg xdotool portaudio19-dev libportaudio2"
    echo "  Claude CLI: https://docs.anthropic.com/en/docs/claude-cli"
    read -p "  Press Enter to continue or Ctrl+C to abort..."
fi

echo "  Qt overlay libraries (needed by PySide6):"
echo "    sudo apt install libxcb-cursor0 libxcb-xinerama0 libxkbcommon-x11-0 libegl1 libgl1"

# --- 2. Python Environment ---
echo ""
echo "[2/4] Setting up Python environment..."

if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
    echo "  Created virtual environment."
else
    echo "  Using existing virtual environment."
fi

"$VENV_DIR/bin/pip" install --upgrade pip -q
"$VENV_DIR/bin/pip" install -r requirements.txt
# openwakeword requires tflite-runtime which doesn't support Python 3.13+
# We only use ONNX models, so install without deps (onnxruntime already installed above)
"$VENV_DIR/bin/pip" install openwakeword --no-deps
# Download openwakeword's bundled ONNX resource models (melspectrogram, embedding, etc.)
"$VENV_DIR/bin/python" -c "import openwakeword; openwakeword.utils.download_models()"

# --- 3. Download Models ---
echo ""
echo "[3/4] Downloading models..."
mkdir -p src/models

WAKE_WORD_FILE="src/models/hey_jarvis_v0.1.onnx"
if [ ! -f "$WAKE_WORD_FILE" ]; then
    echo "  Extracting wake word model..."
    "$VENV_DIR/bin/python" -c "
import openwakeword, shutil, sys
paths = openwakeword.get_pretrained_model_paths()
m = next((p for p in paths if 'hey_jarvis' in p), None)
if m:
    shutil.copy(m, sys.argv[1])
    print('  Done.')
else:
    print('  Warning: hey_jarvis model not found in openwakeword package.')
" "$WAKE_WORD_FILE"
else
    echo "  Wake word model present."
fi

# Pre-download Whisper model
echo "  Caching Whisper base.en model..."
"$VENV_DIR/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('base.en', device='cpu', compute_type='int8')" 2>/dev/null

# --- 4. Setup Service ---
echo ""
echo "[4/4] Setting up systemd service..."

# Microphone and all other settings are configured via the settings app
# (dictator-config). The service reads ~/.config/dictator/config.toml.

systemctl --user stop dictator 2>/dev/null || true
systemctl --user disable dictator 2>/dev/null || true

SERVICE_FILE="$HOME/.config/systemd/user/dictator.service"
mkdir -p "$(dirname "$SERVICE_FILE")"

X_DISPLAY="${DISPLAY:-:0}"
X_AUTH="${XAUTHORITY:-$HOME/.Xauthority}"

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Dictator - Voice Assistant
After=graphical-session.target sound.target

[Service]
Type=simple
Environment=PYTHONUNBUFFERED=1
Environment=DISPLAY=$X_DISPLAY
Environment=XAUTHORITY=$X_AUTH
Environment=PATH=$PATH
Environment=QT_QPA_PLATFORM=xcb
Environment=QT_LOGGING_RULES=*.warning=false
WorkingDirectory=$SCRIPT_DIR
ExecStart=$SCRIPT_DIR/dictator.sh
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable dictator
systemctl --user restart dictator

# Desktop entry for the settings app
DESKTOP_FILE="$HOME/.local/share/applications/dictator-config.desktop"
mkdir -p "$(dirname "$DESKTOP_FILE")"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Dictator Settings
Comment=Configure the Dictator voice assistant
Exec=$SCRIPT_DIR/dictator.sh --settings
Icon=audio-input-microphone
Terminal=false
Categories=Settings;Utility;
EOF

echo ""
echo "==================================="
echo " Installation Complete!"
echo "==================================="
echo ""
echo " Service status:  systemctl --user status dictator"
echo " View logs:       journalctl --user -u dictator -f"
echo " Manual run:      ./dictator.sh"
echo " Settings app:    dictator-config (or ./dictator.sh --settings)"
echo ""
echo " Usage:"
echo "   Say 'Hey Jarvis' or press F9 (dictate) / F10 (agent)"
echo "   Configure your microphone in the Settings app"
echo ""
