from __future__ import annotations

import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from scripts import check_release


def _write_wheel(path: Path, version: str) -> None:
    metadata = f"Metadata-Version: 2.1\nName: scope-markers\nVersion: {version}\n"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"scope_markers-{version}.dist-info/METADATA", metadata)
    ####
####


def _write_sdist(path: Path, version: str) -> None:
    metadata = f"Metadata-Version: 2.1\nName: scope-markers\nVersion: {version}\n".encode()
    info = tarfile.TarInfo(f"scope_markers-{version}/PKG-INFO")
    info.size = len(metadata)
    with tarfile.open(path, "w:gz") as archive:
        archive.addfile(info, io.BytesIO(metadata))
    ####
####


def _git(cwd: Path, *arguments: str) -> None:
    subprocess.run(["git", *arguments], cwd=cwd, check=True, capture_output=True, text=True)
####


def _init_repo(path: Path) -> str:
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "release@example.com")
    _git(path, "config", "user.name", "Release Check")
    (path / "README").write_text("release\n", encoding="utf-8")
    _git(path, "add", "README")
    _git(path, "commit", "-q", "-m", "initial")
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
####


def test_release_target_reads_v_tags_and_ignores_branches() -> None:
    tagged = check_release.release_target("refs/tags/v0.0.3")
    assert tagged == check_release.ReleaseTarget("v0.0.3", "0.0.3", True)
    untagged = check_release.release_target("refs/heads/main")
    assert untagged == check_release.ReleaseTarget(None, None, False)
####


def test_distribution_versions_reads_sdist_and_wheel(tmp_path: Path) -> None:
    _write_sdist(tmp_path / "scope_markers-1.2.3.tar.gz", "1.2.3")
    _write_wheel(tmp_path / "scope_markers-1.2.3-py3-none-any.whl", "1.2.3")
    (tmp_path / "notes.txt").write_text("ignore\n", encoding="utf-8")

    versions = check_release.distribution_versions(tmp_path)

    assert versions == {
        "scope_markers-1.2.3-py3-none-any.whl": "1.2.3",
        "scope_markers-1.2.3.tar.gz": "1.2.3",
    }
    assert check_release.matching_distribution_error(versions, "1.2.3") is None
####


def test_matching_distribution_error_rejects_tag_mismatch(tmp_path: Path) -> None:
    _write_sdist(tmp_path / "scope_markers-1.2.3.tar.gz", "1.2.3")
    _write_wheel(tmp_path / "scope_markers-1.2.3-py3-none-any.whl", "1.2.3")

    error = check_release.matching_distribution_error(check_release.distribution_versions(tmp_path), "9.9.9")

    assert error is not None
    assert "tag version 9.9.9 does not match distributions" in error
####


def test_matching_distribution_error_rejects_sdist_wheel_mismatch(tmp_path: Path) -> None:
    _write_sdist(tmp_path / "scope_markers-1.2.3.tar.gz", "1.2.3")
    _write_wheel(tmp_path / "scope_markers-1.2.4-py3-none-any.whl", "1.2.4")

    error = check_release.matching_distribution_error(check_release.distribution_versions(tmp_path), None)

    assert error is not None
    assert "sdist and wheel versions do not match" in error
####


def test_commit_on_main_accepts_main_and_rejects_other_commits(tmp_path: Path) -> None:
    main_commit = _init_repo(tmp_path)
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", main_commit)
    _git(tmp_path, "checkout", "-q", "-b", "topic")
    (tmp_path / "README").write_text("topic\n", encoding="utf-8")
    _git(tmp_path, "add", "README")
    _git(tmp_path, "commit", "-q", "-m", "topic")
    topic_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    assert check_release.commit_on_main(main_commit, cwd=tmp_path) is None
    error = check_release.commit_on_main(topic_commit, cwd=tmp_path)
    assert error is not None
    assert "is not on origin/main" in error
####


def test_require_tag_commit_detects_missing_and_moved_tags(tmp_path: Path) -> None:
    commit = _init_repo(tmp_path)
    missing = check_release.require_tag_commit("v1.2.3", commit, cwd=tmp_path)
    assert missing is not None
    assert "is not available in this checkout" in missing

    _git(tmp_path, "tag", "v1.2.3")
    assert check_release.require_tag_commit("v1.2.3", commit, cwd=tmp_path) is None

    (tmp_path / "README").write_text("later\n", encoding="utf-8")
    _git(tmp_path, "add", "README")
    _git(tmp_path, "commit", "-q", "-m", "later")
    moved = check_release.require_tag_commit("v1.2.3", "HEAD", cwd=tmp_path)
    assert moved is not None
    assert "points at" in moved
####


def test_unpublished_error_fails_for_any_existing_pypi_files() -> None:
    assert check_release.unpublished_error("scope-markers", "9.9.9", None) is None
    complete = check_release.unpublished_error(
        "scope-markers",
        "0.0.3",
        ("scope_markers-0.0.3.tar.gz", "scope_markers-0.0.3-py3-none-any.whl"),
    )
    partial = check_release.unpublished_error("scope-markers", "0.0.3", ("scope_markers-0.0.3.tar.gz",))
    empty = check_release.unpublished_error("scope-markers", "0.0.3", ())
    assert complete is not None and "already published" in complete
    assert partial is not None and "scope_markers-0.0.3.tar.gz" in partial
    assert empty is not None and "no files listed" in empty
####


def test_pypi_release_files_treats_404_as_unpublished(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_request: object, timeout: float = 0) -> None:
        raise HTTPError("https://pypi.org", 404, "Not Found", hdrs=None, fp=None)  # type: ignore[arg-type]
    ####

    monkeypatch.setattr(check_release.urllib.request, "urlopen", missing)
    assert check_release.pypi_release_files("scope-markers", "9.9.9") is None
####


def test_pypi_release_files_fails_closed_on_network_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_request: object, timeout: float = 0) -> None:
        raise URLError("offline")
    ####

    monkeypatch.setattr(check_release.urllib.request, "urlopen", broken)
    with pytest.raises(RuntimeError, match="could not determine whether"):
        check_release.pypi_release_files("scope-markers", "9.9.9")
    ####
####


def test_pypi_release_files_returns_filenames(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        def __enter__(self) -> Response:
            return self
        ####

        def __exit__(self, *_args: object) -> None:
            return None
        ####

        def read(self) -> bytes:
            return json.dumps({"urls": [{"filename": "scope_markers-0.0.3.tar.gz"}]}).encode()
        ####
    ####

    def found(_request: object, timeout: float = 0) -> Response:
        return Response()
    ####

    monkeypatch.setattr(check_release.urllib.request, "urlopen", found)
    assert check_release.pypi_release_files("scope-markers", "0.0.3") == ("scope_markers-0.0.3.tar.gz",)
####


def test_preflight_rehearsal_skips_release_gates(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_release.run_preflight("workflow_dispatch", "refs/heads/main", "HEAD") == 0
    assert "upload is disabled" in capsys.readouterr().out
####


def test_preflight_push_requires_a_release_tag(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_release.run_preflight("push", "refs/heads/main", "HEAD") == 1
    assert "non-release ref" in capsys.readouterr().err
####


def test_publish_workflow_limits_upload_and_oidc() -> None:
    workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish.yml"
    text = workflow.read_text(encoding="utf-8")
    assert text.count("id-token: write") == 1
    assert text.count("environment:") == 1
    assert "name: pypi" in text
    assert "skip-existing: false" in text
    assert "github.event_name == 'push'" in text
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in text
    assert "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086" in text
####
