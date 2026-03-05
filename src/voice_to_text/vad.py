"""Voice activity detection using Silero VAD."""

import logging
from collections import deque
from enum import Enum, auto

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
# Silero VAD expects 30ms frames at 16kHz = 480 samples
FRAME_SAMPLES = 480


class SpeechState(Enum):
    SILENCE = auto()
    SPEAKING = auto()


class VoiceActivityDetector:
    """Detects speech segments using Silero VAD model.

    Buffers audio frames and emits complete speech segments when silence
    is detected after speech, enabling sentence-at-a-time transcription.
    """

    def __init__(
        self,
        threshold: float = 0.5,
        min_speech_duration: float = 0.25,
        min_silence_duration: float = 0.8,
        sample_rate: int = SAMPLE_RATE,
    ):
        self.threshold = threshold
        self.min_speech_samples = int(min_speech_duration * sample_rate)
        self.min_silence_samples = int(min_silence_duration * sample_rate)
        self.sample_rate = sample_rate

        self._model = None
        self._state = SpeechState.SILENCE
        self._speech_buffer: list[np.ndarray] = []
        self._speech_sample_count = 0
        self._silence_sample_count = 0
        # Pre-speech buffer to capture audio slightly before VAD triggers
        self._pre_speech_buffer: deque[np.ndarray] = deque(maxlen=10)

    def load_model(self) -> None:
        """Load the Silero VAD model."""
        import torch

        logger.info("Loading Silero VAD model")
        model, utils = torch.hub.load(
            repo_or_dir="snakers4/silero-vad",
            model="silero_vad",
            trust_repo=True,
        )
        self._model = model
        self._get_speech_prob = self._make_prob_fn(model)
        logger.info("Silero VAD model loaded")

    def _make_prob_fn(self, model):
        """Create a function that returns speech probability for an audio frame."""
        import torch

        def get_prob(audio_frame: np.ndarray) -> float:
            tensor = torch.from_numpy(audio_frame).float()
            return model(tensor, self.sample_rate).item()

        return get_prob

    def ensure_model(self) -> None:
        if self._model is None:
            self.load_model()

    def reset(self) -> None:
        """Reset the VAD state."""
        self._state = SpeechState.SILENCE
        self._speech_buffer.clear()
        self._speech_sample_count = 0
        self._silence_sample_count = 0
        self._pre_speech_buffer.clear()
        if self._model is not None:
            self._model.reset_states()

    def process_audio(self, audio: np.ndarray) -> np.ndarray | None:
        """Process a chunk of audio and return a speech segment when one completes.

        Feed continuous audio chunks into this method. Returns None while
        speech is ongoing, and returns the complete speech segment (as a
        numpy array) when silence after speech is detected.

        Args:
            audio: Float32 audio chunk at the configured sample rate.

        Returns:
            Complete speech segment as numpy array, or None if still collecting.
        """
        self.ensure_model()

        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        # Process in VAD-sized frames
        offset = 0
        completed_segment = None

        while offset + FRAME_SAMPLES <= len(audio):
            frame = audio[offset:offset + FRAME_SAMPLES]
            offset += FRAME_SAMPLES

            prob = self._get_speech_prob(frame)
            is_speech = prob >= self.threshold

            if self._state == SpeechState.SILENCE:
                if is_speech:
                    self._state = SpeechState.SPEAKING
                    self._silence_sample_count = 0
                    # Include pre-speech buffer for a smoother start
                    self._speech_buffer = list(self._pre_speech_buffer)
                    self._speech_buffer.append(frame)
                    self._speech_sample_count = sum(len(c) for c in self._speech_buffer)
                else:
                    self._pre_speech_buffer.append(frame)

            elif self._state == SpeechState.SPEAKING:
                self._speech_buffer.append(frame)
                self._speech_sample_count += len(frame)

                if not is_speech:
                    self._silence_sample_count += len(frame)
                    if self._silence_sample_count >= self.min_silence_samples:
                        if self._speech_sample_count >= self.min_speech_samples:
                            completed_segment = np.concatenate(self._speech_buffer)
                            logger.debug("Speech segment: %.2fs", len(completed_segment) / self.sample_rate)
                        else:
                            logger.debug("Discarding short speech: %.2fs", self._speech_sample_count / self.sample_rate)

                        self._speech_buffer.clear()
                        self._speech_sample_count = 0
                        self._silence_sample_count = 0
                        self._state = SpeechState.SILENCE
                        self._pre_speech_buffer.clear()
                else:
                    self._silence_sample_count = 0

        # Handle remaining samples that don't fill a complete frame
        remaining = len(audio) - offset
        if remaining > 0:
            leftover = audio[offset:]
            if self._state == SpeechState.SPEAKING:
                self._speech_buffer.append(leftover)
                self._speech_sample_count += remaining

        return completed_segment

    def flush(self) -> np.ndarray | None:
        """Flush any remaining speech buffer (call when stopping recording)."""
        if self._state == SpeechState.SPEAKING and self._speech_sample_count >= self.min_speech_samples:
            segment = np.concatenate(self._speech_buffer)
            self._speech_buffer.clear()
            self._speech_sample_count = 0
            self._state = SpeechState.SILENCE
            return segment

        self.reset()
        return None

    @property
    def is_speaking(self) -> bool:
        return self._state == SpeechState.SPEAKING
