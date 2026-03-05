"""System tray icon and menu."""

import logging
import threading
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from voice_to_text.app import AppState, VoiceToTextApp

logger = logging.getLogger(__name__)

ICON_SIZE = 64
COLOR_IDLE = "#888888"
COLOR_LISTENING = "#FF4444"
COLOR_PROCESSING = "#FFAA00"
COLOR_ERROR = "#FF0000"


def _create_mic_icon(color: str, size: int = ICON_SIZE) -> Image.Image:
    """Generate a simple microphone icon programmatically."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    cx, cy = size // 2, size // 2
    mic_w, mic_h = size // 4, size // 3
    draw.rounded_rectangle(
        [cx - mic_w, cy - mic_h, cx + mic_w, cy + mic_h // 3],
        radius=mic_w,
        fill=color,
    )

    arc_margin = mic_w + 4
    draw.arc(
        [cx - arc_margin, cy - mic_h // 2, cx + arc_margin, cy + mic_h // 2 + 4],
        start=0, end=180,
        fill=color, width=3,
    )

    stand_top = cy + mic_h // 2 + 4
    stand_bottom = stand_top + size // 6
    draw.line([(cx, stand_top), (cx, stand_bottom)], fill=color, width=3)

    base_w = size // 5
    draw.line([(cx - base_w, stand_bottom), (cx + base_w, stand_bottom)], fill=color, width=3)

    return img


def _state_to_color(state_name: str) -> str:
    mapping = {
        "IDLE": COLOR_IDLE,
        "LISTENING": COLOR_LISTENING,
        "PROCESSING": COLOR_PROCESSING,
        "ERROR": COLOR_ERROR,
    }
    return mapping.get(state_name, COLOR_IDLE)


class TrayIcon:
    """System tray icon with state-based appearance and context menu."""

    def __init__(self, app: "VoiceToTextApp"):
        self._app = app
        self._icon = None
        self._icons: dict[str, Image.Image] = {}

        for state_name in ("IDLE", "LISTENING", "PROCESSING", "ERROR"):
            self._icons[state_name] = _create_mic_icon(_state_to_color(state_name))

    def _build_menu(self):
        import pystray

        mode = self._app.mode
        batch_checked = mode == "batch"
        continuous_checked = mode == "continuous"

        return pystray.Menu(
            pystray.MenuItem(
                f"Status: {self._app.state.name}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Batch Mode",
                lambda: self._set_mode("batch"),
                checked=lambda _: batch_checked,
            ),
            pystray.MenuItem(
                "Continuous Mode",
                lambda: self._set_mode("continuous"),
                checked=lambda _: continuous_checked,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                f"Model: {self._app.config.get('model', {}).get('size', 'base')}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._on_quit),
        )

    def _set_mode(self, mode: str) -> None:
        if self._app.state.name == "IDLE":
            self._app._mode = mode
            logger.info("Tray: switched to %s mode", mode)
            if self._icon:
                self._icon.update_menu()

    def _on_quit(self) -> None:
        logger.info("Quit requested from tray")
        self._app.stop()
        if self._icon:
            self._icon.stop()

    def _on_state_change(self, old_state: "AppState", new_state: "AppState") -> None:
        if self._icon:
            self._icon.icon = self._icons.get(new_state.name, self._icons["IDLE"])
            self._icon.update_menu()

    def run(self) -> None:
        """Run the tray icon (blocks the calling thread)."""
        import pystray

        self._app.on_state_change(self._on_state_change)

        self._icon = pystray.Icon(
            name="voice-to-text",
            icon=self._icons["IDLE"],
            title="Voice to Text",
            menu=self._build_menu(),
        )

        logger.info("Starting system tray icon")

        init_thread = threading.Thread(target=self._delayed_init, daemon=True)
        init_thread.start()

        self._icon.run()

    def _delayed_init(self) -> None:
        """Initialize the app after the tray icon is visible."""
        import time
        time.sleep(0.5)

        try:
            self._app.initialize()
            self._app.start()
        except Exception:
            logger.exception("Failed to initialize application")
            self._app._notifier.error("Failed to initialize. Check logs.")

    def stop(self) -> None:
        if self._icon:
            self._icon.stop()
