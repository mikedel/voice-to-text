"""Global hotkey listener and dispatcher."""

import logging
import threading
from typing import Callable

from pynput import keyboard

logger = logging.getLogger(__name__)

MODIFIER_MAP = {
    "<super>": {keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r},
    "<shift>": {keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r},
    "<ctrl>": {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r},
    "<alt>": {keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r},
}


def parse_hotkey(hotkey_str: str) -> tuple[set[keyboard.Key], keyboard.KeyCode | keyboard.Key | None]:
    """Parse a hotkey string like '<super>+<shift>+v' into modifiers and key.

    Returns (modifier_keys, trigger_key).
    """
    parts = [p.strip().lower() for p in hotkey_str.split("+")]
    modifiers: set[keyboard.Key] = set()
    trigger = None

    for part in parts:
        matched = False
        for mod_str, mod_keys in MODIFIER_MAP.items():
            if part == mod_str:
                modifiers.update(mod_keys)
                matched = True
                break

        if not matched:
            if len(part) == 1:
                trigger = keyboard.KeyCode.from_char(part)
            elif part.startswith("<") and part.endswith(">"):
                key_name = part[1:-1]
                try:
                    trigger = keyboard.Key[key_name]
                except KeyError:
                    logger.warning("Unknown key name: %s", part)
            else:
                try:
                    trigger = keyboard.Key[part]
                except KeyError:
                    if len(part) == 1:
                        trigger = keyboard.KeyCode.from_char(part)
                    else:
                        logger.warning("Cannot parse key: %s", part)

    return modifiers, trigger


class HotkeyBinding:
    """A single hotkey binding with its modifiers, trigger key, and callback."""

    def __init__(self, name: str, hotkey_str: str, callback: Callable):
        self.name = name
        self.hotkey_str = hotkey_str
        self.callback = callback
        self.modifiers, self.trigger = parse_hotkey(hotkey_str)
        self.is_held = False

    def __repr__(self) -> str:
        return f"HotkeyBinding({self.name}: {self.hotkey_str})"


class HotkeyManager:
    """Manages global hotkey listeners using pynput.

    When possible, starts the listener with suppress=True so that hotkey
    trigger keys are intercepted and never reach the focused application
    (preventing characters from being typed or clipboard pastes). Non-hotkey
    keys are forwarded transparently via a Controller. Falls back to a
    passive (non-suppressing) listener when /dev/uinput is not accessible.
    """

    def __init__(self):
        self._bindings: list[HotkeyBinding] = []
        self._pressed_keys: set = set()
        self._listener: keyboard.Listener | None = None
        self._controller: keyboard.Controller | None = None
        self._lock = threading.Lock()
        self._on_ptt_release: Callable | None = None
        self._suppressed_keys: set = set()
        self._suppress_active = False

    def register(self, name: str, hotkey_str: str, callback: Callable) -> None:
        """Register a hotkey binding."""
        binding = HotkeyBinding(name, hotkey_str, callback)
        self._bindings.append(binding)
        logger.info("Registered hotkey: %s -> %s", hotkey_str, name)

    def register_ptt(self, name: str, hotkey_str: str, on_press: Callable, on_release: Callable) -> None:
        """Register a push-to-talk hotkey with separate press/release callbacks."""
        binding = HotkeyBinding(name, hotkey_str, on_press)
        self._bindings.append(binding)
        self._on_ptt_release = on_release
        self._ptt_binding = binding
        logger.info("Registered PTT hotkey: %s -> %s", hotkey_str, name)

    def _normalize_key(self, key) -> set:
        """Return the set of canonical keys that match the pressed key."""
        result = set()
        result.add(key)

        for mod_keys in MODIFIER_MAP.values():
            if key in mod_keys:
                result.update(mod_keys)
                break

        return result

    def _is_modifier(self, key) -> bool:
        """Check if a key is a modifier (Ctrl, Shift, Alt, Super)."""
        for mod_keys in MODIFIER_MAP.values():
            if key in mod_keys:
                return True
        return False

    def _key_id(self, key) -> tuple:
        """Create a hashable, case-normalized identifier for suppression tracking."""
        if isinstance(key, keyboard.KeyCode):
            if key.char:
                return ("char", key.char.lower())
            return ("vk", getattr(key, "vk", None))
        return ("special", key)

    def _check_modifiers(self, binding: HotkeyBinding) -> bool:
        """Check if all modifiers for a binding are currently pressed."""
        for mod_key in binding.modifiers:
            if mod_key not in self._pressed_keys:
                found = False
                for mod_str, mod_keys in MODIFIER_MAP.items():
                    if mod_key in mod_keys:
                        if any(mk in self._pressed_keys for mk in mod_keys):
                            found = True
                            break
                if not found:
                    return False
        return True

    def _find_matching_binding(self, key) -> HotkeyBinding | None:
        """Return the first binding whose trigger and modifiers match the current state."""
        for binding in self._bindings:
            if binding.trigger is None:
                continue

            trigger_match = False
            if isinstance(binding.trigger, keyboard.KeyCode) and isinstance(key, keyboard.KeyCode):
                if binding.trigger.char and key.char:
                    trigger_match = binding.trigger.char.lower() == key.char.lower()
            elif binding.trigger == key:
                trigger_match = True

            if trigger_match and self._check_modifiers(binding):
                return binding
        return None

    def _forward_press(self, key) -> None:
        if self._suppress_active and self._controller:
            try:
                self._controller.press(key)
            except Exception:
                logger.debug("Failed to forward key press: %s", key)

    def _forward_release(self, key) -> None:
        if self._suppress_active and self._controller:
            try:
                self._controller.release(key)
            except Exception:
                logger.debug("Failed to forward key release: %s", key)

    def _on_press(self, key) -> None:
        with self._lock:
            normalized = self._normalize_key(key)
            self._pressed_keys.update(normalized)

            if self._is_modifier(key):
                self._forward_press(key)
                return

            binding = self._find_matching_binding(key)
            if binding is not None:
                self._suppressed_keys.add(self._key_id(key))

                if hasattr(self, "_ptt_binding") and binding is self._ptt_binding:
                    if not binding.is_held:
                        binding.is_held = True
                        logger.debug("Hotkey pressed: %s", binding.name)
                        threading.Thread(target=binding.callback, daemon=True).start()
                else:
                    logger.debug("Hotkey triggered: %s", binding.name)
                    threading.Thread(target=binding.callback, daemon=True).start()
                return

            self._forward_press(key)

    def _on_release(self, key) -> None:
        with self._lock:
            normalized = self._normalize_key(key)
            self._pressed_keys -= normalized

            key_id = self._key_id(key)
            was_suppressed = key_id in self._suppressed_keys
            if was_suppressed:
                self._suppressed_keys.discard(key_id)

            if hasattr(self, "_ptt_binding") and self._on_ptt_release:
                binding = self._ptt_binding
                trigger_match = False
                if isinstance(binding.trigger, keyboard.KeyCode) and isinstance(key, keyboard.KeyCode):
                    if binding.trigger.char and key.char:
                        trigger_match = binding.trigger.char.lower() == key.char.lower()
                elif binding.trigger == key:
                    trigger_match = True

                if trigger_match and binding.is_held:
                    binding.is_held = False
                    logger.debug("PTT released: %s", binding.name)
                    threading.Thread(target=self._on_ptt_release, daemon=True).start()

            if not was_suppressed:
                self._forward_release(key)

    def start(self) -> None:
        """Start the global hotkey listener.

        Attempts suppress=True first so hotkey trigger keys don't reach
        other applications.  Falls back to a passive listener when uinput
        is unavailable.
        """
        if self._listener is not None:
            logger.warning("Hotkey listener already running")
            return

        logger.info("Starting global hotkey listener")

        self._controller = keyboard.Controller()
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
            suppress=True,
        )
        self._listener.daemon = True
        self._listener.start()

        self._listener.join(timeout=0.5)
        if self._listener.is_alive():
            self._suppress_active = True
            logger.info("Hotkey listener started with key suppression enabled")
        else:
            logger.warning(
                "Key suppression not available — hotkey trigger keys may still "
                "reach focused applications. Ensure /dev/uinput is accessible "
                "(e.g. add your user to the 'input' group and re-login).",
            )
            self._suppress_active = False
            self._controller = None
            self._listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self._listener.daemon = True
            self._listener.start()

    def stop(self) -> None:
        """Stop the global hotkey listener."""
        if self._listener is not None:
            logger.info("Stopping global hotkey listener")
            self._listener.stop()
            self._listener = None
            self._suppress_active = False
            self._controller = None

    @property
    def is_running(self) -> bool:
        return self._listener is not None and self._listener.is_alive()
