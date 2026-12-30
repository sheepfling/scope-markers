"""Apply ``.gitignore`` files between a bound root and a scan directory."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from os import PathLike
from pathlib import Path
from typing import ClassVar, NamedTuple

from ignore_walk import IgnoreDecision, IgnorePolicy
from ignore_walk.git import GitIgnoreError, GitIgnoreSpec, GitPortablePolicy, RegexMatcher, parse_gitignore

_MATCHER = RegexMatcher()


class IgnoreMatch(NamedTuple):
    """Winning ``.gitignore`` match for one path.

    ``ignored`` is true when the effective rule excludes the path. ``source`` is
    the diagnostic label of the matching file, such as
    ``repository .gitignore /proj/.gitignore``, or ``None`` when no rule matched.
    ``pattern`` is the matching rule text, or ``None`` when no rule matched.
    ``line`` is the one-based line of that rule, or ``None`` when no rule matched.
    When ``source`` is ``None``, ``ignored`` is false and ``pattern`` and ``line``
    are also ``None``.
    """

    ignored: bool
    source: str | None
    pattern: str | None
    line: int | None
####


def _resolved_directory(path: Path, *, description: str) -> Path:
    """Return the resolved directory for ``path`` or raise ``ValueError``."""
    try:
        resolved = path.expanduser().resolve()
    except OSError as error:
        raise ValueError(f"{description} cannot be resolved: {path}: {error}") from error
    ####
    if not resolved.exists():
        raise ValueError(f"{description} does not exist: {resolved}")
    ####
    if not resolved.is_dir():
        raise ValueError(f"{description} is not a directory: {resolved}")
    ####
    return resolved
####


def resolve_ignore_root(path: Path) -> Path:
    """Return the resolved ignore-root directory.

    Relative paths are interpreted from the current working directory. The result
    follows symlinks so later containment checks use one canonical directory.
    """
    return _resolved_directory(path, description="ignore root")
####


def path_is_within(path: Path, root: Path) -> bool:
    """Return whether ``path`` is ``root`` or a descendant after resolving both.

    Resolution follows symlinks. On Windows the comparison is case-insensitive and
    paths on different drives are outside the root.
    """
    try:
        resolved_path = path.expanduser().resolve()
        resolved_root = root.expanduser().resolve()
    except OSError:
        return False
    ####
    return resolved_path == resolved_root or resolved_path.is_relative_to(resolved_root)
####


class BoundedGitIgnorePolicy(IgnorePolicy):
    """Honour ``.gitignore`` files from a bound root down through a scan root.

    Workspace markers, Git clients, ``info/exclude`` and user-global excludes are
    ignored. A missing ``.gitignore`` is skipped. An unreadable or invalid file
    raises ``GitIgnoreError`` so callers can fail without writing.
    """

    capabilities: ClassVar = GitPortablePolicy.capabilities

    def __init__(self, scan_root: Path, ignore_root: Path) -> None:
        """Bind ignore evaluation to ``scan_root`` while reading rules from ``ignore_root``."""
        self.root = scan_root.expanduser().resolve()
        self._ignore_root = ignore_root.expanduser().resolve()
        if not path_is_within(self.root, self._ignore_root):
            raise ValueError(f"scan directory {self.root} is outside ignore root {self._ignore_root}")
        ####
        self._specs: dict[Path, tuple[GitIgnoreSpec, str] | None] = {}
    ####

    def resolve_target(self, target: str | PathLike[str]) -> Path:
        """Resolve a target through symlinks and reject paths outside the scan root."""
        target_path = Path(target).expanduser()
        if not target_path.is_absolute():
            target_path = self.root / target_path
        ####
        try:
            target_path = target_path.resolve()
        except OSError as error:
            raise GitIgnoreError(f"unable to resolve Git-ignore target: {error}") from error
        ####
        if not path_is_within(target_path, self.root):
            raise ValueError(f"target must be inside scan root: {target_path}")
        ####
        return target_path
    ####

    def explain(self, target: str | PathLike[str]) -> IgnoreDecision:
        """Return whether nested ``.gitignore`` rules exclude one target."""
        resolved = self.resolve_target(target)
        match = self._match_target(resolved)
        if match.source is None:
            return IgnoreDecision(
                path=resolved,
                ignored=False,
                scheme=self.scheme,
                reason="no-matching-rule",
                discovery_complete=True,
            )
        ####
        return IgnoreDecision(
            path=resolved,
            ignored=match.ignored,
            scheme=self.scheme,
            source=match.source,
            pattern=match.pattern,
            line=match.line,
            reason="matched-rule",
            discovery_complete=True,
        )
    ####

    def iter_explain(
        self, targets: Iterable[str | PathLike[str]], *, batch_size: int = 256
    ) -> Iterator[IgnoreDecision]:
        """Yield ignore decisions in input order.

        ``batch_size`` is accepted for interface compatibility and does not change
        the portable evaluation.
        """
        del batch_size
        for target in targets:
            yield self.explain(target)
        ####
    ####

    def can_prune_ignored_directory(self, target: Path, decision: IgnoreDecision) -> bool:
        """Skip an ignored directory: Git cannot re-include a file under an excluded parent."""
        del target
        return decision.ignored
    ####

    def _match_target(self, target: Path) -> IgnoreMatch:
        """Return the winning ignore match for ``target``.

        A parent directory that is ignored excludes the target. The returned
        match uses the same field meanings as ``IgnoreMatch``.
        """
        for directory in self._ancestors(target.parent):
            if directory == self._ignore_root:
                continue
            ####
            match = self._match_path(directory, is_directory=True)
            if match.ignored:
                return match
            ####
        ####
        return self._match_path(target, is_directory=target.is_dir())
    ####

    def _ancestors(self, start: Path) -> tuple[Path, ...]:
        """Return directories from the ignore root through ``start``, inclusive.

        The ignore root is first. ``start`` is last when it lies inside the root.
        """
        directories: list[Path] = []
        current = start
        while True:
            directories.append(current)
            if current == self._ignore_root or not path_is_within(current, self._ignore_root):
                break
            ####
            parent = current.parent
            if parent == current:
                break
            ####
            current = parent
        ####
        directories.reverse()
        return tuple(directories)
    ####

    def _match_path(self, path: Path, *, is_directory: bool) -> IgnoreMatch:
        """Return the last matching ``.gitignore`` rule for ``path``.

        Rules are applied from the ignore root down to the directory that contains
        ``path``. Later files override earlier ones. The returned match uses the
        same field meanings as ``IgnoreMatch``.
        """
        result = IgnoreMatch(ignored=False, source=None, pattern=None, line=None)
        for directory in self._ancestors(path.parent if path != self._ignore_root else path):
            loaded = self._load_spec(directory / ".gitignore")
            if loaded is None:
                continue
            ####
            spec, spec_source = loaded
            relative = path.relative_to(directory).as_posix()
            match = _MATCHER.match(spec, relative, source=spec_source, is_directory=is_directory)
            if match is not None:
                result = IgnoreMatch(
                    ignored=match.ignored,
                    source=match.source,
                    pattern=match.pattern,
                    line=match.line,
                )
            ####
        ####
        return result
    ####

    def _load_spec(self, path: Path) -> tuple[GitIgnoreSpec, str] | None:
        """Return the compiled ``.gitignore`` at ``path``.

        ``None`` means the file is absent or is a symlink, matching portable Git
        ignore loading. The pair is the compiled spec and its source label.
        """
        if path in self._specs:
            return self._specs[path]
        ####
        if path.is_symlink() or not path.is_file():
            self._specs[path] = None
            return None
        ####
        source = f"repository .gitignore {path}"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            spec = parse_gitignore(lines, source=source)
        except GitIgnoreError:
            raise
        except (OSError, UnicodeError) as error:
            raise GitIgnoreError(
                f"unable to read Git-ignore source: {path}: {error}",
                operation="read",
                path=path,
            ) from error
        ####
        loaded = (spec, source)
        self._specs[path] = loaded
        return loaded
    ####
####
