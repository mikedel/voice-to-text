"""Tests for audio capture module."""

from unittest.mock import MagicMock, patch

import numpy as np

from voice_to_text.audio import AudioDevice, resolve_device


class TestAudioDevice:
    def test_repr(self):
        dev = AudioDevice(0, "Test Mic", 1, 44100.0, is_default=True)
        assert "Test Mic" in repr(dev)
        assert "DEFAULT" in repr(dev)

    def test_repr_not_default(self):
        dev = AudioDevice(1, "Other Mic", 2, 48000.0, is_default=False)
        assert "DEFAULT" not in repr(dev)


class TestResolveDevice:
    def test_none_returns_none(self):
        assert resolve_device(None) is None

    def test_int_returns_int(self):
        assert resolve_device(3) == 3

    def test_numeric_string(self):
        assert resolve_device("5") == 5

    @patch("voice_to_text.audio.list_input_devices")
    def test_name_match(self, mock_list):
        mock_list.return_value = [
            AudioDevice(0, "Built-in Microphone", 1, 44100.0),
            AudioDevice(2, "USB Headset", 1, 48000.0),
        ]
        assert resolve_device("USB Headset") == 2

    @patch("voice_to_text.audio.list_input_devices")
    def test_partial_name_match(self, mock_list):
        mock_list.return_value = [
            AudioDevice(0, "Built-in Microphone", 1, 44100.0),
            AudioDevice(2, "USB Headset Microphone", 1, 48000.0),
        ]
        assert resolve_device("headset") == 2

    @patch("voice_to_text.audio.list_input_devices")
    def test_no_match_raises(self, mock_list):
        mock_list.return_value = [
            AudioDevice(0, "Built-in Microphone", 1, 44100.0),
        ]
        import pytest
        with pytest.raises(ValueError, match="No input device matching"):
            resolve_device("Nonexistent Device")
