"""Run rumdl using the tool installed beside the active Python interpreter."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from scripts._project import ROOT


def _rumdl_command() -> str:
    """Find rumdl in the active environment, including Windows Scripts."""
    sibling = Path(sys.prefix) / ("Scripts/rumdl.exe" if sys.platform == "win32" else "bin/rumdl")
    if sibling.is_file():
        return str(sibling)
    ####
    executable = shutil.which("rumdl")
    if executable is not None:
        return executable
    ####
    raise FileNotFoundError(
        'rumdl is not installed; install the development dependencies with `python -m pip install -e ".[dev]"`'
    )
####


def main(argv: Sequence[str] = ()) -> int:
    """Check the repository Markdown, optionally applying rumdl fixes."""
    parser = argparse.ArgumentParser(
        description="Check README.md and CHANGELOG.md with rumdl.",
        epilog=(
            "By default the check is read-only. Use --fix to let rumdl rewrite Markdown files with its safe fixes."
        ),
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="apply rumdl's automatic fixes before checking",
    )
    args = parser.parse_args(argv)
    command = [_rumdl_command(), "check"]
    if args.fix:
        command.append("--fix")
    ####
    command.append(".")
    return subprocess.run(command, cwd=ROOT, check=False).returncode
####


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
####
