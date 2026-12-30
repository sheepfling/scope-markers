from __future__ import annotations

import os
import subprocess
import sys
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from scope_markers import _paths, api, cli

# Literal ``####`` values intentionally verify the formatter's defining output.
scope_markers = api


@pytest.mark.parametrize("option", ("--select", "--extend-select", "--ignore"))
@pytest.mark.parametrize("selector", ("", ",", "statement.if,", ",statement.if"))
def test_cli_rejects_empty_selector_components(
    option: str, selector: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "example.py"
    source.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main([option, selector, "--quiet", str(source)]) == 2
    assert "selector names must not be empty" in capsys.readouterr().err
####


@pytest.mark.parametrize("option", ("--include", "--exclude"))
def test_cli_rejects_empty_discovery_patterns(option: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main([option, "", str(tmp_path)])
    ####

    assert error.value.code == 2
    assert "must not be empty" in capsys.readouterr().err
####


@pytest.mark.parametrize(
    ("arguments", "message"),
    (
        (("--preset", "unknown"), "unknown preset"),
        (("--select", "statement.unknown"), "unknown selector"),
    ),
)
def test_cli_validates_policy_options_without_python_files(
    arguments: tuple[str, str], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    assert cli.main([*arguments, "--quiet", str(empty)]) == 2
    assert message in capsys.readouterr().err
####


def test_cli_validates_invalid_config_without_python_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    config = tmp_path / "scope-markers.toml"
    config.write_text('select = ["statement.unknown"]\n', encoding="utf-8")

    assert cli.main(["--config", str(config), "--quiet", str(empty)]) == 2
    assert "unknown selector" in capsys.readouterr().err
####


def test_cli_preflights_nested_policies_before_rewriting_any_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    valid = tmp_path / "valid.py"
    nested = tmp_path / "nested"
    nested.mkdir()
    invalid = nested / "invalid.py"
    valid_source = "def valid():\n    pass\n"
    invalid_source = "def invalid():\n    pass\n"
    valid.write_text(valid_source, encoding="utf-8")
    invalid.write_text(invalid_source, encoding="utf-8")
    (nested / "scope-markers.toml").write_text('select = ["statement.unknown"]\n', encoding="utf-8")

    assert cli.main(["--fix", "--quiet", str(tmp_path)]) == 2
    assert valid.read_text(encoding="utf-8") == valid_source
    assert invalid.read_text(encoding="utf-8") == invalid_source
    assert "unknown selector" in capsys.readouterr().err
####


def test_cli_entry_point_is_registered_and_module_is_usable() -> None:
    registered = {entry.name: entry.value for entry in entry_points(group="console_scripts")}
    assert registered["scope-markers"] == "scope_markers.cli:main"

    project_root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        path for path in (str(project_root / "src"), environment.get("PYTHONPATH")) if path
    )
    completed = subprocess.run(
        [sys.executable, "-m", "scope_markers", "--version"],
        cwd=project_root,
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert completed.returncode == 0
    assert completed.stdout.strip() == f"scope-markers {scope_markers.__version__}"
####


def test_check_fix_and_diff_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main([str(path)]) == 1
    assert "needs markers:" in capsys.readouterr().out
    assert cli.main(["--diff", str(path)]) == 1
    diff_output = capsys.readouterr().out
    assert "@@" in diff_output
    assert "+####" in diff_output
    assert cli.main(["--fix", "--quiet", str(path)]) == 0
    assert cli.main(["--quiet", str(path)]) == 0
####


def test_cli_strip_supports_check_diff_and_fix(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "example.py"
    path.write_text("if enabled:\n    pass\n####\n", encoding="utf-8")

    assert cli.main(["--strip", str(path)]) == 1
    assert f"markers to strip: {path}" in capsys.readouterr().out

    assert cli.main(["--strip", "--diff", str(path)]) == 1
    assert "-####" in capsys.readouterr().out

    assert cli.main(["--strip", "--fix", "--quiet", str(path)]) == 0
    assert path.read_text(encoding="utf-8") == "if enabled:\n    pass\n"
    assert cli.main(["--strip", "--quiet", str(path)]) == 0
####


def test_cli_strip_accepts_invalid_python_and_stub_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    invalid = tmp_path / "invalid.py"
    invalid.write_text("not valid Python\n####\n", encoding="utf-8")
    assert cli.main(["--strip", "--fix", "--quiet", str(invalid)]) == 0
    assert invalid.read_text(encoding="utf-8") == "not valid Python\n"

    stub = tmp_path / "interfaces.pyi"
    stub.write_text("def example() -> None: ...\n####\n", encoding="utf-8")
    assert cli.main(["--strip", "--mark-stubs", "--fix", "--quiet", str(stub)]) == 0
    assert stub.read_text(encoding="utf-8") == "def example() -> None: ...\n"
    assert capsys.readouterr().out == ""
####


def test_cli_strip_ignores_invalid_policy_configuration(tmp_path: Path) -> None:
    path = tmp_path / "invalid.py"
    path.write_text("not valid Python: ####\n####\n", encoding="utf-8")
    (tmp_path / "scope-markers.toml").write_text('select = ["statement.not-a-selector"]\n', encoding="utf-8")

    assert cli.main(["--strip", "--fix", "--quiet", str(path)]) == 0
    assert path.read_text(encoding="utf-8") == "not valid Python: ####\n"
####


def test_cli_strip_diff_rejects_changed_bare_cr_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "bare-cr.py"
    path.write_bytes(b"value = 1\r####\r")

    assert cli.main(["--strip", "--diff", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "bare-CR line endings" in captured.err
####


def test_cli_rejects_indent_normalization_while_stripping(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--strip", "--indent-width", "2"])
    ####

    assert exception.value.code == 2
    assert "--indent-width cannot be used with --strip" in capsys.readouterr().err
####


def test_cli_fix_reports_fixed_files_unless_quiet(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main(["--fix", str(path)]) == 0
    assert f"fixed: {path}" in capsys.readouterr().out

    path.write_text("def example():\n    pass\n", encoding="utf-8")
    assert cli.main(["--fix", "--quiet", str(path)]) == 0
    assert capsys.readouterr().out == ""
####


def test_cli_defaults_to_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "example.py").write_text("def example():\n    pass\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert cli.main([]) == 1
    assert "needs markers: example.py" in capsys.readouterr().out
####


def test_cli_version_option_exits_with_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--version"])
    ####

    assert exception.value.code == 0
    assert capsys.readouterr().out.strip() == f"scope-markers {scope_markers.__version__}"
####


def test_cli_help_option_lists_supported_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--help"])
    ####

    output = capsys.readouterr().out
    assert exception.value.code == 0
    for option in (
        "--fix",
        "--diff",
        "--strip",
        "--mark-stubs",
        "--indent-width",
        "--quiet",
        "--verbose",
        "--fail-fast",
        "--no-default-excludes",
        "--include",
        "--exclude",
        "--ignore-root",
        "--detect-vcs",
        "--no-detect-vcs",
        "--no-ignore",
        "--version",
    ):
        assert option in output
    ####
    assert "default mode checks files without changing them" in output
    assert "file or directory to inspect" in output
    assert "examples:" in output
####


def test_cli_rejects_conflicting_fix_and_diff_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--fix", "--diff"])
    ####

    assert exception.value.code == 2
    assert "argument --diff: not allowed with argument --fix" in capsys.readouterr().err
####


def test_cli_rejects_unknown_arguments_with_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--not-a-real-option"])
    ####

    assert exception.value.code == 2
    assert "unrecognized arguments: --not-a-real-option" in capsys.readouterr().err
####


def test_cli_rejects_options_missing_values(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--include"])
    ####

    assert exception.value.code == 2
    assert "argument --include: expected one argument" in capsys.readouterr().err
####


def test_cli_rejects_non_positive_indent_width(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exception:
        cli.main(["--indent-width", "0"])
    ####

    assert exception.value.code == 2
    assert "argument --indent-width: must be a positive integer" in capsys.readouterr().err
####


def test_cli_verbose_reports_status_without_polluting_diff(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main(["--diff", "--verbose", str(path)]) == 1
    captured = capsys.readouterr()

    assert "+####" in captured.out
    assert f"needs markers: {path}" in captured.err

    assert cli.main(["--fix", "--verbose", str(path)]) == 0
    assert f"fixed: {path}" in capsys.readouterr().out
####


def test_display_path_escapes_output_control_characters() -> None:
    path = Path("line\nbreak" + chr(9) + "\u202ename.py")

    assert _paths.display_path(path) == r"line\nbreak\t\u202ename.py"
####


def test_cli_fail_fast_fix_completes_successful_changes(tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    for path in (first, second):
        path.write_text("def example():\n    pass\n", encoding="utf-8")
    ####

    assert cli.main(["--fail-fast", "--fix", "--quiet", str(tmp_path)]) == 0
    assert first.read_text(encoding="utf-8").endswith("####\n")
    assert second.read_text(encoding="utf-8").endswith("####\n")
####


def test_cli_fail_fast_check_reports_only_the_first_change(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    for path in (first, second):
        path.write_text("def example():\n    pass\n", encoding="utf-8")
    ####

    assert cli.main(["--fail-fast", "--verbose", str(tmp_path)]) == 1
    output = capsys.readouterr().out

    assert f"needs markers: {first}" in output
    assert f"needs markers: {second}" not in output
####


def test_cli_fail_fast_stops_after_the_first_processing_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    broken = tmp_path / "a_broken.py"
    valid = tmp_path / "b_valid.py"
    broken.write_text("def broken(:\n", encoding="utf-8")
    valid.write_text("def valid():\n    pass\n", encoding="utf-8")

    assert cli.main(["--fail-fast", "--verbose", str(tmp_path)]) == 2
    captured = capsys.readouterr()

    assert str(broken) in captured.err
    assert str(valid) not in captured.out
####


def test_cli_fail_fast_reports_discovery_errors_before_fixing_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "missing.py"
    valid = tmp_path / "valid.py"
    original = "def valid():\n    pass\n"
    valid.write_text(original, encoding="utf-8")

    assert cli.main(["--fail-fast", "--fix", str(missing), str(valid)]) == 2

    assert valid.read_text(encoding="utf-8") == original
    assert str(missing) in capsys.readouterr().err
####


def test_cli_fix_summary_reports_actual_changes_and_idempotency(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main(["--fix", str(path)]) == 0
    first_output = capsys.readouterr().out
    assert "scope markers fixed (1 file)" in first_output

    assert cli.main(["--fix", str(path)]) == 0
    second_output = capsys.readouterr().out
    assert "scope markers already clean (1 file)" in second_output
####


def test_cli_reports_missing_path_as_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "missing"

    assert cli.main([str(missing)]) == 2
    assert "path does not exist" in capsys.readouterr().err
####


def test_syntax_error_reports_line_and_column(tmp_path: Path) -> None:
    path = tmp_path / "broken.py"
    path.write_text("def broken(:\n", encoding="utf-8")

    changed, error = scope_markers.process_file(path, fix=False)

    assert changed is False
    assert error is not None
    assert f"{path}:" in error
####


def test_formatter_is_idempotent_on_its_own_source() -> None:
    path = Path(scope_markers.__file__).resolve()
    source = path.read_text(encoding="utf-8")

    assert scope_markers.format_source(source, filename=str(path)) == source
####


def test_script_runs_as_a_standalone_cli(tmp_path: Path) -> None:
    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, "-m", "scope_markers", "--fix", "--quiet", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0
    assert path.read_text(encoding="utf-8").endswith("####\n")
####


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("--indent-width", "wide", "positive integer"),
        ("--min-depth", "deep", "non-negative integer"),
        ("--min-depth", "-1", "non-negative integer"),
    ],
)
def test_invalid_numeric_options(option: str, value: str, message: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main([option, value])
    ####
    assert error.value.code == 2
    assert message in capsys.readouterr().err
####


def test_explain_empty_and_invalid_source(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "empty.py"
    path.write_text("pass\n", encoding="utf-8")
    assert cli.main(["--explain", str(path)]) == 0
    assert "no boundary candidates" in capsys.readouterr().out
    path.write_text("if :\n", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        cli.main(["--explain", str(path)])
    ####
    assert error.value.code == 2
    assert "empty.py:1:" in capsys.readouterr().err
####
