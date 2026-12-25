"""Run strict Pyright against the repository's configured source trees."""

from __future__ import annotations

import subprocess
import sys

from scripts._project import ROOT


def main() -> int:
    """Run Pyright with the interpreter that owns the development tools."""
    return subprocess.run(
        [sys.executable, "-m", "pyright", "--pythonpath", sys.executable],
        cwd=ROOT,
        check=False,
    ).returncode
####


if __name__ == "__main__":
    raise SystemExit(main())
####
