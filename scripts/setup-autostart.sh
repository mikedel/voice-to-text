#!/usr/bin/env bash
set -euo pipefail

echo "=== Voice-to-Text: Autostart Setup ==="
echo ""

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_DIR/.venv"

if [ ! -d "$VENV_DIR" ]; then
    echo "Error: Virtual environment not found at $VENV_DIR"
    echo "Please run 'python3 -m venv .venv && source .venv/bin/activate && pip install -e .' first."
    exit 1
fi

VTT_BIN="$VENV_DIR/bin/voice-to-text"
if [ ! -f "$VTT_BIN" ]; then
    echo "Error: voice-to-text not found in venv. Run 'pip install -e .' first."
    exit 1
fi

AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$AUTOSTART_DIR"

DESKTOP_FILE="$AUTOSTART_DIR/voice-to-text.desktop"

cat > "$DESKTOP_FILE" << EOF
[Desktop Entry]
Type=Application
Name=Voice to Text
Comment=Voice transcription using local Whisper models
Exec=$VTT_BIN
Icon=audio-input-microphone
Terminal=false
Categories=Utility;Accessibility;
StartupNotify=false
X-GNOME-Autostart-enabled=true
EOF

echo "Created autostart entry: $DESKTOP_FILE"
echo ""
echo "Voice-to-Text will now start automatically on login."
echo ""
echo "To disable autostart, either:"
echo "  - Delete $DESKTOP_FILE"
echo "  - Or disable it in your desktop environment's startup settings"
