"""Safe rendering helpers for user-supplied filesystem paths."""

from __future__ import annotations

import os
import shlex
import unicodedata
from pathlib import Path
from typing import Final


def display_path(path: Path) -> str:
    """Render a path without allowing control characters to forge output."""
    rendered: list[str] = []
    for character in str(path):
        category = unicodedata.category(character)
        if category not in {"Cc", "Cf", "Zl", "Zp"}:
            rendered.append(character)
            continue
        ####
        escapes = {
            "\a": r"\a",
            "\b": r"\b",
            "\t": r"\t",
            "\n": r"\n",
            "\v": r"\v",
            "\f": r"\f",
            "\r": r"\r",
        }
        rendered.append(escapes.get(character, f"\\u{ord(character):04x}"))
    ####
    return "".join(rendered)
####


_WINDOWS_SAFE_PATH_CHARACTERS: Final = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789\\/.:_-"
)


def quote_shell_path(path: Path) -> str:
    """Return a path spelling that stays one argument in a copied shell command.

    Safe paths keep the display spelling. Paths with spaces or other shell
    metacharacters are quoted for the current platform so the command stays
    readable on Windows and POSIX.
    """
    rendered = display_path(path)
    if os.name == "nt":
        if rendered and all(character in _WINDOWS_SAFE_PATH_CHARACTERS for character in rendered):
            return rendered
        ####
        return '"' + rendered.replace('"', r"\"") + '"'
    ####
    return shlex.quote(rendered)
####
