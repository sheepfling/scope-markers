"""Build and evaluate scope boundary candidates."""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import dataclass

from ._errors import ScopeMarkersError
from ._policy import BoundaryKind, MarkerPolicy, PolicyDecision
from ._syntax import (
    COMPOUND_STATEMENTS,
    FUNCTION_STATEMENTS,
    build_parent_map,
    compound_boundary,
    compound_header_lines,
    compound_nodes,
    find_clause_header_lines,
    find_insertion_index,
    find_next_elif,
    header_indentation_width,
    ignored_rows,
    inline_suite_header_lines,
    is_stub_function,
    leading_whitespace,
    match_case_boundary,
    measure_indentation,
)
from ._types import ScopeBoundary


@dataclass(frozen=True, slots=True)
class _BoundaryCandidate:
    """A policy-independent analyzed marker insertion candidate."""

    owner: ast.AST
    block_end_line: int
    kind: BoundaryKind
    boundary: ScopeBoundary
    span_lines: int
    suite_line_counts: tuple[int, ...]
    suite_statement_counts: tuple[int, ...]
    clause_count: int
    depth: int
    facts: frozenset[str]
    inline_suite: bool
####


PhysicalBoundaryIdentity = tuple[int, str]
_CandidateIdentity = tuple[BoundaryKind, int, str]


def identify_boundary(candidate: _BoundaryCandidate) -> PhysicalBoundaryIdentity:
    """Identify the rendered insertion point, independent of candidate kind."""
    return (candidate.boundary.index, candidate.boundary.indentation)
####


def identify_candidate(candidate: _BoundaryCandidate) -> _CandidateIdentity:
    """Identify a logical candidate without collapsing different boundary kinds."""
    index, indentation = identify_boundary(candidate)
    return (candidate.kind, index, indentation)
####


def _is_clause_candidate(candidate: _BoundaryCandidate) -> bool:
    """Return whether a candidate represents one internal suite or clause."""
    return candidate.kind.value.startswith("clause.")
####


def _is_statement_candidate(candidate: _BoundaryCandidate) -> bool:
    """Return whether a candidate represents a complete compound statement."""
    return candidate.kind.value.startswith("statement.")
####


def _directive_candidate_sort_key(
    candidate: _BoundaryCandidate,
) -> tuple[int, int, int, str]:
    """Sort by one-based header line, clause flag, zero-based insertion index and boundary kind.

    The flag is zero for a complete statement so it precedes a clause with the same header.
    """
    return (
        candidate.boundary.line_number,
        1 if _is_clause_candidate(candidate) else 0,
        candidate.boundary.index,
        str(candidate.kind),
    )
####


def _next_directive_candidate(candidates: Sequence[_BoundaryCandidate], row: int) -> _BoundaryCandidate | None:
    """Return the next semantic boundary after a source directive row."""
    return next(
        (candidate for candidate in candidates if candidate.boundary.line_number > row),
        None,
    )
####


def scope_boundaries(
    tree: ast.AST,
    lines: Sequence[str],
    *,
    policy: MarkerPolicy,
) -> list[ScopeBoundary]:
    """Return policy-selected marker locations in candidate order, keeping each physical boundary once."""
    boundaries: list[ScopeBoundary] = []
    seen: set[PhysicalBoundaryIdentity] = set()
    candidates = boundary_candidates(tree, lines)
    ignored = ignored_candidate_identities(candidates, lines, policy, build_parent_map(tree))
    for candidate in candidates:
        physical_identity = identify_boundary(candidate)
        if identify_candidate(candidate) in ignored or not decide_candidate(candidate, policy).allowed:
            continue
        ####
        if physical_identity not in seen:
            seen.add(physical_identity)
            boundaries.append(candidate.boundary)
        ####
    ####
    return boundaries
####


def ignored_candidate_identities(
    candidates: Sequence[_BoundaryCandidate],
    lines: Sequence[str],
    policy: MarkerPolicy,
    parents: Mapping[int, ast.AST],
) -> set[_CandidateIdentity]:
    """Return identities of selected candidates suppressed by next-boundary or next-block directives."""
    directives = ignored_rows(lines)
    if not directives.next_boundary and not directives.next_block:
        return set()
    ####
    selected = sorted(
        (candidate for candidate in candidates if decide_candidate(candidate, policy).allowed),
        key=_directive_candidate_sort_key,
    )
    ignored: set[_CandidateIdentity] = set()
    for row in sorted(directives.next_boundary):
        target = _next_directive_candidate(selected, row)
        if target is not None:
            ignored.add(identify_candidate(target))
        ####
    ####
    for row in sorted(directives.next_block):
        target = _next_directive_candidate(selected, row)
        if target is None:
            continue
        ####
        for candidate in selected:
            if _is_clause_candidate(target):
                if not (target.boundary.line_number <= candidate.boundary.line_number <= target.block_end_line):
                    continue
                ####
                if _is_statement_candidate(candidate) and id(candidate.owner) == id(target.owner):
                    continue
                ####
                ignored.add(identify_candidate(candidate))
                continue
            ####
            owner: ast.AST | None = candidate.owner
            while owner is not None:
                if id(owner) == id(target.owner):
                    ignored.add(identify_candidate(candidate))
                    break
                ####
                owner = parents.get(id(owner))
            ####
        ####
    ####
    return ignored
####


def boundary_candidates(tree: ast.AST, lines: Sequence[str]) -> list[_BoundaryCandidate]:
    """Return unfiltered boundaries grouped by compound statement, clause and match case, in that order."""
    parents = build_parent_map(tree)
    nodes = compound_nodes(tree, lines)
    clause_header_lines = find_clause_header_lines(lines)
    case_header_lines = clause_header_lines["case"]
    inline_headers = inline_suite_header_lines("".join(lines), compound_header_lines(tree, clause_header_lines))
    candidates = [_compound_candidate(node, lines, parents, inline_headers) for node in nodes]
    for node in nodes:
        candidates.extend(
            _clause_candidates(
                node,
                lines,
                parents,
                clause_header_lines,
                inline_headers,
            )
        )
    ####
    for match in (node for node in nodes if isinstance(node, ast.Match)):
        match_depth = _candidate_depth(match, parents)
        case_facts = _candidate_facts(match, parents, lines, match_depth + 1)
        for index, case in enumerate(match.cases):
            candidate = _case_candidate(
                case,
                lines,
                case_header_lines,
                inline_headers,
                match_depth + 1,
                case_facts,
                index == len(match.cases) - 1,
            )
            if candidate is not None:
                candidates.append(candidate)
            ####
        ####
    ####
    return candidates
####


def decide_candidate(candidate: _BoundaryCandidate, policy: MarkerPolicy) -> PolicyDecision:
    return policy.decision(
        candidate.kind,
        span_lines=candidate.span_lines,
        suite_line_counts=candidate.suite_line_counts,
        suite_statement_counts=candidate.suite_statement_counts,
        clause_count=candidate.clause_count,
        depth=candidate.depth,
        facts=candidate.facts,
        inline_suite=candidate.inline_suite,
    )
####


def _clause_boundary(suite: Sequence[ast.stmt], lines: Sequence[str], header_line: int) -> ScopeBoundary:
    if not suite or not 1 <= header_line <= len(lines):
        raise ScopeMarkersError("compound clause has an invalid source location")
    ####
    indentation = leading_whitespace(lines[header_line - 1])
    width = measure_indentation(indentation)
    return ScopeBoundary(
        index=find_insertion_index(lines, suite[-1], width),
        indentation=indentation,
        indentation_width=width,
        line_number=header_line,
    )
####


def _compound_kind(node: ast.stmt, parents: Mapping[int, ast.AST]) -> BoundaryKind:
    match node:
        case ast.FunctionDef() | ast.AsyncFunctionDef():
            if isinstance(parents.get(id(node)), ast.ClassDef):
                return BoundaryKind.STATEMENT_METHOD
            ####
            return BoundaryKind.STATEMENT_FUNCTION
        case ast.ClassDef():
            return BoundaryKind.STATEMENT_CLASS
        case ast.If():
            return BoundaryKind.STATEMENT_IF
        case ast.For() | ast.AsyncFor():
            return BoundaryKind.STATEMENT_FOR
        case ast.While():
            return BoundaryKind.STATEMENT_WHILE
        case ast.With() | ast.AsyncWith():
            return BoundaryKind.STATEMENT_WITH
        case ast.Try() | ast.TryStar():
            return BoundaryKind.STATEMENT_TRY
        case ast.Match():
            return BoundaryKind.STATEMENT_MATCH
        case _:
            raise ScopeMarkersError(f"unsupported compound statement: {type(node).__name__}")
        ####
    ####
####


def _if_suites(node: ast.If, parents: Mapping[int, ast.AST], lines: Sequence[str]) -> tuple[Sequence[ast.stmt], ...]:
    """Return the if, elif and optional else bodies in source order, one statement sequence per branch."""
    suites: list[Sequence[ast.stmt]] = [node.body]
    current = node
    while (next_elif := find_next_elif(current, parents, lines)) is not None:
        current = next_elif
        suites.append(current.body)
    ####
    if current.orelse:
        suites.append(current.orelse)
    ####
    return tuple(suites)
####


def _owned_suites(
    node: ast.stmt, parents: Mapping[int, ast.AST], lines: Sequence[str]
) -> tuple[Sequence[ast.stmt], ...]:
    """Return the nonempty bodies directly owned by the statement, one sequence per suite in source order."""
    match node:
        case ast.If():
            return _if_suites(node, parents, lines)
        case ast.For() | ast.AsyncFor() | ast.While():
            return tuple(suite for suite in (node.body, node.orelse) if suite)
        case ast.Try() | ast.TryStar():
            suites = (node.body, *(handler.body for handler in node.handlers), node.orelse, node.finalbody)
            return tuple(suite for suite in suites if suite)
        case ast.Match():
            return tuple(case.body for case in node.cases if case.body)
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef() | ast.With() | ast.AsyncWith():
            return (node.body,) if node.body else ()
        case _:
            return ()
        ####
    ####
####


def _suite_line_count(suite: Sequence[ast.stmt]) -> int:
    if not suite:
        return 0
    ####
    start = suite[0].lineno
    end = suite[-1].end_lineno
    return max(1, (end if end is not None else start) - start + 1)
####


def _ancestor_nodes(node: ast.AST, parents: Mapping[int, ast.AST]) -> Iterator[ast.AST]:
    parent = parents.get(id(node))
    while parent is not None:
        yield parent
        parent = parents.get(id(parent))
    ####
####


def _candidate_depth(node: ast.AST, parents: Mapping[int, ast.AST]) -> int:
    return sum(isinstance(parent, COMPOUND_STATEMENTS) for parent in _ancestor_nodes(node, parents))
####


def _candidate_facts(
    node: ast.stmt,
    parents: Mapping[int, ast.AST],
    lines: Sequence[str],
    depth: int,
) -> frozenset[str]:
    """Return the names of all policy predicates satisfied by this statement and its context."""
    facts: set[str] = set()
    ancestors = tuple(_ancestor_nodes(node, parents))
    if isinstance(parents.get(id(node)), ast.Module):
        facts.add("module-level")
    ####
    if any(isinstance(ancestor, ast.ClassDef) for ancestor in ancestors):
        facts.add("class-level")
    ####
    if any(isinstance(ancestor, FUNCTION_STATEMENTS) for ancestor in ancestors):
        facts.add("function-level")
    ####
    if depth:
        facts.add("nested")
    ####
    if is_stub_function(node):
        facts.add("stub")
    ####
    match node:
        case ast.If():
            current = node
            while (next_elif := find_next_elif(current, parents, lines)) is not None:
                current = next_elif
            ####
            if current is not node:
                facts.add("has-elif")
            ####
            if current.orelse:
                facts.add("has-else")
            ####
        case ast.Try() | ast.TryStar():
            if len(node.handlers) > 1:
                facts.add("multiple-handlers")
            ####
            if node.finalbody:
                facts.add("has-finally")
            ####
        case ast.Match() if len(node.cases) > 1:
            facts.add("multiple-cases")
        case _:
            pass
        ####
    ####
    return frozenset(facts)
####


def _compound_candidate(
    node: ast.stmt,
    lines: Sequence[str],
    parents: Mapping[int, ast.AST],
    inline_headers: Set[int],
) -> _BoundaryCandidate:
    suites = _owned_suites(node, parents, lines)
    boundary = compound_boundary(node, lines)
    end_line = node.end_lineno if node.end_lineno is not None else node.lineno
    depth = _candidate_depth(node, parents)
    return _BoundaryCandidate(
        owner=node,
        block_end_line=end_line,
        kind=_compound_kind(node, parents),
        boundary=boundary,
        span_lines=max(1, end_line - node.lineno + 1),
        suite_line_counts=tuple(_suite_line_count(suite) for suite in suites),
        suite_statement_counts=tuple(len(suite) for suite in suites),
        clause_count=len(suites),
        depth=depth,
        facts=_candidate_facts(node, parents, lines, depth),
        inline_suite=any(suite and suite[0].lineno in inline_headers for suite in suites),
    )
####


def _case_candidate(
    case: ast.match_case,
    lines: Sequence[str],
    case_header_lines: Sequence[int],
    inline_headers: Set[int],
    depth: int,
    facts: frozenset[str],
    is_final_case: bool,
) -> _BoundaryCandidate | None:
    boundary = match_case_boundary(case, lines, case_header_lines)
    if boundary is None or not case.body:
        return None
    ####
    end_line = case.body[-1].end_lineno or case.body[-1].lineno
    case_facts: frozenset[str] = facts | (frozenset[str](("final-case",)) if is_final_case else frozenset[str]())
    return _BoundaryCandidate(
        owner=case,
        block_end_line=end_line,
        kind=BoundaryKind.CLAUSE_MATCH_CASE,
        boundary=boundary,
        span_lines=max(1, end_line - boundary.line_number + 1),
        suite_line_counts=(_suite_line_count(case.body),),
        suite_statement_counts=(len(case.body),),
        clause_count=1,
        depth=depth,
        facts=case_facts,
        inline_suite=case.body[0].lineno in inline_headers,
    )
####


def _clause_header_line(
    keyword: str,
    suite: Sequence[ast.stmt],
    owner: ast.stmt,
    lines: Sequence[str],
    headers: Mapping[str, Sequence[int]],
) -> int:
    if not suite:
        raise ScopeMarkersError(f"{keyword} clause has no body")
    ####
    owner_width = header_indentation_width(owner, lines)
    if owner_width is None:
        raise ScopeMarkersError(f"{keyword} clause has an invalid source location")
    ####
    for line_number in reversed(headers[keyword]):
        if line_number < owner.lineno:
            break
        ####
        if line_number > suite[0].lineno:
            continue
        ####
        if measure_indentation(leading_whitespace(lines[line_number - 1])) == owner_width:
            return line_number
        ####
    ####
    raise ScopeMarkersError(f"{keyword} clause has no header")
####


def _clause_candidate(
    kind: BoundaryKind,
    owner: ast.AST,
    suite: Sequence[ast.stmt],
    lines: Sequence[str],
    header_line: int,
    depth: int,
    facts: frozenset[str],
    inline_headers: Set[int],
) -> _BoundaryCandidate:
    boundary = _clause_boundary(suite, lines, header_line)
    end_line = suite[-1].end_lineno or suite[-1].lineno
    return _BoundaryCandidate(
        owner=owner,
        block_end_line=end_line,
        kind=kind,
        boundary=boundary,
        span_lines=max(1, end_line - header_line + 1),
        suite_line_counts=(_suite_line_count(suite),),
        suite_statement_counts=(len(suite),),
        clause_count=1,
        depth=depth,
        facts=facts,
        inline_suite=suite[0].lineno in inline_headers,
    )
####


def _if_clause_candidates(
    node: ast.If,
    lines: Sequence[str],
    parents: Mapping[int, ast.AST],
    headers: Mapping[str, Sequence[int]],
    inline_headers: Set[int],
) -> list[_BoundaryCandidate]:
    """Return body boundaries for the if, elif and optional else arms in source order."""
    depth = _candidate_depth(node, parents) + 1
    facts = _candidate_facts(node, parents, lines, depth)
    candidates = [
        _clause_candidate(
            BoundaryKind.CLAUSE_IF_BODY,
            node,
            node.body,
            lines,
            node.lineno,
            depth,
            facts,
            inline_headers,
        )
    ]
    current = node
    while (next_elif := find_next_elif(current, parents, lines)) is not None:
        current = next_elif
        candidates.append(
            _clause_candidate(
                BoundaryKind.CLAUSE_IF_ELIF,
                node,
                current.body,
                lines,
                current.lineno,
                depth,
                facts,
                inline_headers,
            )
        )
    ####
    if current.orelse:
        candidates.append(
            _clause_candidate(
                BoundaryKind.CLAUSE_IF_ELSE,
                node,
                current.orelse,
                lines,
                _clause_header_line("else", current.orelse, node, lines, headers),
                depth,
                facts,
                inline_headers,
            )
        )
    ####
    return candidates
####


def _loop_clause_candidates(
    node: ast.For | ast.AsyncFor | ast.While,
    lines: Sequence[str],
    parents: Mapping[int, ast.AST],
    headers: Mapping[str, Sequence[int]],
    inline_headers: Set[int],
) -> list[_BoundaryCandidate]:
    """Return the loop body boundary followed by the optional else boundary."""
    depth = _candidate_depth(node, parents) + 1
    facts = _candidate_facts(node, parents, lines, depth)
    body_kind, else_kind = (
        (BoundaryKind.CLAUSE_FOR_BODY, BoundaryKind.CLAUSE_FOR_ELSE)
        if isinstance(node, (ast.For, ast.AsyncFor))
        else (BoundaryKind.CLAUSE_WHILE_BODY, BoundaryKind.CLAUSE_WHILE_ELSE)
    )
    candidates = [
        _clause_candidate(
            body_kind,
            node,
            node.body,
            lines,
            node.lineno,
            depth,
            facts,
            inline_headers,
        )
    ]
    if node.orelse:
        candidates.append(
            _clause_candidate(
                else_kind,
                node,
                node.orelse,
                lines,
                _clause_header_line("else", node.orelse, node, lines, headers),
                depth,
                facts,
                inline_headers,
            )
        )
    ####
    return candidates
####


def _try_clause_candidates(
    node: ast.Try | ast.TryStar,
    lines: Sequence[str],
    parents: Mapping[int, ast.AST],
    headers: Mapping[str, Sequence[int]],
    inline_headers: Set[int],
) -> list[_BoundaryCandidate]:
    """Return boundaries for the try body, handlers and optional else and finally suites in source order."""
    depth = _candidate_depth(node, parents) + 1
    facts = _candidate_facts(node, parents, lines, depth)
    candidates = [
        _clause_candidate(
            BoundaryKind.CLAUSE_TRY_BODY,
            node,
            node.body,
            lines,
            node.lineno,
            depth,
            facts,
            inline_headers,
        )
    ]
    for handler in node.handlers:
        candidates.append(
            _clause_candidate(
                BoundaryKind.CLAUSE_TRY_EXCEPT,
                node,
                handler.body,
                lines,
                _clause_header_line("except", handler.body, node, lines, headers),
                depth,
                facts,
                inline_headers,
            )
        )
    ####
    if node.orelse:
        candidates.append(
            _clause_candidate(
                BoundaryKind.CLAUSE_TRY_ELSE,
                node,
                node.orelse,
                lines,
                _clause_header_line("else", node.orelse, node, lines, headers),
                depth,
                facts,
                inline_headers,
            )
        )
    ####
    if node.finalbody:
        candidates.append(
            _clause_candidate(
                BoundaryKind.CLAUSE_TRY_FINALLY,
                node,
                node.finalbody,
                lines,
                _clause_header_line("finally", node.finalbody, node, lines, headers),
                depth,
                facts,
                inline_headers,
            )
        )
    ####
    return candidates
####


def _clause_candidates(
    node: ast.stmt,
    lines: Sequence[str],
    parents: Mapping[int, ast.AST],
    headers: Mapping[str, Sequence[int]],
    inline_headers: Set[int],
) -> list[_BoundaryCandidate]:
    """Return clause boundaries in source order, or an empty list for statements without supported clauses."""
    match node:
        case ast.If():
            return _if_clause_candidates(node, lines, parents, headers, inline_headers)
        case ast.For() | ast.AsyncFor() | ast.While():
            return _loop_clause_candidates(node, lines, parents, headers, inline_headers)
        case ast.Try() | ast.TryStar():
            return _try_clause_candidates(node, lines, parents, headers, inline_headers)
        case _:
            return []
        ####
    ####
####
