"""Tests for configuration loading and validation."""

import os
import tempfile
from pathlib import Path

import pytest
import yaml

from voice_to_text.config import (
    DEFAULT_CONFIG,
    _deep_merge,
    _validate_config,
    get_cache_dir,
    get_config_dir,
    get_data_dir,
    load_config,
)


class TestDeepMerge:
    def test_simple_override(self):
        base = {"a": 1, "b": 2}
        override = {"b": 3}
        result = _deep_merge(base, override)
        assert result == {"a": 1, "b": 3}

    def test_nested_override(self):
        base = {"model": {"size": "base", "language": "en"}}
        override = {"model": {"size": "large-v3"}}
        result = _deep_merge(base, override)
        assert result["model"]["size"] == "large-v3"
        assert result["model"]["language"] == "en"

    def test_add_new_key(self):
        base = {"a": 1}
        override = {"b": 2}
        result = _deep_merge(base, override)
        assert result == {"a": 1, "b": 2}

    def test_does_not_mutate_base(self):
        base = {"model": {"size": "base"}}
        override = {"model": {"size": "tiny"}}
        _deep_merge(base, override)
        assert base["model"]["size"] == "base"

    def test_empty_override(self):
        base = {"a": 1}
        result = _deep_merge(base, {})
        assert result == {"a": 1}

    def test_deeply_nested(self):
        base = {"a": {"b": {"c": 1, "d": 2}}}
        override = {"a": {"b": {"c": 99}}}
        result = _deep_merge(base, override)
        assert result["a"]["b"]["c"] == 99
        assert result["a"]["b"]["d"] == 2


class TestValidateConfig:
    def test_default_config_valid(self):
        warnings = _validate_config(DEFAULT_CONFIG)
        assert warnings == []

    def test_invalid_model_size(self):
        config = _deep_merge(DEFAULT_CONFIG, {"model": {"size": "huge"}})
        warnings = _validate_config(config)
        assert any("model.size" in w for w in warnings)

    def test_invalid_device(self):
        config = _deep_merge(DEFAULT_CONFIG, {"model": {"device": "tpu"}})
        warnings = _validate_config(config)
        assert any("model.device" in w for w in warnings)

    def test_invalid_mode(self):
        config = _deep_merge(DEFAULT_CONFIG, {"mode": "realtime"})
        warnings = _validate_config(config)
        assert any("mode" in w for w in warnings)

    def test_invalid_injection_method(self):
        config = _deep_merge(DEFAULT_CONFIG, {"injection": {"method": "magic"}})
        warnings = _validate_config(config)
        assert any("injection.method" in w for w in warnings)

    def test_unusual_sample_rate(self):
        config = _deep_merge(DEFAULT_CONFIG, {"audio": {"sample_rate": 11025}})
        warnings = _validate_config(config)
        assert any("sample_rate" in w for w in warnings)


class TestLoadConfig:
    def test_loads_defaults(self):
        config = load_config()
        assert config["model"]["size"] == "base"
        assert config["mode"] == "batch"
        assert config["audio"]["sample_rate"] == 16000

    def test_loads_explicit_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump({"model": {"size": "tiny"}, "mode": "continuous"}, f)
            f.flush()
            config = load_config(f.name)

        os.unlink(f.name)
        assert config["model"]["size"] == "tiny"
        assert config["mode"] == "continuous"
        assert config["model"]["language"] == "en"

    def test_explicit_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            load_config("/nonexistent/config.yaml")

    def test_explicit_overrides_user_config(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump({"model": {"size": "small"}}, f)
            f.flush()
            config = load_config(f.name)

        os.unlink(f.name)
        assert config["model"]["size"] == "small"


class TestXdgPaths:
    def test_config_dir_default(self):
        if "XDG_CONFIG_HOME" in os.environ:
            del os.environ["XDG_CONFIG_HOME"]
        path = get_config_dir()
        assert path == Path.home() / ".config" / "voice-to-text"

    def test_config_dir_custom(self):
        os.environ["XDG_CONFIG_HOME"] = "/tmp/xdg-config"
        try:
            path = get_config_dir()
            assert path == Path("/tmp/xdg-config/voice-to-text")
        finally:
            del os.environ["XDG_CONFIG_HOME"]

    def test_data_dir(self):
        if "XDG_DATA_HOME" in os.environ:
            del os.environ["XDG_DATA_HOME"]
        path = get_data_dir()
        assert path == Path.home() / ".local" / "share" / "voice-to-text"

    def test_cache_dir(self):
        if "XDG_CACHE_HOME" in os.environ:
            del os.environ["XDG_CACHE_HOME"]
        path = get_cache_dir()
        assert path == Path.home() / ".cache" / "voice-to-text"
