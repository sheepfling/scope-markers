"""Release checks for building and publishing tagged distributions."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
import venv
import zipfile
from collections.abc import Mapping, Sequence
from email.parser import Parser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Final, NamedTuple, cast
from urllib.parse import quote

from scripts._project import PACKAGE_NAME, PROJECT_SLUG, ROOT, temporary_prefix

PYPI_JSON_URL: Final = "https://pypi.org/pypi"
RELEASE_TAG_REF: Final = re.compile(r"^refs/tags/(v.+)$")
USER_AGENT: Final = f"{PROJECT_SLUG}-release-check"


class ReleaseTarget(NamedTuple):
    """Identify whether this run is a tagged release and which version it claims.

    ``tag`` is the Git tag name such as ``v0.0.3`` when ``ref`` is a ``v*`` tag,
    otherwise ``None``. ``version`` is the tag without the leading ``v`` for a
    tagged release, otherwise ``None``. ``release`` is true only for those tags.
    """

    tag: str | None
    version: str | None
    release: bool
####


def release_target(ref: str) -> ReleaseTarget:
    """Return the tagged-release identity encoded in a GitHub ref.

    ``ref`` is a value such as ``refs/tags/v0.0.3`` or ``refs/heads/main``.
    Untagged refs produce ``ReleaseTarget(None, None, False)``.
    """
    matched = RELEASE_TAG_REF.fullmatch(ref)
    if matched is None:
        return ReleaseTarget(None, None, False)
    ####
    tag = matched.group(1)
    return ReleaseTarget(tag, tag[1:], True)
####


def write_github_output(values: Mapping[str, str]) -> None:
    """Append GitHub Actions output values when ``GITHUB_OUTPUT`` is set.

    ``values`` maps each output name to the string written for later jobs.
    Missing ``GITHUB_OUTPUT`` leaves the process environment unchanged.
    """
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    ####
    with Path(output_path).open("a", encoding="utf-8") as handle:
        for name, value in values.items():
            handle.write(f"{name}={value}\n")
        ####
    ####
####


def _git(arguments: Sequence[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run Git in ``cwd`` and return the completed process without raising.

    ``returncode`` is Git's exit status. Callers treat ``0`` as success, ``1``
    from ``merge-base --is-ancestor`` as "not an ancestor", and any other
    nonzero status as a Git error. ``stdout`` and ``stderr`` are the captured
    text streams; resolution checks read the commit SHA from ``stdout``.
    Nonzero statuses are returned rather than raised.
    """
    return subprocess.run(
        ["git", *arguments],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
####


def require_tag_commit(tag: str, commit: str, *, cwd: Path = ROOT) -> str | None:
    """Return an error when ``tag`` is missing or does not point at ``commit``.

    ``None`` means the tag exists in this checkout and resolves to ``commit``.
    The checkout needs tags and history so setuptools-scm can see the same tag.
    """
    resolved = _git(["rev-parse", f"refs/tags/{tag}^{{commit}}"], cwd=cwd)
    if resolved.returncode:
        return f"release tag {tag} is not available in this checkout; fetch tags and history before building"
    ####
    tagged = resolved.stdout.strip()
    expected = _git(["rev-parse", f"{commit}^{{commit}}"], cwd=cwd)
    if expected.returncode:
        return f"cannot resolve commit {commit}"
    ####
    if tagged != expected.stdout.strip():
        return f"release tag {tag} points at {tagged}, not {expected.stdout.strip()}"
    ####
    return None
####


def commit_on_main(commit: str, *, cwd: Path = ROOT, main_ref: str = "origin/main") -> str | None:
    """Return an error when ``commit`` is not contained in ``main_ref``.

    ``None`` means Git reports that the commit is an ancestor of ``main_ref``,
    including the case where it is the branch tip. Callers fetch ``main_ref``
    before invoking this check.
    """
    available = _git(["rev-parse", "--verify", main_ref], cwd=cwd)
    if available.returncode:
        return f"{main_ref} is unavailable; fetch the main branch before checking"
    ####
    resolved = _git(["rev-parse", f"{commit}^{{commit}}"], cwd=cwd)
    if resolved.returncode:
        return f"cannot resolve commit {commit}"
    ####
    contained = _git(["merge-base", "--is-ancestor", resolved.stdout.strip(), main_ref], cwd=cwd)
    if contained.returncode == 0:
        return None
    ####
    if contained.returncode == 1:
        return f"tagged commit {resolved.stdout.strip()} is not on {main_ref}"
    ####
    detail = contained.stderr.strip() or f"git merge-base exited {contained.returncode}"
    return f"could not determine whether {resolved.stdout.strip()} is on {main_ref}: {detail}"
####


def pypi_release_files(project: str, version: str, *, timeout: float = 30) -> tuple[str, ...] | None:
    """Return PyPI filenames for ``project`` ``version``, or ``None`` if unpublished.

    A successful lookup returns the filenames PyPI already stores for that
    version, which may be empty when the version exists without files. ``None``
    means PyPI has no such release. Network failures and unexpected HTTP
    statuses raise ``RuntimeError`` so callers fail closed.
    """
    url = f"{PYPI_JSON_URL}/{quote(project)}/{quote(version)}/json"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload: object = json.load(response)
        ####
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        ####
        raise RuntimeError(f"PyPI returned HTTP {error.code} for {project} {version}") from error
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as error:
        raise RuntimeError(f"could not determine whether {project} {version} is on PyPI: {error}") from error
    ####
    if not isinstance(payload, dict):
        raise RuntimeError(f"PyPI response for {project} {version} was not an object")
    ####
    payload_map = cast(dict[str, object], payload)
    urls = payload_map.get("urls")
    if not isinstance(urls, list):
        raise RuntimeError(f"PyPI response for {project} {version} did not include a file list")
    ####
    filenames: list[str] = []
    for item in cast(list[object], urls):
        if not isinstance(item, dict):
            continue
        ####
        filename = cast(dict[str, object], item).get("filename")
        if isinstance(filename, str):
            filenames.append(filename)
        ####
    ####
    return tuple(filenames)
####


def unpublished_error(project: str, version: str, files: tuple[str, ...] | None) -> str | None:
    """Return an error when ``version`` is already present on PyPI.

    ``files`` is the value returned by ``pypi_release_files``. ``None`` means
    the version is unpublished and this function returns ``None``. Any other
    value, including an empty file list, is treated as already published so a
    partial upload cannot be completed or skipped.
    """
    if files is None:
        return None
    ####
    listed = ", ".join(files) if files else "no files listed"
    return f"{project} {version} is already published on PyPI ({listed}); refusing to upload or skip this version"
####


def _metadata_version(metadata: str, source: str) -> str:
    """Return the ``Version`` field from distribution metadata text."""
    version = Parser().parsestr(metadata).get("Version")
    if not version:
        raise ValueError(f"{source} is missing a Version field")
    ####
    return version
####


def _wheel_version(path: Path) -> str:
    """Return the version recorded in a wheel's ``METADATA`` file."""
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(names) != 1:
            raise ValueError(f"{path.name} must contain exactly one METADATA file")
        ####
        metadata = archive.read(names[0]).decode("utf-8")
    ####
    return _metadata_version(metadata, path.name)
####


def _sdist_version(path: Path) -> str:
    """Return the version recorded in an sdist's top-level ``PKG-INFO`` file."""
    with tarfile.open(path, "r:gz") as archive:
        members = [
            member
            for member in archive.getmembers()
            if member.isfile() and member.name.rstrip("/").endswith("PKG-INFO")
        ]
        if not members:
            raise ValueError(f"{path.name} is missing PKG-INFO")
        ####
        member = min(members, key=lambda item: item.name.count("/"))
        extracted = archive.extractfile(member)
        if extracted is None:
            raise ValueError(f"{path.name} PKG-INFO could not be read")
        ####
        metadata = extracted.read().decode("utf-8")
    ####
    return _metadata_version(metadata, path.name)
####


def distribution_versions(dist_dir: Path) -> dict[str, str]:
    """Map each sdist and wheel filename to the version in its metadata.

    Keys are filenames such as ``scope_markers-0.0.3.tar.gz``. Values are the
    PEP 440 versions recorded in ``PKG-INFO`` or ``METADATA``. The mapping is
    empty when ``dist_dir`` contains no source distribution or wheel. Other
    files in the directory are ignored.
    """
    versions: dict[str, str] = {}
    for path in sorted(dist_dir.iterdir()):
        if path.name.endswith(".tar.gz"):
            versions[path.name] = _sdist_version(path)
        elif path.suffix == ".whl":
            versions[path.name] = _wheel_version(path)
        ####
    ####
    return versions
####


def matching_distribution_error(versions: Mapping[str, str], expected: str | None) -> str | None:
    """Return an error unless the distributions share one version.

    ``versions`` maps filenames to metadata versions. Exactly one ``.tar.gz``
    and one ``.whl`` must be present. When ``expected`` is set, both versions
    must equal that release version. ``None`` means the files are acceptable.
    """
    sdists = [name for name in versions if name.endswith(".tar.gz")]
    wheels = [name for name in versions if name.endswith(".whl")]
    if len(sdists) != 1 or len(wheels) != 1:
        return f"expected exactly one sdist and one wheel, found {len(sdists)} sdist(s) and {len(wheels)} wheel(s)"
    ####
    unique = set(versions.values())
    if len(unique) != 1:
        rendered = ", ".join(f"{name}={version}" for name, version in versions.items())
        return f"sdist and wheel versions do not match: {rendered}"
    ####
    version = next(iter(unique))
    if expected is not None and version != expected:
        rendered = ", ".join(f"{name}={value}" for name, value in versions.items())
        return f"tag version {expected} does not match distributions: {rendered}"
    ####
    return None
####


def _venv_python(environment: Path) -> Path:
    """Return the interpreter path inside a virtual environment."""
    return environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
####


def installed_wheel_version(wheel: Path, expected: str) -> str | None:
    """Install ``wheel`` in a clean environment and return an error on mismatch.

    ``None`` means the isolated interpreter reports ``expected`` for
    ``scope-markers`` through both importlib metadata and ``--version``.
    """
    with TemporaryDirectory(prefix=temporary_prefix("release-wheel")) as raw:
        root = Path(raw)
        environment = root / "consumer"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = _venv_python(environment)
        consumer_env = os.environ.copy()
        consumer_env.pop("PYTHONPATH", None)
        installed = subprocess.run(
            [str(python), "-I", "-m", "pip", "install", str(wheel.resolve())],
            cwd=root,
            env=consumer_env,
            check=False,
            capture_output=True,
            text=True,
        )
        if installed.returncode:
            detail = installed.stderr.strip() or installed.stdout.strip() or "pip install failed"
            return f"clean install of {wheel.name} failed: {detail}"
        ####
        metadata = subprocess.run(
            [
                str(python),
                "-I",
                "-c",
                f"from importlib.metadata import version; print(version({PROJECT_SLUG!r}))",
            ],
            cwd=root,
            env=consumer_env,
            check=False,
            capture_output=True,
            text=True,
        )
        reported = metadata.stdout.strip()
        if metadata.returncode or reported != expected:
            return f"installed wheel reported version {reported or 'unknown'}, expected {expected}"
        ####
        command = subprocess.run(
            [str(python), "-I", "-m", PACKAGE_NAME, "--version"],
            cwd=root,
            env=consumer_env,
            check=False,
            capture_output=True,
            text=True,
        )
        if command.returncode or command.stdout.strip() != f"{PROJECT_SLUG} {expected}":
            output = command.stdout.strip() or command.stderr.strip() or "no output"
            return f"installed command reported {output!r}, expected '{PROJECT_SLUG} {expected}'"
        ####
        return None
    ####
####


def _print_error(message: str) -> int:
    """Write ``message`` to stderr and return a failing exit status."""
    print(message, file=sys.stderr)
    return 1
####


def run_preflight(event_name: str, ref: str, commit: str, *, cwd: Path = ROOT) -> int:
    """Check tagged-release conditions and record workflow outputs.

    Pull requests and untagged manual runs succeed after noting that upload is
    disabled. Tagged pushes and tagged rehearsals require the tag to match
    ``commit``, require that commit to be on ``origin/main``, and refuse a
    version that is already on PyPI.
    """
    target = release_target(ref)
    write_github_output(
        {
            "release": "true" if target.release else "false",
            "version": target.version or "",
            "tag": target.tag or "",
        }
    )
    if not target.release:
        if event_name == "push":
            return _print_error(f"refusing to publish from non-release ref {ref}")
        ####
        print(f"Rehearsal on {ref}: tagged-release checks are skipped and upload is disabled.")
        return 0
    ####
    assert target.tag is not None and target.version is not None
    for error in (
        require_tag_commit(target.tag, commit, cwd=cwd),
        commit_on_main(commit, cwd=cwd),
    ):
        if error:
            return _print_error(error)
        ####
    ####
    try:
        published = pypi_release_files(PROJECT_SLUG, target.version)
    except RuntimeError as error:
        return _print_error(str(error))
    ####
    already = unpublished_error(PROJECT_SLUG, target.version, published)
    if already:
        return _print_error(already)
    ####
    print(f"Release {target.tag} at {commit} is on origin/main and is not on PyPI.")
    return 0
####


def run_distributions(dist_dir: Path, expected: str | None) -> int:
    """Check that ``dist_dir`` holds one matching sdist and wheel."""
    try:
        versions = distribution_versions(dist_dir)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        return _print_error(f"could not read distribution metadata: {error}")
    ####
    error = matching_distribution_error(versions, expected)
    if error:
        return _print_error(error)
    ####
    version = next(iter(versions.values()))
    write_github_output({"version": version})
    print(f"Distributions report version {version}.")
    return 0
####


def run_unpublished(version: str) -> int:
    """Fail when ``version`` is already on PyPI."""
    try:
        published = pypi_release_files(PROJECT_SLUG, version)
    except RuntimeError as error:
        return _print_error(str(error))
    ####
    already = unpublished_error(PROJECT_SLUG, version, published)
    if already:
        return _print_error(already)
    ####
    print(f"{PROJECT_SLUG} {version} is not on PyPI.")
    return 0
####


def run_install_wheel(dist_dir: Path, expected: str | None) -> int:
    """Install the built wheel in a clean environment and check its version."""
    dist_dir = dist_dir.resolve()
    wheels = sorted(dist_dir.glob("*.whl"))
    if len(wheels) != 1:
        return _print_error(f"expected exactly one wheel in {dist_dir}, found {len(wheels)}")
    ####
    try:
        version = expected or _wheel_version(wheels[0])
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        return _print_error(f"could not read wheel metadata: {error}")
    ####
    error = installed_wheel_version(wheels[0], version)
    if error:
        return _print_error(error)
    ####
    print(f"Installed {wheels[0].name} reports version {version}.")
    return 0
####


def main(argv: Sequence[str] = ()) -> int:
    """Run one release check and return its exit status."""
    parser = argparse.ArgumentParser(description="Check release tags, distributions, and PyPI state.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    preflight = subparsers.add_parser("preflight", help="check a tagged release before building")
    preflight.add_argument("--event-name", required=True, help="GitHub event name, such as push")
    preflight.add_argument("--ref", required=True, help="GitHub ref, such as refs/tags/v0.0.3")
    preflight.add_argument("--commit", required=True, help="commit SHA being released or rehearsed")

    distributions = subparsers.add_parser("distributions", help="check sdist and wheel versions")
    distributions.add_argument("--dist", type=Path, default=Path("dist"), help="directory of built distributions")
    distributions.add_argument("--version", help="expected release version; omitted to require only a shared version")

    unpublished = subparsers.add_parser("unpublished", help="fail if a version is already on PyPI")
    unpublished.add_argument("--version", required=True, help="release version to look up")

    install_wheel = subparsers.add_parser("install-wheel", help="install the built wheel and check its version")
    install_wheel.add_argument("--dist", type=Path, default=Path("dist"), help="directory containing the wheel")
    install_wheel.add_argument("--version", help="expected installed version; defaults to the wheel metadata")

    args = parser.parse_args(argv)
    if args.command == "preflight":
        return run_preflight(args.event_name, args.ref, args.commit)
    ####
    if args.command == "distributions":
        return run_distributions(args.dist, args.version)
    ####
    if args.command == "unpublished":
        return run_unpublished(args.version)
    ####
    return run_install_wheel(args.dist, args.version)
####


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
####
