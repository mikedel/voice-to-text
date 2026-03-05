"""Audio capture, device enumeration, and stream management."""

import logging
import queue
import threading
from typing import Any

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)

WHISPER_SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "float32"
BLOCK_DURATION_MS = 30
BLOCK_SIZE = int(WHISPER_SAMPLE_RATE * BLOCK_DURATION_MS / 1000)


class AudioDevice:
    """Represents an available audio input device."""

    def __init__(self, index: int, name: str, channels: int, default_sample_rate: float, is_default: bool = False):
        self.index = index
        self.name = name
        self.channels = channels
        self.default_sample_rate = default_sample_rate
        self.is_default = is_default

    def __repr__(self) -> str:
        default_marker = " [DEFAULT]" if self.is_default else ""
        return f"AudioDevice({self.index}: {self.name}, {self.channels}ch, {self.default_sample_rate}Hz{default_marker})"


def list_input_devices() -> list[AudioDevice]:
    """Enumerate all available audio input devices."""
    devices = sd.query_devices()
    default_input_idx = sd.default.device[0]
    input_devices = []

    for i, dev in enumerate(devices):
        if dev["max_input_channels"] > 0:
            input_devices.append(AudioDevice(
                index=i,
                name=dev["name"],
                channels=dev["max_input_channels"],
                default_sample_rate=dev["default_samplerate"],
                is_default=(i == default_input_idx),
            ))

    return input_devices


def resolve_device(input_device: int | str | None) -> int | None:
    """Resolve a device name or index to a device index. Returns None for system default."""
    if input_device is None:
        return None

    if isinstance(input_device, int):
        return input_device

    if isinstance(input_device, str):
        if input_device.isdigit():
            return int(input_device)
        devices = list_input_devices()
        for dev in devices:
            if input_device.lower() in dev.name.lower():
                return dev.index
        raise ValueError(f"No input device matching '{input_device}' found. Available: {[d.name for d in devices]}")

    return None


class AudioCapture:
    """Non-blocking audio capture using sounddevice with a thread-safe output queue."""

    def __init__(self, sample_rate: int = WHISPER_SAMPLE_RATE, device: int | str | None = None, block_size: int = BLOCK_SIZE):
        self.sample_rate = sample_rate
        self.device = resolve_device(device)
        self.block_size = block_size
        self.audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self._recording = False

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info: Any, status: sd.CallbackFlags) -> None:
        if status:
            logger.warning("Audio callback status: %s", status)
        if self._recording:
            self.audio_queue.put(indata.copy().flatten())

    def start(self) -> None:
        """Start capturing audio from the configured device."""
        with self._lock:
            if self._stream is not None:
                logger.warning("Audio capture already running")
                return

            logger.info("Starting audio capture (device=%s, rate=%d)", self.device, self.sample_rate)
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                blocksize=self.block_size,
                device=self.device,
                channels=CHANNELS,
                dtype=DTYPE,
                callback=self._audio_callback,
            )
            self._recording = True
            self._stream.start()

    def stop(self) -> None:
        """Stop capturing audio and close the stream."""
        with self._lock:
            self._recording = False
            if self._stream is not None:
                logger.info("Stopping audio capture")
                self._stream.stop()
                self._stream.close()
                self._stream = None

    def get_buffered_audio(self) -> np.ndarray | None:
        """Drain the audio queue and return concatenated audio as a single numpy array."""
        chunks = []
        while not self.audio_queue.empty():
            try:
                chunks.append(self.audio_queue.get_nowait())
            except queue.Empty:
                break

        if not chunks:
            return None

        return np.concatenate(chunks)

    def clear_buffer(self) -> None:
        """Discard any buffered audio data."""
        while not self.audio_queue.empty():
            try:
                self.audio_queue.get_nowait()
            except queue.Empty:
                break

    @property
    def is_recording(self) -> bool:
        return self._recording


def test_microphone(device: int | str | None = None, duration: float = 5.0) -> None:
    """Record from a mic for a few seconds and print RMS levels."""
    device_idx = resolve_device(device)
    print(f"Testing microphone (device={device_idx}) for {duration}s...")
    print("Speak into your microphone. You should see level bars.\n")

    def callback(indata: np.ndarray, frames: int, time_info: Any, status: sd.CallbackFlags) -> None:
        if status:
            print(f"  Status: {status}")
        rms = np.sqrt(np.mean(indata ** 2))
        bar_length = int(rms * 200)
        bar = "█" * min(bar_length, 60)
        print(f"\r  Level: {bar:<60} ({rms:.4f})", end="", flush=True)

    with sd.InputStream(
        samplerate=WHISPER_SAMPLE_RATE,
        blocksize=BLOCK_SIZE,
        device=device_idx,
        channels=CHANNELS,
        dtype=DTYPE,
        callback=callback,
    ):
        sd.sleep(int(duration * 1000))

    print("\n\nMicrophone test complete.")
