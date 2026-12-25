#!/usr/bin/env python3
"""Check or insert standalone ``####`` comments at Python scope boundaries."""

from __future__ import annotations

import ast
from dataclasses import replace
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path
from typing import NamedTuple

from ._boundaries import (
    PhysicalBoundaryIdentity,
    boundary_candidates,
    decide_candidate,
    identify_boundary,
    identify_candidate,
    ignored_candidate_identities,
    scope_boundaries,
)
from ._errors import FILE_PROCESSING_ERRORS, ScopeMarkersError, format_error
from ._policy import BoundaryKind, MarkerPolicy, PolicyDecision, statements_policy
from ._source import physical_lines, read_source, write_atomic
from ._syntax import (
    ast_equivalent,
    build_parent_map,
    choose_newline,
    detect_marker_style,
    has_file_scope_opt_out,
    line_ending_of,
    newline_for_insertion,
    reindent_source,
    strip_markers,
    without_markers,
)
from ._types import BoundaryExplanation, FileInspection, ProcessingResult, ScopeBoundary

try:
    __version__ = package_version("scope-markers")
except PackageNotFoundError:
    __version__ = "0+unknown"
####


class PreparedSource(NamedTuple):
    """Normalized input and the parsed, marker-free representation used for analysis."""

    source: str
    clean_source: str
    tree: ast.AST
    lines: list[str]
    marker: str
    policy: MarkerPolicy
####


def format_source(
    source: str,
    *,
    filename: str = "<unknown>",
    mark_stubs: bool = False,
    indent_width: int | None = None,
    policy: MarkerPolicy | None = None,
) -> str:
    """Return source with canonical markers after supported compound statements."""
    if has_file_scope_opt_out(physical_lines(source)):
        return source
    ####
    prepared = _prepare_source(
        source,
        filename=filename,
        mark_stubs=mark_stubs,
        indent_width=indent_width,
        policy=policy,
    )
    lines = prepared.lines
    default_newline = choose_newline(prepared.clean_source or prepared.source)
    insertions: dict[int, list[ScopeBoundary]] = {}
    for boundary in scope_boundaries(prepared.tree, lines, policy=prepared.policy):
        insertions.setdefault(boundary.index, []).append(boundary)
    ####
    for index in sorted(insertions, reverse=True):
        newline = newline_for_insertion(lines, index, default_newline)
        if index > 0 and line_ending_of(lines[index - 1]) is None:
            lines[index - 1] += newline
        ####
        ordered = sorted(
            insertions[index],
            key=lambda candidate: (candidate.indentation_width, candidate.line_number),
            reverse=True,
        )
        markers = [f"{boundary.indentation}{prepared.marker}{newline}" for boundary in ordered]
        lines[index:index] = markers
    ####
    formatted = "".join(lines)
    formatted_tree = ast.parse(formatted, filename=filename)
    if not ast_equivalent(formatted_tree, prepared.tree):
        raise ScopeMarkersError("scope-marker formatting changed the Python AST")
    ####
    return formatted
####


def explain_source(
    source: str,
    *,
    filename: str = "<unknown>",
    mark_stubs: bool = False,
    indent_width: int | None = None,
    policy: MarkerPolicy | None = None,
) -> tuple[BoundaryExplanation, ...]:
    """Explain every candidate boundary for an in-memory Python source string."""
    if has_file_scope_opt_out(physical_lines(source)):
        return ()
    ####
    prepared = _prepare_source(
        source,
        filename=filename,
        mark_stubs=mark_stubs,
        indent_width=indent_width,
        policy=policy,
    )
    explanations: list[BoundaryExplanation] = []
    selected: dict[PhysicalBoundaryIdentity, BoundaryKind] = {}
    candidates = boundary_candidates(prepared.tree, prepared.lines)
    ignored = ignored_candidate_identities(candidates, prepared.lines, prepared.policy, build_parent_map(prepared.tree))
    for candidate in candidates:
        decision = decide_candidate(candidate, prepared.policy)
        physical_identity = identify_boundary(candidate)
        if identify_candidate(candidate) in ignored:
            decision = PolicyDecision(False, "ignored by source directive")
        ####
        will_mark = decision.allowed and physical_identity not in selected
        reason = decision.reason
        if decision.allowed and not will_mark:
            reason = f"duplicates selected {selected[physical_identity]} boundary"
        elif will_mark:
            selected[physical_identity] = candidate.kind
        ####
        explanations.append(
            BoundaryExplanation(
                kind=candidate.kind,
                line_number=candidate.boundary.line_number,
                insertion_line=candidate.boundary.index + 1,
                will_mark=will_mark,
                reason=reason,
            )
        )
    ####
    return tuple(explanations)
####


def _prepare_source(
    source: str,
    *,
    filename: str,
    mark_stubs: bool,
    indent_width: int | None,
    policy: MarkerPolicy | None,
) -> PreparedSource:
    if indent_width is not None:
        source = reindent_source(source, indent_width)
    ####
    marker = detect_marker_style(source)
    clean_source = without_markers(source, marker)
    tree = ast.parse(clean_source, filename=filename)
    lines = physical_lines(clean_source)
    effective_policy = policy or statements_policy(mark_stubs=mark_stubs)
    if mark_stubs and policy is not None and policy.stub_policy == "skip":
        effective_policy = replace(policy, stub_policy="mark")
    ####
    return PreparedSource(
        source=source, clean_source=clean_source, tree=tree, lines=lines, marker=marker, policy=effective_policy
    )
####


def inspect_file(
    path: Path,
    *,
    mark_stubs: bool = False,
    indent_width: int | None = None,
    policy: MarkerPolicy | None = None,
) -> FileInspection:
    """Read and canonicalize one Python file without modifying it."""
    decoded = read_source(path)
    formatted = format_source(
        decoded.source,
        filename=str(path),
        mark_stubs=mark_stubs,
        indent_width=indent_width,
        policy=policy,
    )
    return FileInspection(path=path, source=decoded.source, formatted=formatted, encoding=decoded.encoding)
####


def explain_file(
    path: Path,
    *,
    mark_stubs: bool = False,
    indent_width: int | None = None,
    policy: MarkerPolicy | None = None,
) -> tuple[BoundaryExplanation, ...]:
    """Read one Python file and explain every marker-boundary decision."""
    decoded = read_source(path)
    return explain_source(
        decoded.source,
        filename=str(path),
        mark_stubs=mark_stubs,
        indent_width=indent_width,
        policy=policy,
    )
####


def inspect_stripped_file(path: Path) -> FileInspection:
    """Read one file and prepare an inspection that removes scope markers."""
    decoded = read_source(path)
    return FileInspection(
        path=path,
        source=decoded.source,
        formatted=strip_markers(decoded.source),
        encoding=decoded.encoding,
    )
####


def process_file(
    path: Path,
    *,
    fix: bool,
    mark_stubs: bool = False,
    indent_width: int | None = None,
    policy: MarkerPolicy | None = None,
) -> ProcessingResult:
    """Check or fix one file and return a ``ProcessingResult`` with ``changed`` and ``error``."""
    try:
        inspection = inspect_file(
            path,
            mark_stubs=mark_stubs,
            indent_width=indent_width,
            policy=policy,
        )
        if inspection.changed and fix:
            write_atomic(path, inspection.formatted.encode(inspection.encoding))
        ####
    except FILE_PROCESSING_ERRORS as error:
        return ProcessingResult(changed=False, error=format_error(path, error))
    ####
    return ProcessingResult(changed=inspection.changed, error=None)
####


def strip_file(path: Path, *, fix: bool) -> ProcessingResult:
    """Check or strip standalone markers and return a ``ProcessingResult``."""
    try:
        inspection = inspect_stripped_file(path)
        if inspection.changed and fix:
            write_atomic(path, inspection.formatted.encode(inspection.encoding))
        ####
    except FILE_PROCESSING_ERRORS as error:
        return ProcessingResult(changed=False, error=format_error(path, error))
    ####
    return ProcessingResult(changed=inspection.changed, error=None)
####
