"""Safe rendering helpers for user-supplied filesystem paths."""

from __future__ import annotations

import os
import shlex
import unicodedata
from pathlib import Path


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


def quote_shell_path(path: Path) -> str:
    """Return a path spelling that stays one argument in a copied shell command.

    Paths without spaces keep the display spelling. Paths that contain spaces are
    quoted for the current platform so the command stays readable on Windows and POSIX.
    """
    rendered = display_path(path)
    if " " not in rendered:
        return rendered
    ####
    if os.name == "nt":
        return '"' + rendered.replace('"', r"\"") + '"'
    ####
    return shlex.quote(rendered)
####
