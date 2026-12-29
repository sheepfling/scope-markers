from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from scripts import check_black, check_diff, check_format, check_rumdl, ci


def test_ci_command_list_is_explicit_and_uses_the_requested_python() -> None:
    assert ci.ci_commands("python311") == (
        ("python311", "-m", "compileall", "-q", "src", "scripts", "tests"),
        ("python311", "-m", "ruff", "check", "src", "scripts", "tests"),
        ("python311", "-m", "scripts.check_format"),
        ("python311", "-m", "scope_markers", "src", "scripts", "tests"),
        ("python311", "-m", "scripts.check_pyright"),
        ("python311", "-m", "pytest", "-q", "--cov"),
        ("python311", "-m", "scripts.check_diff"),
        ("python311", "-m", "scripts.check_black"),
        ("python311", "-m", "scripts.check_rumdl"),
        ("python311", "-m", "mdrepo", "check", "."),
        ("python311", "-m", "pre_commit", "validate-config"),
        ("python311", "-m", "pre_commit", "validate-manifest"),
        ("python311", "-m", "scripts.check_build"),
    )
####


def test_check_diff_main_calls_the_bare_cr_check_without_git_argument(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep the standalone bare-CR check's signature aligned with main."""
    called = False

    def find_git(_command: str) -> str:
        return "git"
    ####

    def no_failure(*_args: object, **_kwargs: object) -> None:
        return None
    ####

    def check_bare_cr() -> None:
        nonlocal called
        called = True
    ####

    monkeypatch.setattr(check_diff.shutil, "which", find_git)
    monkeypatch.setattr(check_diff, "_run_diff_case", no_failure)
    monkeypatch.setattr(check_diff, "_check_subdirectory_path", no_failure)
    monkeypatch.setattr(check_diff, "_check_multiple_file_output", no_failure)
    monkeypatch.setattr(check_diff, "_check_autocrlf_modes", no_failure)
    monkeypatch.setattr(check_diff, "_check_bare_cr", check_bare_cr)
    monkeypatch.setattr(check_diff, "_check_newline_filename", no_failure)

    assert check_diff.main() == 0
    assert called
####


def test_ci_fix_mode_adds_safe_formatter_fix_flags() -> None:
    assert ci.ci_commands("python311", fix=True) == (
        ("python311", "-m", "scripts.check_format", "--fix"),
        ("python311", "-m", "scripts.check_rumdl", "--fix"),
        ("python311", "-m", "mdrepo", "fix", "."),
        *ci.ci_commands("python311"),
    )
####


def test_ci_main_runs_all_commands_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    commands = (("first",), ("second",), ("third",))
    called: list[tuple[str, ...]] = []

    def fake_ci_commands() -> tuple[tuple[str, ...], ...]:
        return commands
    ####

    def record_command(command: tuple[str, ...]) -> int:
        called.append(command)
        return 0
    ####

    monkeypatch.setattr(ci, "ci_commands", fake_ci_commands)
    monkeypatch.setattr(ci, "run_command", record_command)

    assert ci.main() == 0
    assert called == list(commands)
####


def test_ci_main_forwards_fix_option(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[bool] = []

    def fake_ci_commands(*, fix: bool = False) -> tuple[tuple[str, ...], ...]:
        received.append(fix)
        return ()
    ####

    def successful_command(_command: tuple[str, ...]) -> int:
        return 0
    ####

    monkeypatch.setattr(
        ci,
        "ci_commands",
        fake_ci_commands,
    )
    monkeypatch.setattr(ci, "run_command", successful_command)

    assert ci.main(["--fix"]) == 0
    assert received == [True]
####


def test_ci_help_explains_validation_modes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exception:
        ci.main(["--help"])
    ####

    output = capsys.readouterr().out
    assert exception.value.code == 0
    assert "same order as CI" in output
    assert "Ruff, scope-markers, rumdl, and mdrepo" in output
    assert "python -m scripts.ci --fix" in output
####


def test_rumdl_help_explains_check_and_fix_modes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        check_rumdl.main(["--help"])
    ####

    output = capsys.readouterr().out
    assert exception.value.code == 0
    assert "README.md and CHANGELOG.md" in output
    assert "--fix" in output
    assert "read-only" in output
####


def test_ci_run_command_reports_startup_errors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_to_start(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("command not found")
    ####

    monkeypatch.setattr(ci.subprocess, "run", fail_to_start)

    assert ci.run_command(("missing-command",)) == 1
    assert "CI command could not start: missing-command" in capsys.readouterr().err
####


def test_ci_main_stops_and_returns_the_first_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    commands = (("first",), ("second",), ("third",))
    called: list[tuple[str, ...]] = []

    def run(command: tuple[str, ...]) -> int:
        called.append(command)
        return 7 if command == commands[1] else 0
    ####

    monkeypatch.setattr(ci, "ci_commands", lambda: commands)
    monkeypatch.setattr(ci, "run_command", run)

    assert ci.main() == 7
    assert called == [commands[0], commands[1]]
####


def test_ruff_configuration_allows_markers_and_catches_undefined_names(
    tmp_path: Path,
) -> None:
    source = (
        '"""Exercise the lint configuration."""\n'
        "def first(values: list[int]) -> list[int]:\n"
        '    """Return a slice."""\n'
        "    return values[1 : 2]\n"
        "####\n"
        "def second() -> None:\n"
        '    """Do nothing."""\n'
        "    pass\n"
    )
    path = tmp_path / "marked.py"
    path.write_text(source, encoding="utf-8")
    project_root = Path(__file__).resolve().parents[1]
    command = [
        sys.executable,
        "-m",
        "ruff",
        "check",
        "--config",
        str(project_root / "pyproject.toml"),
        str(path),
    ]
    configured = subprocess.run(command, capture_output=True, text=True, check=False)
    assert configured.returncode == 0, configured.stdout + configured.stderr

    path.write_text(source.replace("return values[1 : 2]", "return missing"), encoding="utf-8")
    invalid = subprocess.run(command, capture_output=True, text=True, check=False)
    assert invalid.returncode != 0
    assert "F821" in invalid.stdout + invalid.stderr
####


def test_black_source_copy_skips_non_regular_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mkfifo = cast(Callable[[str], None] | None, getattr(os, "mkfifo", None))
    if mkfifo is None:
        pytest.skip("FIFO creation is unavailable")
    ####

    source_root = tmp_path / "source"
    source_root.mkdir()
    fifo = source_root / "pipe.py"
    try:
        mkfifo(os.fspath(fifo))
    except (OSError, NotImplementedError):
        pytest.skip("FIFO creation is not permitted")
    ####

    destination = tmp_path / "destination"
    monkeypatch.setattr(check_black, "ROOT", tmp_path)
    monkeypatch.setattr(check_black, "PYTHON_ROOTS", (source_root,))
    check_black._copy_unmarked_sources(destination)  # pyright: ignore[reportPrivateUsage]

    assert not (destination / "source" / "pipe.py").exists()
####


def test_black_marker_removal_preserves_unicode_line_separators() -> None:
    source = 'value = """first\u2028second\n"""\ndef example() -> None:\n    pass\n####\n'

    cleaned = check_black._without_standalone_markers(  # pyright: ignore[reportPrivateUsage]
        source
    )

    assert cleaned == source.removesuffix("####\n")
    compile(cleaned, "unicode-separator.py", "exec")
####


def test_format_check_preserves_literal_markers_and_is_repeatable(tmp_path: Path) -> None:
    path = tmp_path / "example.py"
    source = 'def example( ):\n    return "####"\n####\n'
    normalized = check_format.normalize(path, source)
    assert normalized == 'def example():\n    return "####"\n####\n'
    assert check_format.normalize(path, normalized) == normalized
    assert not path.exists()
####


@pytest.mark.parametrize("fix_lint", [False, True])
@pytest.mark.parametrize("body", ["import os\nif True:\n    pass\n####\n", "if (\n"])
def test_repository_formatter_skips_opted_out_files(tmp_path: Path, fix_lint: bool, body: str) -> None:
    source = "\n  # Scope-Markers: OFF  \n" + body
    assert check_format.normalize(tmp_path / "off.py", source, fix_lint=fix_lint) == source
####


def test_repository_formatter_fixes_lint_before_inserting_markers(tmp_path: Path) -> None:
    source = 'import os\n\ndef example( ):\n    return "####"\n####\n'
    assert check_format.normalize(tmp_path / "example.py", source, fix_lint=True) == (
        'def example():\n    return "####"\n####\n'
    )
####
