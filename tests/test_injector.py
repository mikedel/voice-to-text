"""Tests for text injection module."""

from unittest.mock import MagicMock, patch

from voice_to_text.injector import TextInjector, _check_tool


class TestCheckTool:
    @patch("shutil.which")
    def test_tool_exists(self, mock_which):
        mock_which.return_value = "/usr/bin/xdotool"
        assert _check_tool("xdotool") is True

    @patch("shutil.which")
    def test_tool_missing(self, mock_which):
        mock_which.return_value = None
        assert _check_tool("nonexistent") is False


class TestTextInjector:
    @patch("voice_to_text.injector._check_tool")
    def test_check_dependencies_all_present(self, mock_check):
        mock_check.return_value = True
        injector = TextInjector()
        injector._has_xdotool = True
        injector._has_xclip = True
        assert injector.check_dependencies() == []

    @patch("voice_to_text.injector._check_tool")
    def test_check_dependencies_missing(self, mock_check):
        mock_check.return_value = False
        injector = TextInjector()
        injector._has_xdotool = False
        injector._has_xclip = False
        missing = injector.check_dependencies()
        assert "xdotool" in missing
        assert "xclip" in missing

    def test_inject_empty_text(self):
        injector = TextInjector()
        injector._has_xdotool = True
        assert injector.inject("") is True
        assert injector.inject("   ") is True

    @patch("voice_to_text.injector._inject_via_xdotool_type")
    def test_auto_selects_type_for_short_ascii(self, mock_type):
        mock_type.return_value = True
        injector = TextInjector(method="auto")
        injector._has_xdotool = True
        injector._has_xclip = True
        injector.inject("hello world")
        mock_type.assert_called_once()

    @patch("voice_to_text.injector._inject_via_clipboard")
    def test_auto_selects_clipboard_for_long_text(self, mock_clip):
        mock_clip.return_value = True
        injector = TextInjector(method="auto")
        injector._has_xdotool = True
        injector._has_xclip = True
        long_text = "a" * 150
        injector.inject(long_text)
        mock_clip.assert_called_once()

    @patch("voice_to_text.injector._inject_via_clipboard")
    def test_auto_selects_clipboard_for_unicode(self, mock_clip):
        mock_clip.return_value = True
        injector = TextInjector(method="auto")
        injector._has_xdotool = True
        injector._has_xclip = True
        injector.inject("café résumé")
        mock_clip.assert_called_once()

    @patch("voice_to_text.injector._inject_via_clipboard")
    def test_auto_selects_clipboard_for_multiline(self, mock_clip):
        mock_clip.return_value = True
        injector = TextInjector(method="auto")
        injector._has_xdotool = True
        injector._has_xclip = True
        injector.inject("line one\nline two")
        mock_clip.assert_called_once()

    def test_inject_fails_without_xdotool(self):
        injector = TextInjector()
        injector._has_xdotool = False
        assert injector.inject("hello") is False

    @patch("voice_to_text.injector._inject_via_xdotool_type")
    def test_forced_type_method(self, mock_type):
        mock_type.return_value = True
        injector = TextInjector(method="type")
        injector._has_xdotool = True
        injector.inject("hello")
        mock_type.assert_called_once()

    @patch("voice_to_text.injector._inject_via_clipboard")
    def test_forced_clipboard_method(self, mock_clip):
        mock_clip.return_value = True
        injector = TextInjector(method="clipboard")
        injector._has_xdotool = True
        injector._has_xclip = True
        injector.inject("hello")
        mock_clip.assert_called_once()
