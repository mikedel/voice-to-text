"""Global hotkey listener and dispatcher.

Uses pynput for keypress detection (via XRecord) and X11 XGrabKey to
prevent registered hotkey combos from reaching the focused application.
XGrabKey only intercepts the specific combos we register — all other
keyboard input passes through untouched.
"""

import logging
import threading
import time
from typing import Callable

from pynput import keyboard

logger = logging.getLogger(__name__)

try:
    from Xlib import X, XK
    from Xlib.display import Display as XDisplay
    _HAS_XLIB = True
except ImportError:
    _HAS_XLIB = False

MODIFIER_MAP = {
    "<super>": {keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r},
    "<shift>": {keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r},
    "<ctrl>": {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r},
    "<alt>": {keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r},
}

_X11_MOD = {
    "<super>": 1 << 6,   # Mod4Mask
    "<shift>": 1 << 0,   # ShiftMask
    "<ctrl>": 1 << 2,    # ControlMask
    "<alt>": 1 << 3,     # Mod1Mask
}
_X11_LOCK_MASK = 1 << 1  # CapsLock
_X11_MOD2_MASK = 1 << 4  # NumLock
_X11_LOCK_COMBOS = (0, _X11_LOCK_MASK, _X11_MOD2_MASK, _X11_LOCK_MASK | _X11_MOD2_MASK)


def _hotkey_to_x11_grab(xdisplay, hotkey_str: str) -> tuple[int, int] | None:
    """Convert a hotkey string to (keycode, modifier_mask) for XGrabKey."""
    parts = [p.strip().lower() for p in hotkey_str.split("+")]
    mod_mask = 0
    trigger_name: str | None = None

    for part in parts:
        if part in _X11_MOD:
            mod_mask |= _X11_MOD[part]
        elif len(part) == 1:
            trigger_name = part
        elif part.startswith("<") and part.endswith(">"):
            trigger_name = part[1:-1]
        else:
            trigger_name = part

    if trigger_name is None:
        return None

    keysym = XK.string_to_keysym(trigger_name)
    if keysym == 0:
        return None

    keycode = xdisplay.keysym_to_keycode(keysym)
    if keycode == 0:
        return None

    return keycode, mod_mask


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

    On X11, uses XGrabKey to prevent registered hotkey combinations from
    reaching the focused application (so pressing e.g. Ctrl+Shift+V won't
    paste). pynput's passive Listener (via XRecord) still detects the
    keypresses for dispatch. All non-hotkey keyboard input is unaffected.
    """

    def __init__(self):
        self._bindings: list[HotkeyBinding] = []
        self._pressed_keys: set = set()
        self._listener: keyboard.Listener | None = None
        self._lock = threading.Lock()
        self._on_ptt_release: Callable | None = None
        self._stop_grab = threading.Event()
        self._grab_thread: threading.Thread | None = None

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

    # ---- X11 key grabbing ------------------------------------------------

    def _grab_x11_keys(self) -> None:
        """Grab registered hotkey combos via XGrabKey so they never reach
        the focused application.  Hands the display off to a background
        thread that drains queued events and ungrabs on stop.
        """
        if not _HAS_XLIB:
            logger.info(
                "python-xlib not available; hotkey combos may produce "
                "side effects in the focused application."
            )
            return

        try:
            xdisplay = XDisplay()
            root = xdisplay.screen().root
            grabbed: list[tuple[int, int]] = []

            for binding in self._bindings:
                result = _hotkey_to_x11_grab(xdisplay, binding.hotkey_str)
                if result is None:
                    logger.warning("Could not map hotkey %s for X11 grab", binding.hotkey_str)
                    continue

                keycode, mod_mask = result
                for extra in _X11_LOCK_COMBOS:
                    root.grab_key(keycode, mod_mask | extra, True, X.GrabModeAsync, X.GrabModeAsync)
                grabbed.append((keycode, mod_mask))
                logger.debug("X11 grab: %s (keycode=%d, mask=0x%x)", binding.hotkey_str, keycode, mod_mask)

            xdisplay.sync()

            if not grabbed:
                xdisplay.close()
                return

            logger.info("Hotkey suppression enabled via X11 key grabs")

            self._stop_grab.clear()
            self._grab_thread = threading.Thread(
                target=self._x11_grab_loop,
                args=(xdisplay, root, grabbed),
                daemon=True,
            )
            self._grab_thread.start()

        except Exception as exc:
            logger.warning("X11 key grab failed (%s) — hotkeys may produce side effects", exc)

    def _x11_grab_loop(self, xdisplay, root, grabbed: list[tuple[int, int]]) -> None:
        """Drain X11 events on the grab display, then ungrab on shutdown."""
        try:
            while not self._stop_grab.is_set():
                while xdisplay.pending_events():
                    xdisplay.next_event()
                self._stop_grab.wait(0.2)

            for keycode, mod_mask in grabbed:
                for extra in _X11_LOCK_COMBOS:
                    root.ungrab_key(keycode, mod_mask | extra)
            xdisplay.sync()
        except Exception:
            logger.debug("Error in X11 grab loop", exc_info=True)
        finally:
            try:
                xdisplay.close()
            except Exception:
                pass

    def _ungrab_x11_keys(self) -> None:
        """Signal the grab thread to release all X11 key grabs and exit."""
        self._stop_grab.set()
        if self._grab_thread is not None:
            self._grab_thread.join(timeout=2.0)
            self._grab_thread = None

    # ---- Key event handling (pynput) -------------------------------------

    def _normalize_key(self, key) -> set:
        """Return the set of canonical keys that match the pressed key."""
        result = set()
        result.add(key)

        for mod_keys in MODIFIER_MAP.values():
            if key in mod_keys:
                result.update(mod_keys)
                break

        return result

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

    def _on_press(self, key) -> None:
        with self._lock:
            normalized = self._normalize_key(key)
            self._pressed_keys.update(normalized)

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
                    if hasattr(self, "_ptt_binding") and binding is self._ptt_binding:
                        if not binding.is_held:
                            binding.is_held = True
                            logger.debug("Hotkey pressed: %s", binding.name)
                            threading.Thread(target=binding.callback, daemon=True).start()
                    else:
                        logger.debug("Hotkey triggered: %s", binding.name)
                        threading.Thread(target=binding.callback, daemon=True).start()

    def _on_release(self, key) -> None:
        with self._lock:
            normalized = self._normalize_key(key)
            self._pressed_keys -= normalized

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

    # ---- Lifecycle -------------------------------------------------------

    def start(self) -> None:
        """Start the global hotkey listener."""
        if self._listener is not None:
            logger.warning("Hotkey listener already running")
            return

        logger.info("Starting global hotkey listener")

        self._grab_x11_keys()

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
        self._ungrab_x11_keys()

    @property
    def is_running(self) -> bool:
        return self._listener is not None and self._listener.is_alive()
