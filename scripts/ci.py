"""Run the repository's CI checks locally and in GitHub Actions."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence

from scripts._project import PACKAGE_NAME, PROJECT_SLUG, ROOT


def ci_commands(
    python: str = sys.executable,
    *,
    fix: bool = False,
) -> tuple[tuple[str, ...], ...]:
    """Return the ordered, platform-independent commands used by CI."""
    paths = ("src", "scripts", "tests")
    fixes = (
        (
            (python, "-m", "scripts.check_format", "--fix"),
            (python, "-m", "scripts.check_rumdl", "--fix"),
            (python, "-m", "mdrepo", "fix", "."),
        )
        if fix
        else ()
    )
    return (
        *fixes,
        (python, "-m", "compileall", "-q", *paths),
        (python, "-m", "ruff", "check", *paths),
        (python, "-m", "scripts.check_format"),
        (python, "-m", PACKAGE_NAME, *paths),
        (python, "-m", "scripts.check_pyright"),
        (python, "-m", "pytest", "-q", "--cov"),
        (python, "-m", "scripts.check_diff"),
        (python, "-m", "scripts.check_black"),
        (python, "-m", "scripts.check_rumdl"),
        (python, "-m", "mdrepo", "check", "."),
        (python, "-m", "pre_commit", "validate-config"),
        (python, "-m", "pre_commit", "validate-manifest"),
        (python, "-m", "scripts.check_build"),
    )
####


def run_command(command: Sequence[str]) -> int:
    """Run one CI command from the repository root and return its exit code."""
    environment = os.environ.copy()
    source_path = str(ROOT / "src")
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = os.pathsep.join(path for path in (source_path, existing_pythonpath) if path)
    try:
        completed = subprocess.run(command, cwd=ROOT, env=environment, check=False)
    except OSError as error:
        print(f"CI command could not start: {' '.join(command)}: {error}", file=sys.stderr)
        return 1
    ####
    return completed.returncode
####


def main(argv: Sequence[str] = ()) -> int:
    """Run each CI command in order, stopping at the first failure."""
    parser = argparse.ArgumentParser(
        description=("Run the repository's checks in the same order as CI, stopping at the first failure."),
        epilog=(
            f"With --fix, Ruff, {PROJECT_SLUG}, rumdl, "
            "and mdrepo may update files before validation.\n\n"
            "examples:\n"
            "  python -m scripts.ci\n"
            "  python -m scripts.ci --fix"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help=f"allow Ruff, {PROJECT_SLUG}, rumdl, and mdrepo to rewrite files during validation",
    )
    args = parser.parse_args(argv)
    commands = ci_commands(fix=True) if args.fix else ci_commands()
    for command in commands:
        print(f"$ {' '.join(command)}", flush=True)
        return_code = run_command(command)
        if return_code:
            return return_code
        ####
    ####
    return 0
####


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
####
