"""Terminal styling helpers with POSIX and Windows support."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import TextIO


def _bool_env(name: str) -> bool:
    value = os.environ.get(name, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def _enable_windows_ansi(stream: TextIO) -> bool:
    """Enable Windows VT processing for ANSI colors when possible."""
    try:
        import ctypes
        import msvcrt

        get_osfhandle = getattr(msvcrt, "get_osfhandle", None)
        if not callable(get_osfhandle):
            return False
        handle = get_osfhandle(stream.fileno())

        windll = getattr(ctypes, "windll", None)
        kernel32 = getattr(windll, "kernel32", None)
        if kernel32 is None:
            return False
        mode = ctypes.c_uint()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)) == 0:
            return False
        enable_vt = 0x0004
        if mode.value & enable_vt:
            return True
        return kernel32.SetConsoleMode(handle, mode.value | enable_vt) != 0
    except (ImportError, OSError, AttributeError, ValueError, TypeError):
        return False


def color_enabled(stream: TextIO) -> bool:
    """Return True when ANSI colors should be emitted."""
    if _bool_env("NO_COLOR"):
        return False
    if _bool_env("FORCE_COLOR"):
        if os.name == "nt":
            _enable_windows_ansi(stream)
        return True
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    if os.name == "nt":
        return _enable_windows_ansi(stream)
    return True


@dataclass(frozen=True)
class TerminalStyle:
    """ANSI style wrapper with no-op mode."""

    enabled: bool = False

    def _wrap(self, code: str, text: str) -> str:
        """Return wrapped ANSI string when styling is enabled."""
        if not self.enabled:
            return text
        return f"\x1b[{code}m{text}\x1b[0m"

    def bold(self, text: str) -> str:
        """Apply bold style."""
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        """Apply dim style."""
        return self._wrap("2", text)

    def red(self, text: str) -> str:
        """Apply red foreground color."""
        return self._wrap("31", text)

    def green(self, text: str) -> str:
        """Apply green foreground color."""
        return self._wrap("32", text)

    def yellow(self, text: str) -> str:
        """Apply yellow foreground color."""
        return self._wrap("33", text)

    def blue(self, text: str) -> str:
        """Apply blue foreground color."""
        return self._wrap("34", text)

    def magenta(self, text: str) -> str:
        """Apply magenta foreground color."""
        return self._wrap("35", text)

    def cyan(self, text: str) -> str:
        """Apply cyan foreground color."""
        return self._wrap("36", text)


def style_for_stdout() -> TerminalStyle:
    """Return terminal style based on current stdout capabilities."""
    return TerminalStyle(enabled=color_enabled(sys.stdout))
