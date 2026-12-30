"""Exercise discovery with local ignore rules, real Git membership and conflicting workspace markers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from scope_markers import api, cli
from scope_markers._paths import quote_shell_path


def test_local_ignore_rules_and_exclusions_are_independent(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("*.py\n*.bzl\n", encoding="utf-8")
    package = tmp_path / "pkg"
    package.mkdir()
    (package / ".gitignore").write_text("!keep.py\n", encoding="utf-8")
    keep = package / "keep.py"
    ignored = package / "skip.py"
    extra = package / "extra.bzl"
    built = tmp_path / "build" / "generated.py"
    built.parent.mkdir()
    for path in (keep, ignored, extra, built):
        path.touch()
    ####

    assert api.discover_python_files([tmp_path], include_patterns=["*.bzl"]) == api.DiscoveryResult([keep], [])
    assert api.python_files([tmp_path], use_default_excludes=False) == [keep]
    assert api.python_files([tmp_path], respect_ignores=False, exclude_patterns=["keep.py"]) == [ignored]
    assert api.python_files([tmp_path], respect_ignores=False, use_default_excludes=False) == sorted(
        [built, keep, ignored]
    )
    assert api.python_files([tmp_path, ignored], exclude_patterns=["pkg"]) == [ignored]
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for index membership")
def test_git_membership_in_ignored_subtree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", "-b", "master"], check=True)
    Path(".gitignore").write_text("pkg/\n", encoding="utf-8")
    package = Path("pkg")
    package.mkdir()
    tracked = package / "tracked.py"
    ignored = package / "ignored.py"
    for path in (tracked, ignored):
        path.write_bytes(b"if ok: run()\n")
    ####
    subprocess.run(["git", "add", "-f", str(tracked)], check=True)
    assert api.discover_python_files([Path("."), package]) == api.DiscoveryResult([tracked], [])
    assert api.python_files([package], exclude_patterns=["tracked.py"]) == []
    assert cli.main(["--list-files", "--output-format", "json", "pkg"]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == [{"path": str(tracked), "status": "listed"}]
    assert cli.main(["--fix", "pkg"]) == 0
    assert tracked.read_bytes().endswith(b"####\n")
    assert ignored.read_bytes() == b"if ok: run()\n"
    assert cli.main(["--no-ignore", "--fix", "pkg"]) == 0
    assert ignored.read_bytes().endswith(b"####\n")
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_ambiguous_workspace_blocks_writes_until_bypassed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    subprocess.run(["git", "init", "-q", "-b", "master", str(tmp_path)], check=True)
    (tmp_path / ".hg").mkdir()
    path = tmp_path / "example.py"
    path.write_bytes(b"if ok: run()\n")
    assert cli.main(["--fix", str(path), str(tmp_path)]) == 2
    assert "Ambiguous workspace" in capsys.readouterr().err
    assert path.read_bytes() == b"if ok: run()\n"
    assert cli.main(["--no-ignore", "--fix", str(tmp_path)]) == 0
    assert path.read_bytes().endswith(b"####\n")
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_missing_git_client_preserves_parent_ignore_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q", "-b", "master", str(tmp_path)], check=True)
    monkeypatch.setenv("PATH", str(tmp_path))
    (tmp_path / ".gitignore").write_text("*.generated.py\n", encoding="utf-8")
    package = tmp_path / "src"
    package.mkdir()
    (package / "skip.generated.py").touch()
    keep = package / "keep.py"
    keep.touch()
    assert api.discover_python_files([package]) == api.DiscoveryResult([keep], [])
####


def _write_unmarked_source(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "example.py"
    path.write_bytes(b"if ok: run()\n")
    return path
####


def _assert_git_discovery_failure(
    scan_root: Path,
    marker: Path,
    source: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    withheld_fragments: tuple[str, ...] = (),
) -> str:
    original = source.read_bytes()
    assert cli.main(["--fix", str(scan_root)]) == 2
    error = capsys.readouterr().err
    resolved_marker = marker.resolve()
    worktree = resolved_marker.parent
    assert f"Found .git at {quote_shell_path(resolved_marker)}" in error
    assert f"git -C {quote_shell_path(worktree)} rev-parse --show-toplevel" in error
    assert "--no-ignore" in error
    assert "--no-detect-vcs" in error
    assert ".gitignore files are still followed" in error
    assert ".gitignore files are still followed" in error
    assert "--no-ignore processes files normally excluded by .gitignore." in error
    assert "output withheld" in error
    assert "fatal:" not in error
    for fragment in withheld_fragments:
        assert fragment not in error
    ####
    assert source.read_bytes() == original
    return error
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_broken_git_file_names_marker_and_keeps_writes_blocked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = tmp_path / "project with spaces"
    marker = workspace / ".git"
    source = _write_unmarked_source(workspace / "src")
    marker.write_text("gitdir: missing-git-dir\n", encoding="utf-8")

    error = _assert_git_discovery_failure(workspace / "src", marker, source, capsys)
    assert quote_shell_path(marker.resolve()) in error
    assert api.discover_python_files([workspace / "src"]).files == []
    assert cli.main(["--no-ignore", "--fix", str(workspace / "src")]) == 0
    assert source.read_bytes().endswith(b"####\n")
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_parent_broken_git_file_is_named_from_nested_scan(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    marker = tmp_path / ".git"
    marker.write_text("gitdir: missing-git-dir\n", encoding="utf-8")
    source = _write_unmarked_source(tmp_path / "proj" / "src")

    _assert_git_discovery_failure(tmp_path / "proj" / "src", marker, source, capsys)
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_git_marker_path_with_shell_metacharacters_is_quoted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = tmp_path / "project's"
    marker = workspace / ".git"
    source = _write_unmarked_source(workspace / "src")
    marker.write_text("gitdir: missing-git-dir\n", encoding="utf-8")

    error = _assert_git_discovery_failure(workspace / "src", marker, source, capsys)
    quoted_worktree = quote_shell_path(marker.resolve().parent)
    assert quoted_worktree != str(marker.resolve().parent)
    assert f"git -C {quoted_worktree} rev-parse --show-toplevel" in error
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_dubious_ownership_names_valid_git_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = tmp_path / "owned"
    workspace.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "master", str(workspace)], check=True)
    source = _write_unmarked_source(workspace / "src")
    probe_env = os.environ.copy()
    probe_env["GIT_TEST_ASSUME_DIFFERENT_OWNER"] = "1"
    probe = subprocess.run(
        ["git", "-C", str(workspace), "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        env=probe_env,
    )
    if probe.returncode == 0:
        pytest.skip("Git does not honor GIT_TEST_ASSUME_DIFFERENT_OWNER")
    ####
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")

    _assert_git_discovery_failure(
        workspace / "src",
        workspace / ".git",
        source,
        capsys,
        withheld_fragments=("dubious ownership", "safe.directory"),
    )
####


@pytest.mark.skipif(shutil.which("git") is None, reason="Git required for repository discovery")
def test_portable_gitignore_parse_error_keeps_original_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q", "-b", "master", str(tmp_path)], check=True)
    monkeypatch.setenv("PATH", str(tmp_path))
    (tmp_path / ".gitignore").write_text("[z-a]\n", encoding="utf-8")
    source = tmp_path / "example.py"
    source.touch()

    result = api.discover_python_files([tmp_path])
    assert result.files == []
    assert len(result.errors) == 1
    assert result.errors[0].startswith(f"{tmp_path}: ignore discovery failed: ")
    assert "invalid Git-ignore pattern" in result.errors[0]
    assert "Found .git at" not in result.errors[0]
    assert "--no-ignore" not in result.errors[0]
####


def test_stray_empty_git_directory_above_project_does_not_block_scan(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    source = _write_unmarked_source(tmp_path / "a" / "b" / "project" / "src")

    result = api.discover_python_files([source.parent])
    assert result == api.DiscoveryResult([source], [])
    assert cli.main(["--list-files", str(source.parent)]) == 0
####


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions required for an unreadable Git marker")
def test_unreadable_git_marker_fails_without_writing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    marker = tmp_path / ".git"
    marker.mkdir()
    source = _write_unmarked_source(tmp_path / "src")
    original = source.read_bytes()
    marker.chmod(0)
    try:
        assert cli.main(["--fix", str(source.parent)]) == 2
        error = capsys.readouterr().err
        assert "ignore discovery failed" in error
        assert "Permission denied" in error or "cannot read workspace marker" in error
        assert source.read_bytes() == original
    finally:
        marker.chmod(0o755)
    ####
####
