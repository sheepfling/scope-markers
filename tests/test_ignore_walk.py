"""Exercise discovery with local ignore rules, real Git membership and conflicting workspace markers."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scope_markers import api, cli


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


def test_ambiguous_workspace_blocks_writes_until_bypassed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".hg").mkdir()
    path = tmp_path / "example.py"
    path.write_bytes(b"if ok: run()\n")
    assert cli.main(["--fix", str(path), str(tmp_path)]) == 2
    assert "Ambiguous workspace" in capsys.readouterr().err
    assert path.read_bytes() == b"if ok: run()\n"
    assert cli.main(["--no-ignore", "--fix", str(tmp_path)]) == 0
    assert path.read_bytes().endswith(b"####\n")
####


def test_missing_git_client_preserves_parent_ignore_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    (tmp_path / ".git").mkdir()
    (tmp_path / ".gitignore").write_text("*.generated.py\n", encoding="utf-8")
    package = tmp_path / "src"
    package.mkdir()
    (package / "skip.generated.py").touch()
    keep = package / "keep.py"
    keep.touch()
    assert api.discover_python_files([package]) == api.DiscoveryResult([keep], [])
####
