"""Discover supported source files and deduplicate overlapping roots."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator, MutableMapping, MutableSequence
from fnmatch import fnmatch
from pathlib import Path
from typing import Final

from ignore_walk import IgnoreError, IgnoreWalkEntry, IgnoreWalker
from ignore_walk.discovery import WorkspaceDiscoveryError, discover_workspace
from ignore_walk.git import GitIgnoreError, GitPortablePolicy
from ignore_walk.selection import discover_policy

from ._paths import display_path, quote_shell_path
from ._types import DiscoveryResult

MARKDOWN_SUFFIXES: Final = frozenset({".md", ".markdown"})
# These are generated, cached, or environment-managed trees that should not
# be traversed by default. The CLI exposes --no-default-excludes when needed.
DEFAULT_SKIP_DIRECTORIES: Final = frozenset(
    {
        ".direnv",
        ".eggs",
        ".git",
        ".hg",
        ".cache",
        ".mypy_cache",
        ".nox",
        ".pyre",
        ".pytest_cache",
        ".pytype",
        ".ruff_cache",
        ".svn",
        ".tox",
        ".uv-cache",
        ".venv",
        ".vscode",
        "__pycache__",
        "__pypackages__",
        "build",
        "dist",
        "node_modules",
        "site-packages",
        "venv",
    }
)
SKIP_DIRECTORY_NAMES: Final = frozenset(name.casefold() for name in DEFAULT_SKIP_DIRECTORIES)


def _matches_pattern(path: Path, root: Path, patterns: tuple[str, ...]) -> bool:
    relative = path.relative_to(root).as_posix()
    absolute = path.absolute().as_posix()
    resolved = path.resolve(strict=False).as_posix()
    return any(
        fnmatch(path.name, pattern)
        or fnmatch(relative, pattern)
        or fnmatch(absolute, pattern)
        or fnmatch(resolved, pattern)
        for pattern in patterns
    )
####


def _is_generated_root(path: Path, use_default_excludes: bool) -> bool:
    return use_default_excludes and any(_is_skipped_directory(part) for part in path.resolve().parts)
####


def _is_skipped_directory(name: str) -> bool:
    normalized = name.casefold()
    return normalized in SKIP_DIRECTORY_NAMES or normalized.endswith(".egg-info")
####


def _is_excluded_path(path: Path, root: Path, patterns: tuple[str, ...]) -> bool:
    return _matches_pattern(path, root, patterns)
####


def _should_prune_directory(
    name: str,
    path: Path,
    root: Path,
    patterns: tuple[str, ...],
    use_default_excludes: bool,
) -> bool:
    # Prune before descent: generated/default-excluded trees and symlinked or
    # explicitly excluded directories must never enter recursive discovery.
    return (
        (use_default_excludes and _is_skipped_directory(name))
        or path.is_symlink()
        or _is_excluded_path(path, root, patterns)
    )
####


def _is_supported_source_file(
    path: Path,
    root: Path,
    include_patterns: tuple[str, ...],
    include_stubs: bool,
    include_markdown: bool,
) -> bool:
    return (
        path.suffix.casefold() == ".py"
        or (include_stubs and path.suffix.casefold() == ".pyi")
        or (include_markdown and path.suffix.casefold() in MARKDOWN_SUFFIXES)
        or (path.suffix.casefold() not in MARKDOWN_SUFFIXES and _matches_pattern(path, root, include_patterns))
    )
####


def _is_discoverable_file(
    path: Path,
    root: Path,
    include_patterns: tuple[str, ...],
    exclude_patterns: tuple[str, ...],
    include_stubs: bool,
    include_markdown: bool,
) -> bool:
    """Return whether recursive discovery may process a supported regular file."""
    return (
        _is_regular_discovered_file(path)
        and _is_supported_source_file(path, root, include_patterns, include_stubs, include_markdown)
        and not _is_excluded_path(path, root, exclude_patterns)
    )
####


def _is_regular_discovered_file(path: Path) -> bool:
    """Return whether recursive discovery may admit this filesystem entry."""
    return not path.is_symlink() and path.is_file()
####


def _found_git_marker(scan_root: Path) -> Path | None:
    """Return the nearest Git marker for a scan root when Git is the selected workspace.

    The marker is the discovered ``.git`` directory or file. ``None`` means Git was not
    the unique nearest workspace, so callers should keep the original discovery error.
    """
    try:
        workspace = discover_workspace(scan_root)
    except (WorkspaceDiscoveryError, ValueError, OSError):
        return None
    ####
    if workspace.scheme != "git":
        return None
    ####
    return workspace.marker
####


def _ignore_discovery_detail(error: BaseException, scan_root: Path) -> str:
    """Return the ignore-discovery diagnostic for one failed scan root.

    Git client failures during repository discovery name the found ``.git`` path and
    suggest a Git command or ``--no-ignore``. Other ignore errors keep their original text.
    Git stderr is never added.
    """
    if not (isinstance(error, GitIgnoreError) and error.operation == "rev-parse" and error.client is not None):
        return str(error)
    ####
    marker_root = Path(error.path) if error.path else scan_root
    marker = _found_git_marker(marker_root)
    if marker is None:
        return str(error)
    ####
    worktree = marker.parent
    return (
        f"{error}. Found .git at {quote_shell_path(marker)}. "
        f"Run `git -C {quote_shell_path(worktree)} rev-parse --show-toplevel` "
        "to see Git's own explanation, or use --no-ignore to skip ignore rules. "
        "Files normally excluded by .gitignore will then be processed."
    )
####


def _walk_directories(
    root: Path, *, respect_ignores: bool, on_error: Callable[[OSError], None]
) -> Iterator[IgnoreWalkEntry]:
    """Walk top-down, yielding one IgnoreWalkEntry per directory.

    Each entry has three fields in unpacking order.

    1. ``directory`` is the current path using the caller's spelling of ``root``.
    2. ``dir_names`` lists immediate child directory basenames. Remove names in place
       before advancing the iterator to skip those subtrees.
    3. ``file_names`` lists file basenames in this directory before source filtering.
       Join each name to ``directory`` to obtain its path.
    """
    if not respect_ignores:
        for directory, names, files in os.walk(root, followlinks=False, onerror=on_error):
            yield IgnoreWalkEntry(Path(directory), names, files)
        ####
        return
    ####

    resolved = root.resolve()
    try:
        policy = discover_policy(resolved).policy
    except WorkspaceDiscoveryError as error:
        if error.candidates:
            schemes = ", ".join(candidate.scheme for candidate in error.candidates)
            raise IgnoreError(f"Ambiguous workspace ({schemes}). Use --no-ignore to bypass detection.") from error
        ####
        # Outside a workspace, honor local .gitignore files without importing user-wide Git settings.
        policy = GitPortablePolicy(resolved, environment={})
    ####

    for directory, names, files in IgnoreWalker(policy).walk(top=resolved, onerror=on_error):
        yield IgnoreWalkEntry(root / directory.relative_to(resolved), names, files)
    ####
####


def _walk_python_files(
    root: Path,
    errors: MutableSequence[str],
    include_patterns: tuple[str, ...],
    exclude_patterns: tuple[str, ...],
    use_default_excludes: bool,
    include_stubs: bool,
    include_markdown: bool,
    respect_ignores: bool,
) -> set[Path]:
    """Return unique paths under the root that pass the file filters, recording traversal errors separately."""
    files: set[Path] = set()

    def on_error(error: OSError) -> None:
        errors.append(f"{display_path(root)}: {error}")
    ####

    for current, names, filenames in _walk_directories(root, respect_ignores=respect_ignores, on_error=on_error):
        kept_directories: list[str] = []
        for name in sorted(names):
            child = current / name
            if _should_prune_directory(name, child, root, exclude_patterns, use_default_excludes):
                continue
            ####
            kept_directories.append(name)
        ####
        names[:] = kept_directories
        for name in sorted(filenames):
            candidate = current / name
            if _is_discoverable_file(
                candidate,
                root,
                include_patterns,
                exclude_patterns,
                include_stubs,
                include_markdown,
            ):
                files.add(candidate)
            ####
        ####
    ####
    return files
####


def _file_identity(path: Path) -> Path:
    """Return a normalized identity for deduplicating equivalent path spellings."""
    try:
        return path.resolve(strict=False)
    except OSError:
        return path.absolute()
    ####
####


def _remember_file(files: MutableMapping[Path, Path], path: Path) -> None:
    """Keep one deterministic, preferably relative display path per file."""
    identity = _file_identity(path)
    previous = files.get(identity)

    if previous is None:
        files[identity] = path
        return
    ####

    path_is_absolute = path.is_absolute()
    previous_is_absolute = previous.is_absolute()

    is_preferred = (previous_is_absolute and not path_is_absolute) or (
        path_is_absolute == previous_is_absolute and os.fspath(path) < os.fspath(previous)
    )

    if is_preferred:
        files[identity] = path
    ####
####


def discover_python_files(
    paths: Iterable[Path],
    *,
    include_patterns: Iterable[str] = (),
    exclude_patterns: Iterable[str] = (),
    use_default_excludes: bool = True,
    include_stubs: bool = False,
    include_markdown: bool = False,
    respect_ignores: bool = True,
) -> DiscoveryResult:
    """Return sorted, unique files and any discovery errors.

    Recursive scans respect VCS ignores by default. Set ``respect_ignores=False`` to skip
    workspace detection and ignore rules. Explicit files bypass recursive exclusions.
    """
    files: dict[Path, Path] = {}
    errors: list[str] = []
    includes = tuple(include_patterns)
    patterns = tuple(exclude_patterns)
    for path in paths:
        try:
            if path.is_file():
                if not _is_supported_source_file(
                    path,
                    path.parent,
                    includes,
                    include_stubs,
                    include_markdown,
                ):
                    errors.append(f"{display_path(path)}: expected a supported source file or directory")
                else:
                    _remember_file(files, path)
                ####
                continue
            ####
            if path.is_symlink() and path.is_dir():
                continue
            ####
            if path.is_dir():
                resolved_path = path.resolve()
                if _is_generated_root(path, use_default_excludes) or _matches_pattern(
                    resolved_path, resolved_path, patterns
                ):
                    continue
                ####
                for discovered in _walk_python_files(
                    path,
                    errors,
                    includes,
                    patterns,
                    use_default_excludes,
                    include_stubs,
                    include_markdown,
                    respect_ignores,
                ):
                    _remember_file(files, discovered)
                ####
                continue
            ####
            errors.append(f"{display_path(path)}: path does not exist")
        except (IgnoreError, ValueError) as error:
            detail = _ignore_discovery_detail(error, path)
            errors.append(f"{display_path(path)}: ignore discovery failed: {detail}")
        except OSError as error:
            errors.append(f"{display_path(path)}: {error}")
        ####
    ####
    return DiscoveryResult(files=sorted(files.values()), errors=errors)
####


def python_files(
    paths: Iterable[Path],
    *,
    include_patterns: Iterable[str] = (),
    exclude_patterns: Iterable[str] = (),
    use_default_excludes: bool = True,
    include_stubs: bool = False,
    include_markdown: bool = False,
    respect_ignores: bool = True,
) -> list[Path]:
    """Return sorted, unique files using the same ignore rules as discover_python_files, discarding errors."""
    result = discover_python_files(
        paths,
        include_patterns=include_patterns,
        exclude_patterns=exclude_patterns,
        use_default_excludes=use_default_excludes,
        include_stubs=include_stubs,
        include_markdown=include_markdown,
        respect_ignores=respect_ignores,
    )
    return result.files
####
