"""Exercise common terminal, editor and automation workflows."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scope_markers import cli


def _pipe(*args: str, source: bytes = b"if ok: run()\n") -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "scope_markers", *args], input=source, capture_output=True, check=False
    )
####


@pytest.mark.parametrize(
    "options",
    [
        ["--fi"],
        ["--diff", "--show-settings", "x.py"],
        ["--list-selectors", "--fix"],
        ["--list-selectors", "--explain", "x.py"],
        ["--explain", "x.py", "other.py"],
        ["--show-settings", "x.py", "other.py"],
        ["--list-files", "--strip"],
        ["--list-files", "--fix"],
        ["--strip", "--config", "missing.toml"],
        ["--check", "--fix"],
        ["--statistics", "--quiet"],
        ["--diff", "--output-format", "json"],
        ["--output-format", "json", "-"],
        ["--stdin-filename", "x.py"],
        ["-", "x.py"],
        ["--no-ignore", "-"],
        ["--stdin-filename", "x.md", "-"],
        ["--list-files", "-"],
        ["--list-selectors", "--preset", "all"],
    ],
)
def test_invalid_modes_never_write(options: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path("x.py")
    original = b"if True: pass\n"
    path.write_bytes(original)
    with pytest.raises(SystemExit) as error:
        cli.main(options)
    ####
    assert error.value.code == 2
    assert path.read_bytes() == original
####


def test_interleaved_paths_and_option_terminator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ("a.py", "b.py"):
        Path(name).write_bytes(b"if ok: run()\n")
    ####
    assert cli.main(["--", "--fix"]) == 2
    assert Path("a.py").read_bytes() == b"if ok: run()\n"
    capsys.readouterr()
    assert cli.main(["a.py", "--diff", "b.py", "--statistics"]) == 1
    output = capsys.readouterr()
    assert output.out.count("+####") == 2
    assert "discovered=2 processed=2 changed=2 clean=0 errors=0" in output.err
    assert "discovered" not in output.out
####


def test_fix_preflights_missing_roots(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "a.py"
    path.write_bytes(b"if ok: run()\n")
    assert cli.main(["--fix", str(path), str(tmp_path / "missing.py")]) == 2
    assert path.read_bytes() == b"if ok: run()\n"
    assert "does not exist" in capsys.readouterr().err
####


def test_fix_fail_fast_stops_at_processing_error(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_bytes(b"if :\n")
    later = tmp_path / "b.py"
    later.write_bytes(b"if ok: run()\n")
    assert cli.main(["--fix", "--fail-fast", str(tmp_path)]) == 2
    assert later.read_bytes() == b"if ok: run()\n"
####


def test_empty_and_list_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--check", str(tmp_path)]) == 0
    output = capsys.readouterr()
    assert not output.out and "no matching files" in output.err
    path = tmp_path / "broken.py"
    path.write_bytes(b"if :\n")
    (tmp_path / "hidden.py").touch()
    (tmp_path / "scope-markers.toml").write_bytes(b"invalid = [")
    assert cli.main(["--list-files", "--exclude", "hidden.py", str(tmp_path)]) == 2
    listed = capsys.readouterr()
    assert listed.out.splitlines() == []
    assert "scope-markers.toml" in listed.err
    (tmp_path / "scope-markers.toml").unlink()
    assert cli.main(["--list-files", "--exclude", "hidden.py", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [str(path)]
    assert cli.main(["--list-files", "--output-format", "json", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == [{"path": str(path), "status": "listed"}]
####


def test_json_check_fix_and_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = tmp_path / "a.py"
    a.write_bytes(b"if ok: run()\n")
    b = tmp_path / "b.py"
    b.write_bytes(b"pass\n")
    args = ["--output-format", "json", str(tmp_path)]
    assert cli.main(["--check", "--fail-fast", *args]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["exit_code"] == 1
    assert data["files"] == [{"path": str(a), "status": "changed"}, {"path": str(b), "status": "unprocessed"}]
    assert cli.main(["--fix", *args]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["statistics"] == {"discovered": 2, "processed": 2, "changed": 1, "clean": 1, "errors": 0}
    assert data["files"][0]["status"] == "fixed"
    assert cli.main(["--select", "wrong", *args]) == 2
    data = json.loads(capsys.readouterr().out)
    assert len(data["errors"]) == 1 and "unknown selector" in data["errors"][0]
    b.write_bytes(b"if :\n")
    assert cli.main(args) == 2
    output = capsys.readouterr()
    assert not output.err
    assert json.loads(output.out)["files"][1]["status"] == "error"
####


def test_stdin_preserves_bytes_and_never_writes_filename(tmp_path: Path) -> None:
    path = tmp_path / "on_disk.py"
    path.write_bytes(b"untouched")
    source = b"# coding: latin-1\r\nif ok: print('caf\xe9')\r\n"
    result = _pipe("--fix", "--stdin-filename", str(path), "-", source=source)
    assert result.returncode == 0 and not result.stderr
    assert result.stdout == source + b"####\r\n"
    assert path.read_bytes() == b"untouched"
    assert _pipe("--strip", "-", source=result.stdout).stdout == source
    assert _pipe("-", source=b"pass\n").stdout == b"pass\n"
####


def test_stdin_editor_policy_and_patch(tmp_path: Path) -> None:
    config = tmp_path / "scope-markers.toml"
    config.write_bytes(b'[[per-file]]\npatterns=["buffer.py"]\npreset="none"\n')
    args = ["--stdin-filename", str(tmp_path / "buffer.py"), "-"]
    assert _pipe("--check", *args).returncode == 0
    result = _pipe("--check", "--isolated", "--output-format", "json", *args)
    assert result.returncode == 1
    assert json.loads(result.stdout)["statistics"]["changed"] == 1
    result = _pipe("--diff", "--isolated", *args)
    assert result.returncode == 1 and b"buffer.py" in result.stdout and b"+####" in result.stdout
    assert not (tmp_path / "buffer.py").exists()
    result = _pipe("--markdown", "-", source=b"```python\nif ok: run()\n```\n")
    assert result.stdout == b"```python\nif ok: run()\n####\n```\n"
    result = _pipe("-", source=b"if :\n")
    assert result.returncode == 2 and not result.stdout and b"stdin.py:1:" in result.stderr
####


def test_reports_explain_config_rules_and_opt_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = tmp_path / "scope-markers.toml"
    config.write_bytes(b'[rules."statement.if"]\nrequire=["has-else"]\n[[per-file]]\npatterns=["x.py"]\nmin-depth=2\n')
    source = tmp_path / "x.py"
    source.write_bytes(b"# scope-markers: off\nif :\n")
    assert cli.main(["--explain", str(source)]) == 0
    assert "scope-markers: off" in capsys.readouterr().out
    assert cli.main(["--show-settings", str(source)]) == 0
    text = capsys.readouterr().out
    assert str(config) in text and "rule statement.if" in text and "has-else" in text
    args = ["--output-format", "json"]
    assert cli.main([*args, "--show-settings", str(source)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["config"] == str(config)
    assert data["overrides"] == [{"index": 1, "patterns": ["x.py"], "settings": {"min-depth": 2}}]
    assert data["min_depth"] == 2
    assert data["rules"]["statement.if"]["require"] == ["has-else"]
    assert cli.main([*args, "--explain", str(source)]) == 0
    assert json.loads(capsys.readouterr().out)["opted_out"]
    assert cli.main([*args, "--list-selectors"]) == 0
    assert "statement.if" in json.loads(capsys.readouterr().out)["selectors"]
####


@pytest.mark.parametrize(
    ("contents", "line", "key"),
    [
        ("# min-depth = 1\nmin-depth=-1", 2, "min-depth"),
        ('select = [\n "wrong",\n]', 1, "select"),
        ("bad-key = true", 1, "bad-key"),
        ('[rules."statement.if"]\nrequire = ["wrong"]', 2, "rules.statement.if.require"),
        (
            '[[per-file]]\npatterns=["*.py"]\nmin-depth=1\n[[per-file]]\npatterns=["*.py"]\nmin-depth=-1',
            6,
            "per-file.2.min-depth",
        ),
    ],
)
def test_policy_diagnostic_points_to_setting(
    contents: str, line: int, key: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "pyproject.toml"
    config.write_text(
        "[tool.scope-markers]\n"
        + contents.replace("[rules.", "[tool.scope-markers.rules.").replace(
            "[[per-file]]", "[[tool.scope-markers.per-file]]"
        ),
        encoding="utf-8",
    )
    for name in ("a.py", "b.py"):
        (tmp_path / name).touch()
    ####
    assert cli.main([str(tmp_path)]) == 2
    error = capsys.readouterr().err
    assert error.count(f"{config}:{line + 1}: tool.scope-markers.{key}") == 1
####


def test_selector_suggestions_use_the_closest_name(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--select", "statemnt.if", str(tmp_path)]) == 2
    assert 'did you mean "statement.if"?' in capsys.readouterr().err
    assert cli.main(["--select", "nonsense", str(tmp_path)]) == 2
    assert "did you mean" not in capsys.readouterr().err
####
