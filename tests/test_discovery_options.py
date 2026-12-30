"""Exercise --ignore-root, --detect-vcs/--no-detect-vcs, config precedence and --no-ignore conflicts."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from scope_markers import api, cli


def _write_source(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"if ok: run()\n")
    return path
####


def _listed(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return [line for line in capsys.readouterr().out.splitlines() if line]
####


def _install_recording_git(directory: Path, marker: Path) -> None:
    directory.mkdir()
    if os.name == "nt":
        script = directory / "git.bat"
        script.write_text(f'@echo off\r\necho ran>>"{marker}"\r\nexit /b 1\r\n', encoding="utf-8")
        return
    ####
    script = directory / "git"
    script.write_text(f"#!/bin/sh\necho ran >> '{marker}'\nexit 1\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_ignore_root_skips_stray_invalid_git_above_root(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / ".git").write_text("gitdir: missing-git-dir\n", encoding="utf-8")
    project = tmp_path / "project"
    source = _write_source(project / "src" / "example.py")

    assert cli.main(["--fix", str(project)]) == 2
    assert source.read_bytes() == b"if ok: run()\n"
    capsys.readouterr()
    assert cli.main(["--ignore-root", str(project), "--list-files", str(project / "src")]) == 0
    assert _listed(capsys) == [str(project / "src" / "example.py")]
    assert cli.main(["--ignore-root", str(project), "--fix", str(project / "src")]) == 0
    assert source.read_bytes().endswith(b"####\n")
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_ignore_root_does_not_apply_parent_repository_rules(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "master", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("*.py\n", encoding="utf-8")
    project = tmp_path / "project"
    keep = _write_source(project / "keep.py")

    assert api.python_files([project]) == []
    assert api.python_files([project], ignore_root=project) == [keep]
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_ignore_root_at_repository_root_keeps_repo_gitignore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", "-b", "master"], check=True)
    Path(".gitignore").write_text("skip.py\n", encoding="utf-8")
    keep = _write_source(Path("src") / "keep.py")
    _write_source(Path("src") / "skip.py")

    assert api.python_files([Path("src")], ignore_root=Path(".")) == [keep]
####


def test_ignore_root_reads_gitignore_at_root_when_scanning_below(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project).mkdir()
    (project / ".gitignore").write_text("skip.py\n", encoding="utf-8")
    keep = _write_source(project / "src" / "keep.py")
    skipped = _write_source(project / "src" / "skip.py")

    assert api.python_files([project / "src"]) == [keep, skipped]
    assert api.python_files([project / "src"], ignore_root=project) == [keep]
####


def test_scan_directory_outside_ignore_root_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = tmp_path / "project"
    inside = _write_source(project / "inside.py")
    outside = _write_source(tmp_path / "outside" / "outside.py")

    with pytest.raises(SystemExit) as error:
        cli.main(["--ignore-root", str(project), "--fix", str(outside.parent)])
    ####
    assert error.value.code == 2
    assert "outside --ignore-root" in capsys.readouterr().err
    assert inside.read_bytes() == b"if ok: run()\n"
    assert outside.read_bytes() == b"if ok: run()\n"
####


def test_missing_or_file_ignore_root_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = _write_source(tmp_path / "example.py")
    missing = tmp_path / "missing"
    file_root = tmp_path / "not-a-dir"
    file_root.write_text("nope\n", encoding="utf-8")

    with pytest.raises(SystemExit) as missing_error:
        cli.main(["--ignore-root", str(missing), "--fix", str(tmp_path)])
    ####
    assert missing_error.value.code == 2
    assert "does not exist" in capsys.readouterr().err
    with pytest.raises(SystemExit) as file_error:
        cli.main(["--ignore-root", str(file_root), "--fix", str(tmp_path)])
    ####
    assert file_error.value.code == 2
    assert "not a directory" in capsys.readouterr().err
    assert source.read_bytes() == b"if ok: run()\n"
####


def test_relative_and_symlink_ignore_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    keep = _write_source(project / "src" / "keep.py")
    (project / ".gitignore").write_text("skip.py\n", encoding="utf-8")
    _write_source(project / "src" / "skip.py")
    link = tmp_path / "link"
    link.symlink_to(project)
    monkeypatch.chdir(tmp_path)

    assert cli.main(["--ignore-root", "project", "--list-files", "project/src"]) == 0
    assert _listed(capsys) == [str(Path("project/src/keep.py"))]
    assert cli.main(["--ignore-root", "link", "--list-files", str(project / "src")]) == 0
    assert _listed(capsys) == [str(keep)]
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_no_vcs_inside_repository_honours_gitignore_without_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["git", "init", "-q", "-b", "master", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    package = tmp_path / "src"
    keep = _write_source(package / "keep.py")
    ignored = _write_source(package / "ignored.py")
    root_ignored = _write_source(tmp_path / "ignored.py")
    marker = tmp_path / "git-was-run"
    bindir = tmp_path / "bin"
    _install_recording_git(bindir, marker)
    monkeypatch.setenv("PATH", str(bindir))

    assert api.python_files([package], detect_vcs=False) == [ignored, keep]
    assert not marker.exists()
    assert api.python_files([tmp_path], detect_vcs=False) == [keep]
    assert not marker.exists()
    assert root_ignored.exists()
####


def test_no_vcs_still_honours_local_gitignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("skip.py\n", encoding="utf-8")
    keep = _write_source(tmp_path / "keep.py")
    _write_source(tmp_path / "skip.py")

    assert api.python_files([tmp_path], detect_vcs=False) == [keep]
    assert api.python_files([tmp_path], respect_ignores=False) == sorted([keep, tmp_path / "skip.py"])
####


def test_config_and_cli_discovery_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    nested = project / "pkg"
    keep = _write_source(nested / "keep.py")
    skipped = _write_source(nested / "skip.py")
    (project / ".gitignore").write_text("skip.py\n", encoding="utf-8")
    config = project / "scope-markers.toml"
    config.write_text('ignore-root = "."\ndetect-vcs = false\n', encoding="utf-8")
    monkeypatch.chdir(nested)

    assert cli.main(["--list-files", "."]) == 0
    assert _listed(capsys) == [str(keep.relative_to(nested))]
    assert cli.main(["--show-settings", str(keep)]) == 0
    settings = capsys.readouterr().out
    assert "detect-vcs = false" in settings
    assert "ignore-root =" in settings
    assert cli.main(["--detect-vcs", "--ignore-root", str(nested), "--list-files", "."]) == 0
    listed = _listed(capsys)
    assert str(keep.relative_to(nested)) in listed
    assert str(skipped.relative_to(nested)) in listed
####


@pytest.mark.parametrize(
    "options",
    [
        ["--no-ignore", "--ignore-root", "."],
        ["--no-ignore", "--no-detect-vcs"],
        ["--no-ignore", "--detect-vcs"],
    ],
)
def test_no_ignore_rejects_new_discovery_options(
    options: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    source = _write_source(tmp_path / "example.py")
    with pytest.raises(SystemExit) as error:
        cli.main([*options, "--fix", "."])
    ####
    assert error.value.code == 2
    assert source.read_bytes() == b"if ok: run()\n"
####


def test_no_ignore_still_skips_gitignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("*.py\n", encoding="utf-8")
    source = _write_source(tmp_path / "example.py")
    assert api.python_files([tmp_path]) == []
    assert api.python_files([tmp_path], respect_ignores=False) == [source]
    assert cli.main(["--no-ignore", "--fix", str(tmp_path)]) == 0
    assert source.read_bytes().endswith(b"####\n")
####


def test_invalid_discovery_config_fails_closed_for_strip_and_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    inside = _write_source(project / "inside.py")
    outside = _write_source(tmp_path / "outside.py")
    (project / "scope-markers.toml").write_text('ignore-root = "."\ndetect-vcs = "false"\n', encoding="utf-8")

    assert cli.main(["--strip", "--fix", str(project)]) == 2
    assert "detect-vcs must be true or false" in capsys.readouterr().err
    assert inside.read_bytes() == b"if ok: run()\n"
    assert outside.read_bytes() == b"if ok: run()\n"
    assert cli.main(["--list-files", str(project)]) == 2
    listed = capsys.readouterr()
    assert listed.out.splitlines() == []
    assert "detect-vcs must be true or false" in listed.err
####


def test_api_rejects_discovery_controls_when_ignores_are_disabled(tmp_path: Path) -> None:
    source = _write_source(tmp_path / "example.py")
    result = api.discover_python_files([tmp_path], respect_ignores=False, detect_vcs=False)
    assert result.files == []
    assert result.errors == ["ignore_root and detect_vcs require respect_ignores=True"]
    assert source.read_bytes() == b"if ok: run()\n"
####


def test_configured_relative_ignore_root_uses_config_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    keep = _write_source(project / "src" / "keep.py")
    (project / ".gitignore").write_text("skip.py\n", encoding="utf-8")
    _write_source(project / "src" / "skip.py")
    (project / "scope-markers.toml").write_text('ignore-root = "."\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert cli.main(["--list-files", str(project / "src")]) == 0
    assert _listed(capsys) == [str(keep)]
####
