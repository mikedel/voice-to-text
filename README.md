# Voice-to-Text

Local speech-to-text transcription for Linux. Speak into your microphone and have your words typed into any application -- text editors, browsers, terminals, and more.

Uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for fully offline transcription with no cloud dependencies. Your audio never leaves your machine.

## Features

- **Fully local** -- no internet required, no cloud APIs, complete privacy
- **Any microphone** -- USB headsets, desktop mics, built-in, Bluetooth
- **Any application** -- injects text wherever your cursor is focused (X11)
- **Two modes** -- batch (record then transcribe) and continuous (real-time sentence-at-a-time)
- **Push-to-talk and toggle** -- configurable hotkeys for both interaction styles
- **GPU accelerated** -- uses CUDA when available, falls back to CPU automatically
- **System tray** -- visual indicator of recording/processing state
- **Multi-machine** -- per-machine config with shared codebase

## Requirements

- Linux with X11 (Xorg)
- Python 3.10+
- `xdotool` and `xclip` (for text injection)
- `portaudio` (for audio capture)
- NVIDIA GPU + CUDA (optional, for faster transcription)

## Quick Start

### 1. Install system dependencies

```bash
# Ubuntu/Debian
sudo apt install portaudio19-dev xdotool xclip libnotify-bin python3-dev python3-venv

# Or use the included script (auto-detects distro)
./scripts/install-deps.sh
```

### 2. Install voice-to-text

```bash
git clone https://github.com/mikedel/voice-to-text.git
cd voice-to-text
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 3. Download a Whisper model

```bash
voice-to-text --download-model base
```

Available model sizes (larger = more accurate, slower):

| Model | Size | English Accuracy | Speed (CPU) | Speed (GPU) |
|-------|------|-----------------|-------------|-------------|
| tiny | 75 MB | Good | Fast | Very fast |
| base | 142 MB | Better | Moderate | Fast |
| small | 466 MB | Great | Slow | Moderate |
| medium | 1.5 GB | Excellent | Very slow | Slow |
| large-v3 | 3.1 GB | Best | Impractical | Moderate |

### 4. Run

```bash
voice-to-text
```

## Usage

### Default Hotkeys

| Hotkey | Action |
|--------|--------|
| `Super+Shift+V` | Toggle recording (start/stop) |
| `Super+Shift+B` | Push-to-talk (hold to record) |
| `Super+Shift+C` | Switch between batch/continuous mode |
| `Super+Shift+X` | Cancel current recording |

### Batch Mode (default)

1. Press `Super+Shift+V` to start recording
2. Speak your text
3. Press `Super+Shift+V` again to stop
4. Text is transcribed and typed into the focused application

### Continuous Mode

1. Press `Super+Shift+C` to switch to continuous mode
2. Press `Super+Shift+V` to activate
3. Speak naturally -- text appears sentence-by-sentence as you pause
4. Press `Super+Shift+V` to deactivate

### Push-to-Talk

1. Hold `Super+Shift+B`
2. Speak while holding the key
3. Release to transcribe and inject

### CLI Commands

```bash
voice-to-text                         # Start with system tray
voice-to-text --no-tray               # Start without system tray (headless)
voice-to-text --list-devices           # List audio input devices
voice-to-text --test-mic               # Test microphone input levels
voice-to-text --download-model small   # Download a specific model
voice-to-text --config /path/to.yaml   # Use a custom config file
```

## Configuration

Create `~/.config/voice-to-text/config.yaml` to customize settings:

```yaml
model:
  size: "base"            # tiny, base, small, medium, large-v3
  language: "en"          # Language code
  device: "auto"          # auto, cpu, cuda

audio:
  sample_rate: 16000
  input_device: null      # null = default, or device name/index

hotkeys:
  toggle: "<super>+<shift>+v"
  push_to_talk: "<super>+<shift>+b"
  switch_mode: "<super>+<shift>+c"
  cancel: "<super>+<shift>+x"

mode: "batch"             # batch or continuous

injection:
  method: "auto"          # auto, type, clipboard
  typing_delay: 0.01      # Seconds between keystrokes (xdotool type)
  restore_clipboard: true  # Restore clipboard after paste injection

vad:
  threshold: 0.5
  min_speech_duration: 0.25
  min_silence_duration: 0.8

notifications:
  enabled: true
  sound: false

logging:
  level: "INFO"
  file: null              # Set a path to enable file logging
```

### Multi-Machine Setup

Each machine can have its own config at `~/.config/voice-to-text/config.yaml`. Typical per-machine overrides:

```yaml
# GPU desktop: use larger model
model:
  size: "medium"
  device: "cuda"

# Laptop with specific mic
audio:
  input_device: "USB PnP Audio Device"
```

## Autostart

To start voice-to-text automatically on login:

```bash
./scripts/setup-autostart.sh
```

This creates an XDG autostart entry at `~/.config/autostart/voice-to-text.desktop`.

## Development

```bash
git clone https://github.com/YOUR_USER/voice-to-text.git
cd voice-to-text
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Run tests
pytest

# Lint
ruff check src/ tests/
```

## Troubleshooting

### No audio input detected

```bash
voice-to-text --list-devices
voice-to-text --test-mic
```

Make sure your microphone is not muted and is set as the default input device, or specify it in config:

```yaml
audio:
  input_device: "Your Mic Name"
```

### Text not appearing in applications

Ensure `xdotool` and `xclip` are installed:

```bash
which xdotool xclip
```

Some applications may require clipboard-based injection. Set in config:

```yaml
injection:
  method: "clipboard"
```

### Hotkeys not working

Global hotkeys require X11. Verify you're running X11:

```bash
echo $XDG_SESSION_TYPE
```

If hotkeys conflict with your desktop environment, change them in config.

### Hotkey characters appearing in text fields

By default, voice-to-text suppresses hotkey trigger keys so they don't reach the focused application (e.g., preventing `Ctrl+Shift+V` from pasting). This requires access to `/dev/uinput`. If you see unwanted characters or clipboard pastes when pressing hotkeys, grant your user uinput access:

```bash
sudo usermod -aG input $USER
sudo modprobe uinput
```

Then log out and back in. You can verify suppression is active by checking the log for `key suppression enabled` at startup. If suppression is unavailable, voice-to-text falls back to a passive listener and logs a warning.

### Slow transcription on CPU

Use a smaller model:

```yaml
model:
  size: "tiny"
  device: "cpu"
```

## License

MIT
