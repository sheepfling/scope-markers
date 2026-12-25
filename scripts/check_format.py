"""Check the repository's strip, Ruff format and marker insertion sequence."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from scope_markers._source import physical_lines, write_atomic
from scope_markers._syntax import has_file_scope_opt_out
from scope_markers.api import format_source, strip_markers
from scripts._project import ROOT


def _ruff(path: Path, source: str, *command: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "ruff", *command, "--stdin-filename", str(path), "-"],
        cwd=ROOT,
        input=source,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"{path}: {result.stderr}")
    ####
    return result.stdout
####


def normalize(path: Path, source: str, *, fix_lint: bool = False) -> str:
    """Leave opted-out files untouched and normalize the rest in memory."""
    if has_file_scope_opt_out(physical_lines(source)):
        return source
    ####
    clean = strip_markers(source)
    if fix_lint:
        clean = _ruff(path, clean, "check", "--fix-only")
    ####
    return format_source(_ruff(path, clean, "format"), filename=str(path))
####


def main() -> int:
    """Check repository Python files or apply the complete formatting sequence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fix", action="store_true", help="apply safe Ruff fixes and write normalized files")
    args = parser.parse_args()
    changes: dict[Path, str] = {}
    for directory in ("src", "scripts", "tests"):
        for path in sorted((ROOT / directory).rglob("*.py")):
            if path.is_symlink() or not path.is_file():
                continue
            ####
            source = path.read_text(encoding="utf-8")
            normalized = normalize(path, source, fix_lint=args.fix)
            if normalized != source:
                changes[path] = normalized
            ####
        ####
    ####
    for path, contents in changes.items():
        print(f"{'Reformatted' if args.fix else 'Would reformat'} {path.relative_to(ROOT)}")
        if args.fix:
            write_atomic(path, contents.replace("\n", os.linesep).encode("utf-8"))
        ####
    ####
    return int(bool(changes) and not args.fix)
####


if __name__ == "__main__":
    raise SystemExit(main())
####
