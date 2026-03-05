"""CLI entry point for voice-to-text."""

import argparse
import sys

from voice_to_text import __version__


def main():
    parser = argparse.ArgumentParser(
        prog="voice-to-text",
        description="Linux voice-to-text transcription using local Whisper models",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", type=str, help="Path to YAML config file")
    parser.add_argument("--no-tray", action="store_true", help="Run without system tray (headless mode)")
    parser.add_argument("--list-devices", action="store_true", help="List available audio input devices")
    parser.add_argument("--test-mic", action="store_true", help="Test microphone input levels")
    parser.add_argument(
        "--download-model",
        type=str,
        nargs="?",
        const="base",
        metavar="SIZE",
        help="Pre-download a Whisper model (tiny, base, small, medium, large-v3)",
    )

    args = parser.parse_args()

    if args.list_devices:
        _list_devices()
        return

    if args.test_mic:
        _test_mic(args.config)
        return

    if args.download_model:
        _download_model(args.download_model)
        return

    _run_app(config_path=args.config, no_tray=args.no_tray)


def _list_devices():
    from voice_to_text.audio import list_input_devices

    devices = list_input_devices()
    if not devices:
        print("No audio input devices found.")
        sys.exit(1)

    print("Available audio input devices:\n")
    for dev in devices:
        default = " [DEFAULT]" if dev.is_default else ""
        print(f"  {dev.index}: {dev.name} ({dev.channels}ch, {dev.default_sample_rate:.0f}Hz){default}")
    print(f"\nTotal: {len(devices)} input device(s)")


def _test_mic(config_path: str | None):
    from voice_to_text.audio import test_microphone
    from voice_to_text.config import load_config

    config = load_config(config_path)
    device = config.get("audio", {}).get("input_device")
    test_microphone(device=device, duration=5.0)


def _download_model(model_size: str):
    from voice_to_text.transcriber import download_model

    try:
        download_model(model_size)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def _run_app(config_path: str | None = None, no_tray: bool = False):
    from voice_to_text.app import VoiceToTextApp

    app = VoiceToTextApp(config_path=config_path)

    if no_tray:
        app.run_headless()
    else:
        try:
            from voice_to_text.tray import TrayIcon

            tray = TrayIcon(app)
            tray.run()
        except ImportError:
            print("System tray not available (pystray not installed). Running headless.", file=sys.stderr)
            app.run_headless()
        except Exception as e:
            print(f"System tray failed: {e}. Falling back to headless mode.", file=sys.stderr)
            app.run_headless()


if __name__ == "__main__":
    main()
