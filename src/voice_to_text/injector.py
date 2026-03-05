"""Text injection into focused applications via xdotool/xclip."""

import logging
import shutil
import subprocess
import time

logger = logging.getLogger(__name__)

CLIPBOARD_THRESHOLD = 100


def _check_tool(name: str) -> bool:
    """Check if a command-line tool is available on PATH."""
    return shutil.which(name) is not None


def _run(cmd: list[str], input_data: str | None = None, timeout: float = 5.0) -> subprocess.CompletedProcess:
    """Run a subprocess with timeout and error handling."""
    try:
        return subprocess.run(
            cmd,
            input=input_data,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        logger.error("Command timed out: %s", " ".join(cmd))
        raise
    except FileNotFoundError:
        logger.error("Command not found: %s", cmd[0])
        raise


def _get_clipboard() -> str | None:
    """Get current clipboard contents for later restoration."""
    if not _check_tool("xclip"):
        return None
    try:
        result = _run(["xclip", "-selection", "clipboard", "-o"])
        if result.returncode == 0:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def _set_clipboard(text: str) -> bool:
    """Set clipboard contents."""
    try:
        result = _run(["xclip", "-selection", "clipboard"], input_data=text)
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def _inject_via_xdotool_type(text: str, typing_delay: float = 0.01) -> bool:
    """Inject text by simulating keystrokes with xdotool."""
    delay_ms = str(int(typing_delay * 1000))
    try:
        result = _run(["xdotool", "type", "--clearmodifiers", "--delay", delay_ms, "--", text])
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def _inject_via_clipboard(text: str, restore_clipboard: bool = True) -> bool:
    """Inject text by copying to clipboard and simulating Ctrl+V."""
    original_clipboard = None
    if restore_clipboard:
        original_clipboard = _get_clipboard()

    if not _set_clipboard(text):
        logger.error("Failed to set clipboard contents")
        return False

    time.sleep(0.05)

    try:
        result = _run(["xdotool", "key", "--clearmodifiers", "ctrl+v"])
        success = result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        success = False

    if restore_clipboard and original_clipboard is not None:
        time.sleep(0.1)
        _set_clipboard(original_clipboard)

    return success


class TextInjector:
    """Injects transcribed text into the currently focused application."""

    def __init__(self, method: str = "auto", typing_delay: float = 0.01, restore_clipboard: bool = True):
        self.method = method
        self.typing_delay = typing_delay
        self.restore_clipboard = restore_clipboard
        self._has_xdotool = _check_tool("xdotool")
        self._has_xclip = _check_tool("xclip")

    def check_dependencies(self) -> list[str]:
        """Check which required tools are missing."""
        missing = []
        if not self._has_xdotool:
            missing.append("xdotool")
        if not self._has_xclip:
            missing.append("xclip")
        return missing

    def inject(self, text: str) -> bool:
        """Inject text into the currently focused application.

        Returns True on success, False on failure.
        """
        if not text or not text.strip():
            logger.debug("Nothing to inject (empty text)")
            return True

        text = text.strip()

        if not self._has_xdotool:
            logger.error("xdotool not found. Install it: sudo apt install xdotool")
            return False

        if self.method == "type":
            return self._inject_type(text)
        elif self.method == "clipboard":
            return self._inject_clipboard(text)
        else:
            return self._inject_auto(text)

    def _inject_auto(self, text: str) -> bool:
        """Auto-select injection strategy based on text characteristics."""
        use_clipboard = (
            len(text) > CLIPBOARD_THRESHOLD
            or not text.isascii()
            or "\n" in text
        )

        if use_clipboard and self._has_xclip:
            logger.debug("Auto-selected clipboard injection (%d chars)", len(text))
            return self._inject_clipboard(text)
        else:
            logger.debug("Auto-selected xdotool type injection (%d chars)", len(text))
            return self._inject_type(text)

    def _inject_type(self, text: str) -> bool:
        success = _inject_via_xdotool_type(text, self.typing_delay)
        if success:
            logger.info("Injected %d chars via xdotool type", len(text))
        else:
            logger.error("xdotool type injection failed")
        return success

    def _inject_clipboard(self, text: str) -> bool:
        if not self._has_xclip:
            logger.warning("xclip not available, falling back to xdotool type")
            return self._inject_type(text)

        success = _inject_via_clipboard(text, self.restore_clipboard)
        if success:
            logger.info("Injected %d chars via clipboard paste", len(text))
        else:
            logger.error("Clipboard injection failed")
        return success
