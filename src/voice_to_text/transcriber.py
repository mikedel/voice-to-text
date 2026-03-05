"""Speech transcription engine using faster-whisper."""

import logging
from pathlib import Path

import numpy as np

from voice_to_text.config import get_cache_dir

logger = logging.getLogger(__name__)

VALID_MODEL_SIZES = ("tiny", "base", "small", "medium", "large-v3")


def _detect_compute_device(preferred: str) -> tuple[str, str]:
    """Determine compute device and type based on preference and hardware availability.

    Returns (device, compute_type) tuple.
    """
    if preferred == "cpu":
        return "cpu", "int8"

    if preferred == "cuda":
        return "cuda", "float16"

    try:
        import torch
        if torch.cuda.is_available():
            logger.info("CUDA available, using GPU with float16")
            return "cuda", "float16"
    except ImportError:
        pass

    logger.info("CUDA not available, falling back to CPU with int8")
    return "cpu", "int8"


class Transcriber:
    """Wraps faster-whisper for batch and streaming transcription."""

    def __init__(self, model_size: str = "base", language: str = "en", device: str = "auto"):
        if model_size not in VALID_MODEL_SIZES:
            raise ValueError(f"Invalid model size '{model_size}'. Must be one of {VALID_MODEL_SIZES}")

        self.model_size = model_size
        self.language = language
        self._device_pref = device
        self._model = None
        self._compute_device: str | None = None
        self._compute_type: str | None = None

    def _get_model_dir(self) -> Path:
        model_dir = get_cache_dir() / "models"
        model_dir.mkdir(parents=True, exist_ok=True)
        return model_dir

    def load_model(self) -> None:
        """Load the Whisper model (downloads on first use)."""
        from faster_whisper import WhisperModel

        self._compute_device, self._compute_type = _detect_compute_device(self._device_pref)
        model_dir = self._get_model_dir()

        logger.info(
            "Loading Whisper model '%s' on %s (%s), cache dir: %s",
            self.model_size, self._compute_device, self._compute_type, model_dir,
        )

        self._model = WhisperModel(
            self.model_size,
            device=self._compute_device,
            compute_type=self._compute_type,
            download_root=str(model_dir),
        )

        logger.info("Model loaded successfully")

    def ensure_model(self) -> None:
        """Load the model if not already loaded."""
        if self._model is None:
            self.load_model()

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe a complete audio array and return the full text.

        Args:
            audio: Float32 numpy array of audio samples at 16kHz mono.
        """
        self.ensure_model()

        if audio.size == 0:
            return ""

        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        segments, info = self._model.transcribe(
            audio,
            language=self.language,
            beam_size=5,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=500,
            ),
        )

        logger.debug("Transcription info: language=%s, probability=%.2f, duration=%.1fs", info.language, info.language_probability, info.duration)

        text_parts = []
        for segment in segments:
            logger.debug("  [%.2fs -> %.2fs] %s", segment.start, segment.end, segment.text)
            text_parts.append(segment.text.strip())

        result = " ".join(text_parts)
        logger.info("Transcribed %d chars from %.1fs audio", len(result), info.duration)

        return result

    def transcribe_segment(self, audio: np.ndarray) -> str:
        """Transcribe a short audio segment (for streaming/continuous mode).

        Uses simpler settings optimized for shorter utterances.
        """
        self.ensure_model()

        if audio.size == 0:
            return ""

        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        segments, _info = self._model.transcribe(
            audio,
            language=self.language,
            beam_size=3,
            vad_filter=False,
        )

        text_parts = []
        for segment in segments:
            text_parts.append(segment.text.strip())

        return " ".join(text_parts)

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def device_info(self) -> str:
        if self._compute_device is None:
            return "not loaded"
        return f"{self._compute_device} ({self._compute_type})"


def download_model(model_size: str = "base") -> None:
    """Pre-download a model to the cache directory."""
    if model_size not in VALID_MODEL_SIZES:
        raise ValueError(f"Invalid model size '{model_size}'. Must be one of {VALID_MODEL_SIZES}")

    print(f"Downloading Whisper model '{model_size}'...")
    t = Transcriber(model_size=model_size)
    t.load_model()
    print(f"Model '{model_size}' downloaded and ready.")
