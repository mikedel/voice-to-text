"""YAML configuration loader with XDG paths and defaults merging."""

import logging
import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

APP_NAME = "voice-to-text"

DEFAULT_CONFIG: dict[str, Any] = {
    "model": {
        "size": "base",
        "language": "en",
        "device": "auto",
    },
    "audio": {
        "sample_rate": 16000,
        "input_device": None,
    },
    "hotkeys": {
        "toggle": "<super>+<shift>+v",
        "push_to_talk": "<super>+<shift>+b",
        "switch_mode": "<super>+<shift>+c",
        "cancel": "<super>+<shift>+x",
    },
    "mode": "batch",
    "injection": {
        "method": "auto",
        "typing_delay": 0.01,
        "restore_clipboard": True,
    },
    "vad": {
        "threshold": 0.5,
        "min_speech_duration": 0.25,
        "min_silence_duration": 0.8,
    },
    "notifications": {
        "enabled": True,
        "sound": False,
    },
    "logging": {
        "level": "INFO",
        "file": None,
    },
}

VALID_MODEL_SIZES = ("tiny", "base", "small", "medium", "large-v3")
VALID_DEVICES = ("auto", "cpu", "cuda")
VALID_MODES = ("batch", "continuous")
VALID_INJECTION_METHODS = ("auto", "type", "clipboard")
VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def get_config_dir() -> Path:
    xdg_config = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(xdg_config) / APP_NAME


def get_data_dir() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    return Path(xdg_data) / APP_NAME


def get_cache_dir() -> Path:
    xdg_cache = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
    return Path(xdg_cache) / APP_NAME


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base, returning a new dict."""
    result = deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _validate_config(config: dict) -> list[str]:
    """Validate config values and return a list of warning messages."""
    warnings = []

    model_size = config.get("model", {}).get("size", "base")
    if model_size not in VALID_MODEL_SIZES:
        warnings.append(f"Invalid model.size '{model_size}', must be one of {VALID_MODEL_SIZES}")

    device = config.get("model", {}).get("device", "auto")
    if device not in VALID_DEVICES:
        warnings.append(f"Invalid model.device '{device}', must be one of {VALID_DEVICES}")

    mode = config.get("mode", "batch")
    if mode not in VALID_MODES:
        warnings.append(f"Invalid mode '{mode}', must be one of {VALID_MODES}")

    injection_method = config.get("injection", {}).get("method", "auto")
    if injection_method not in VALID_INJECTION_METHODS:
        warnings.append(f"Invalid injection.method '{injection_method}', must be one of {VALID_INJECTION_METHODS}")

    log_level = config.get("logging", {}).get("level", "INFO")
    if log_level not in VALID_LOG_LEVELS:
        warnings.append(f"Invalid logging.level '{log_level}', must be one of {VALID_LOG_LEVELS}")

    sample_rate = config.get("audio", {}).get("sample_rate", 16000)
    if sample_rate not in (8000, 16000, 22050, 44100, 48000):
        warnings.append(f"Unusual audio.sample_rate {sample_rate}, Whisper expects 16000")

    return warnings


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load configuration from YAML file, merged with defaults.

    Resolution order (later overrides earlier):
    1. Built-in defaults
    2. User config at ~/.config/voice-to-text/config.yaml
    3. Explicit config_path argument (if provided)
    """
    config = deepcopy(DEFAULT_CONFIG)

    user_config_path = get_config_dir() / "config.yaml"
    if user_config_path.exists():
        logger.info("Loading user config from %s", user_config_path)
        with open(user_config_path) as f:
            user_config = yaml.safe_load(f) or {}
        config = _deep_merge(config, user_config)

    if config_path is not None:
        explicit_path = Path(config_path)
        if not explicit_path.exists():
            raise FileNotFoundError(f"Config file not found: {explicit_path}")
        logger.info("Loading explicit config from %s", explicit_path)
        with open(explicit_path) as f:
            explicit_config = yaml.safe_load(f) or {}
        config = _deep_merge(config, explicit_config)

    warnings = _validate_config(config)
    for warning in warnings:
        logger.warning("Config validation: %s", warning)

    return config


def save_default_config() -> Path:
    """Write the default config to the user config directory if it doesn't exist."""
    config_dir = get_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / "config.yaml"

    if not config_path.exists():
        default_yaml_path = Path(__file__).parent.parent.parent / "config" / "default.yaml"
        if default_yaml_path.exists():
            config_path.write_text(default_yaml_path.read_text())
        else:
            with open(config_path, "w") as f:
                yaml.dump(DEFAULT_CONFIG, f, default_flow_style=False, sort_keys=False)
        logger.info("Created default config at %s", config_path)

    return config_path
