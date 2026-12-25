"""Canonical project identifiers shared by repository maintenance scripts."""

from __future__ import annotations

from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parent.parent

PROJECT_SLUG: Final = "scope-markers"
PACKAGE_NAME: Final = "scope_markers"


def temporary_prefix(area: str) -> str:
    """Return the standard prefix for one script's temporary directories."""
    return f"{PROJECT_SLUG}-{area}-"
####
