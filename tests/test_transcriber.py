"""Tests for transcription engine."""

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from voice_to_text.transcriber import Transcriber, _detect_compute_device


class TestDetectComputeDevice:
    def test_explicit_cpu(self):
        device, compute_type = _detect_compute_device("cpu")
        assert device == "cpu"
        assert compute_type == "int8"

    def test_explicit_cuda(self):
        device, compute_type = _detect_compute_device("cuda")
        assert device == "cuda"
        assert compute_type == "float16"

    @patch.dict("sys.modules", {"torch": None})
    def test_auto_fallback_to_cpu(self):
        device, compute_type = _detect_compute_device("auto")
        assert device == "cpu"
        assert compute_type == "int8"


class TestTranscriber:
    def test_invalid_model_size(self):
        with pytest.raises(ValueError, match="Invalid model size"):
            Transcriber(model_size="huge")

    def test_valid_model_sizes(self):
        for size in ("tiny", "base", "small", "medium", "large-v3"):
            t = Transcriber(model_size=size)
            assert t.model_size == size

    def test_not_loaded_initially(self):
        t = Transcriber()
        assert t.is_loaded is False
        assert t.device_info == "not loaded"

    def test_transcribe_empty_audio(self):
        t = Transcriber()
        mock_model = MagicMock()
        t._model = mock_model

        result = t.transcribe(np.array([], dtype=np.float32))
        assert result == ""
        mock_model.transcribe.assert_not_called()

    def test_transcribe_segment_empty_audio(self):
        t = Transcriber()
        mock_model = MagicMock()
        t._model = mock_model

        result = t.transcribe_segment(np.array([], dtype=np.float32))
        assert result == ""
        mock_model.transcribe.assert_not_called()

    def test_transcribe_calls_model(self):
        t = Transcriber()
        mock_model = MagicMock()

        mock_segment = MagicMock()
        mock_segment.start = 0.0
        mock_segment.end = 1.0
        mock_segment.text = " Hello world "

        mock_info = MagicMock()
        mock_info.language = "en"
        mock_info.language_probability = 0.99
        mock_info.duration = 1.0

        mock_model.transcribe.return_value = ([mock_segment], mock_info)
        t._model = mock_model

        audio = np.random.randn(16000).astype(np.float32)
        result = t.transcribe(audio)

        assert result == "Hello world"
        mock_model.transcribe.assert_called_once()
