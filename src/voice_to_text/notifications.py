"""Desktop notification helper."""

import logging
import shutil
import subprocess

logger = logging.getLogger(__name__)

APP_NAME = "Voice to Text"
_HAS_NOTIFY_SEND = shutil.which("notify-send") is not None


def send_notification(
    summary: str,
    body: str = "",
    urgency: str = "normal",
    timeout_ms: int = 3000,
    icon: str = "audio-input-microphone",
) -> bool:
    """Send a desktop notification using notify-send.

    Args:
        summary: Notification title.
        body: Notification body text.
        urgency: One of "low", "normal", "critical".
        timeout_ms: Auto-dismiss timeout in milliseconds.
        icon: Icon name or path.

    Returns:
        True if notification was sent successfully.
    """
    if not _HAS_NOTIFY_SEND:
        logger.debug("notify-send not available, skipping notification: %s", summary)
        return False

    cmd = [
        "notify-send",
        "--app-name", APP_NAME,
        "--urgency", urgency,
        "--expire-time", str(timeout_ms),
        "--icon", icon,
        summary,
    ]

    if body:
        cmd.append(body)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5.0)
        if result.returncode != 0:
            logger.warning("notify-send failed: %s", result.stderr.strip())
            return False
        return True
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        logger.warning("Failed to send notification: %s", e)
        return False


class Notifier:
    """Manages desktop notifications with an enable/disable toggle."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def notify(self, summary: str, body: str = "", urgency: str = "normal") -> bool:
        if not self.enabled:
            return False
        return send_notification(summary, body, urgency=urgency)

    def recording_started(self) -> bool:
        return self.notify("Recording Started", "Speak now...", urgency="low")

    def recording_stopped(self) -> bool:
        return self.notify("Processing", "Transcribing audio...", urgency="low")

    def text_injected(self, char_count: int) -> bool:
        return self.notify("Text Inserted", f"Inserted {char_count} characters", urgency="low")

    def error(self, message: str) -> bool:
        return self.notify("Error", message, urgency="critical")

    def mode_changed(self, mode: str) -> bool:
        return self.notify("Mode Changed", f"Switched to {mode} mode")

    def cancelled(self) -> bool:
        return self.notify("Cancelled", "Recording cancelled", urgency="low")
