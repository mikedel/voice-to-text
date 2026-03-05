"""Main application orchestrator and state machine."""

import logging
import queue
import threading
import time
from enum import Enum, auto
from typing import Any

import numpy as np

from voice_to_text.audio import AudioCapture
from voice_to_text.config import load_config
from voice_to_text.hotkeys import HotkeyManager
from voice_to_text.injector import TextInjector
from voice_to_text.logger import setup_logging
from voice_to_text.notifications import Notifier
from voice_to_text.transcriber import Transcriber
from voice_to_text.vad import VoiceActivityDetector

logger = logging.getLogger(__name__)


class AppState(Enum):
    IDLE = auto()
    LISTENING = auto()
    PROCESSING = auto()
    ERROR = auto()


class VoiceToTextApp:
    """Main application that orchestrates all components."""

    def __init__(self, config: dict[str, Any] | None = None, config_path: str | None = None):
        self.config = config or load_config(config_path)
        self._state = AppState.IDLE
        self._mode = self.config.get("mode", "batch")
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._continuous_thread: threading.Thread | None = None
        self._state_callbacks: list = []

        setup_logging(
            level=self.config.get("logging", {}).get("level", "INFO"),
            log_file=self.config.get("logging", {}).get("file"),
        )

        audio_cfg = self.config.get("audio", {})
        self._audio = AudioCapture(
            sample_rate=audio_cfg.get("sample_rate", 16000),
            device=audio_cfg.get("input_device"),
        )

        model_cfg = self.config.get("model", {})
        self._transcriber = Transcriber(
            model_size=model_cfg.get("size", "base"),
            language=model_cfg.get("language", "en"),
            device=model_cfg.get("device", "auto"),
        )

        vad_cfg = self.config.get("vad", {})
        self._vad = VoiceActivityDetector(
            threshold=vad_cfg.get("threshold", 0.5),
            min_speech_duration=vad_cfg.get("min_speech_duration", 0.25),
            min_silence_duration=vad_cfg.get("min_silence_duration", 0.8),
        )

        injection_cfg = self.config.get("injection", {})
        self._injector = TextInjector(
            method=injection_cfg.get("method", "auto"),
            typing_delay=injection_cfg.get("typing_delay", 0.01),
            restore_clipboard=injection_cfg.get("restore_clipboard", True),
        )

        notif_cfg = self.config.get("notifications", {})
        self._notifier = Notifier(enabled=notif_cfg.get("enabled", True))

        self._hotkeys = HotkeyManager()

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def mode(self) -> str:
        return self._mode

    def on_state_change(self, callback) -> None:
        """Register a callback for state changes: callback(old_state, new_state)."""
        self._state_callbacks.append(callback)

    def _set_state(self, new_state: AppState) -> None:
        old_state = self._state
        self._state = new_state
        logger.info("State: %s -> %s", old_state.name, new_state.name)
        for cb in self._state_callbacks:
            try:
                cb(old_state, new_state)
            except Exception:
                logger.exception("State change callback error")

    def initialize(self) -> None:
        """Load models and verify dependencies. Call before start()."""
        logger.info("Initializing Voice-to-Text...")

        missing = self._injector.check_dependencies()
        if missing:
            logger.error("Missing system dependencies: %s", ", ".join(missing))
            logger.error("Run: sudo apt install %s", " ".join(missing))

        logger.info("Loading transcription model...")
        self._transcriber.load_model()
        logger.info("Model loaded: %s", self._transcriber.device_info)

        if self._mode == "continuous":
            logger.info("Loading VAD model for continuous mode...")
            self._vad.load_model()

    def _setup_hotkeys(self) -> None:
        """Register all hotkey bindings from config."""
        hotkey_cfg = self.config.get("hotkeys", {})

        toggle_key = hotkey_cfg.get("toggle", "<super>+<shift>+v")
        self._hotkeys.register("toggle", toggle_key, self._on_toggle)

        ptt_key = hotkey_cfg.get("push_to_talk", "<super>+<shift>+b")
        self._hotkeys.register_ptt("push_to_talk", ptt_key, self._on_ptt_press, self._on_ptt_release)

        switch_key = hotkey_cfg.get("switch_mode", "<super>+<shift>+c")
        self._hotkeys.register("switch_mode", switch_key, self._on_switch_mode)

        cancel_key = hotkey_cfg.get("cancel", "<super>+<shift>+x")
        self._hotkeys.register("cancel", cancel_key, self._on_cancel)

    def start(self) -> None:
        """Start the application (hotkey listener). Does not block."""
        self._setup_hotkeys()
        self._hotkeys.start()
        logger.info("Voice-to-Text started. Press hotkeys to begin recording.")
        logger.info("  Toggle: %s", self.config.get("hotkeys", {}).get("toggle"))
        logger.info("  Push-to-talk: %s", self.config.get("hotkeys", {}).get("push_to_talk"))
        logger.info("  Switch mode: %s", self.config.get("hotkeys", {}).get("switch_mode"))
        logger.info("  Cancel: %s", self.config.get("hotkeys", {}).get("cancel"))
        logger.info("  Current mode: %s", self._mode)

    def stop(self) -> None:
        """Stop all components and clean up."""
        logger.info("Shutting down Voice-to-Text...")
        self._stop_event.set()

        if self._state == AppState.LISTENING:
            self._on_cancel()

        self._hotkeys.stop()
        self._audio.stop()
        logger.info("Shutdown complete")

    def _on_toggle(self) -> None:
        """Handle toggle hotkey press."""
        with self._lock:
            if self._state == AppState.IDLE:
                self._start_recording()
            elif self._state == AppState.LISTENING:
                self._stop_recording_and_transcribe()

    def _on_ptt_press(self) -> None:
        """Handle push-to-talk key press."""
        with self._lock:
            if self._state == AppState.IDLE:
                self._start_recording()

    def _on_ptt_release(self) -> None:
        """Handle push-to-talk key release."""
        with self._lock:
            if self._state == AppState.LISTENING:
                self._stop_recording_and_transcribe()

    def _on_switch_mode(self) -> None:
        """Toggle between batch and continuous modes."""
        with self._lock:
            if self._state != AppState.IDLE:
                logger.warning("Cannot switch mode while recording")
                return

            if self._mode == "batch":
                self._mode = "continuous"
                if not self._vad._model:
                    logger.info("Loading VAD model for continuous mode...")
                    self._vad.load_model()
            else:
                self._mode = "batch"

            logger.info("Switched to %s mode", self._mode)
            self._notifier.mode_changed(self._mode)

    def _on_cancel(self) -> None:
        """Cancel current recording."""
        with self._lock:
            if self._state in (AppState.LISTENING, AppState.PROCESSING):
                logger.info("Cancelling recording")
                self._stop_event.set()
                self._audio.stop()
                self._audio.clear_buffer()
                self._vad.reset()
                self._stop_event.clear()
                self._set_state(AppState.IDLE)
                self._notifier.cancelled()

    def _start_recording(self) -> None:
        """Start audio recording."""
        self._audio.clear_buffer()
        self._audio.start()
        self._set_state(AppState.LISTENING)
        self._notifier.recording_started()

        if self._mode == "continuous":
            self._vad.reset()
            self._stop_event.clear()
            self._continuous_thread = threading.Thread(target=self._continuous_loop, daemon=True)
            self._continuous_thread.start()

    def _stop_recording_and_transcribe(self) -> None:
        """Stop recording and transcribe the captured audio."""
        if self._mode == "continuous":
            self._stop_event.set()
            self._audio.stop()

            # Flush any remaining speech from the VAD
            remaining_audio = self._audio.get_buffered_audio()
            if remaining_audio is not None:
                segment = self._vad.process_audio(remaining_audio)
                if segment is not None:
                    self._transcribe_and_inject(segment)

            final_segment = self._vad.flush()
            if final_segment is not None:
                self._transcribe_and_inject(final_segment)

            self._set_state(AppState.IDLE)
        else:
            self._audio.stop()
            self._set_state(AppState.PROCESSING)
            self._notifier.recording_stopped()

            audio_data = self._audio.get_buffered_audio()
            if audio_data is None or audio_data.size == 0:
                logger.warning("No audio captured")
                self._set_state(AppState.IDLE)
                return

            threading.Thread(target=self._batch_transcribe, args=(audio_data,), daemon=True).start()

    def _batch_transcribe(self, audio_data: np.ndarray) -> None:
        """Transcribe audio in batch mode (runs in a worker thread)."""
        try:
            text = self._transcriber.transcribe(audio_data)
            if text:
                time.sleep(0.1)
                success = self._injector.inject(text)
                if success:
                    self._notifier.text_injected(len(text))
                else:
                    self._notifier.error("Failed to inject text")
            else:
                logger.info("No speech detected in audio")
        except Exception as e:
            logger.exception("Transcription failed")
            self._notifier.error(f"Transcription error: {e}")
            self._set_state(AppState.ERROR)
            time.sleep(1)
        finally:
            with self._lock:
                if self._state != AppState.IDLE:
                    self._set_state(AppState.IDLE)

    def _continuous_loop(self) -> None:
        """Process audio continuously with VAD in a background thread."""
        logger.debug("Continuous mode loop started")
        try:
            while not self._stop_event.is_set():
                audio_chunk = None
                try:
                    audio_chunk = self._audio.audio_queue.get(timeout=0.1)
                except queue.Empty:
                    continue

                if audio_chunk is None:
                    continue

                segment = self._vad.process_audio(audio_chunk)
                if segment is not None:
                    self._transcribe_and_inject(segment)

        except Exception:
            logger.exception("Error in continuous mode loop")
            self._notifier.error("Continuous mode error")
        finally:
            logger.debug("Continuous mode loop ended")

    def _transcribe_and_inject(self, audio_segment: np.ndarray) -> None:
        """Transcribe an audio segment and inject the text."""
        try:
            text = self._transcriber.transcribe_segment(audio_segment)
            if text:
                success = self._injector.inject(text)
                if success:
                    logger.info("Injected: %s", text[:80])
                else:
                    logger.error("Failed to inject text")
        except Exception:
            logger.exception("Segment transcription failed")

    def run_headless(self) -> None:
        """Run the app without a system tray (blocking)."""
        self.initialize()
        self.start()

        try:
            while not self._stop_event.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            logger.info("Interrupted by user")
        finally:
            self.stop()
