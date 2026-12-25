"""Locate policy errors without guessing from matching strings in comments."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import cast


def _contains(document: object, keys: tuple[str | int, ...]) -> bool:
    for key in keys:
        if isinstance(key, int):
            if not isinstance(document, list):
                return False
            ####
            items = cast(list[object], document)
            if len(items) < key:
                return False
            ####
            document = items[key - 1]
        else:
            if not isinstance(document, dict):
                return False
            ####
            document = cast(dict[str, object], document).get(key)
            if document is None:
                return False
            ####
        ####
    ####
    return True
####


def setting_location(config: Path, keys: tuple[str | int, ...]) -> str:
    """Find the assignment introducing a key in an already parsed TOML document."""
    if not keys:
        return ""
    ####
    try:
        lines = config.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeError):
        return ""
    ####
    # Only reparse on errors. A complete prefix before a candidate excludes keys
    # inside multiline strings. A complete prefix after it confirms the table.
    last_key = next((key for key in reversed(keys) if isinstance(key, str)), "")
    for index, line in enumerate(lines):
        if last_key not in line or line.lstrip().startswith("#"):
            continue
        ####
        try:
            if _contains(tomllib.loads("\n".join(lines[:index])), keys):
                break
            ####
        except tomllib.TOMLDecodeError:
            continue
        ####
        for end in range(index + 1, len(lines) + 1):
            try:
                document: object = tomllib.loads("\n".join(lines[:end]))
            except tomllib.TOMLDecodeError:
                continue
            ####
            if _contains(document, keys):
                return f":{index + 1}"
            ####
            break
        ####
    ####
    return ""
####
