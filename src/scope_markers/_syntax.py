"""Analyze source tokens, indentation and Python syntax."""

from __future__ import annotations

import ast
import os
import sys
import tokenize
from bisect import bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
from typing import Final, NamedTuple, cast

from ._errors import ScopeMarkersError
from ._source import physical_lines
from ._types import ScopeBoundary

# ``####`` is the documented default. A file may instead establish another
# standalone run of two or more ``#`` characters as its local marker style.
MARKER: Final = "####"
MIN_MARKER_LENGTH: Final = 2
FUNCTION_STATEMENTS: Final = (ast.FunctionDef, ast.AsyncFunctionDef)
TRY_STATEMENTS: Final = (ast.Try, ast.TryStar)
COMPOUND_STATEMENTS: Final = (
    *FUNCTION_STATEMENTS,
    ast.ClassDef,
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    *TRY_STATEMENTS,
    ast.Match,
)


def _first_content_row(lines: Sequence[str]) -> int | None:
    return next(
        (row for row, line in enumerate(lines, start=1) if _line_body(line).strip()),
        None,
    )
####


def has_file_scope_opt_out(lines: Sequence[str]) -> bool:
    """Recognize the file opt-out lexically, without tokenizing the rest of the file."""
    first_content_row = _first_content_row(lines)
    if first_content_row is None:
        return False
    ####
    first_content = _line_body(lines[first_content_row - 1]).strip(" \t\f").casefold()
    return first_content == "# scope-markers: off"
####


class IgnoredRows(NamedTuple):
    """One-based directive line numbers grouped by the scope of suppression."""

    next_boundary: frozenset[int]
    next_block: frozenset[int]
####


def ignored_rows(lines: Sequence[str]) -> IgnoredRows:
    """Find single-boundary and recursive directives after the file opt-out check."""
    ignore_next_rows: set[int] = set()
    ignore_next_block_rows: set[int] = set()
    for token in _token_stream("".join(lines)):
        if token.type != tokenize.COMMENT:
            continue
        ####
        row, column = token.start
        if not 1 <= row <= len(lines):
            continue
        ####
        line = _line_body(lines[row - 1])
        if line[:column].strip(" \t\f") or line[token.end[1] :].strip(" \t\f"):
            continue
        ####
        directive = token.string.strip().casefold()
        if directive == "# scope-markers: ignore-next":
            ignore_next_rows.add(row)
        elif directive == "# scope-markers: ignore-next-block":
            ignore_next_block_rows.add(row)
        ####
    ####
    return IgnoredRows(
        next_boundary=frozenset(ignore_next_rows),
        next_block=frozenset(ignore_next_block_rows),
    )
####


def line_ending_of(line: str) -> str | None:
    if line.endswith("\r\n"):
        return "\r\n"
    ####
    if line.endswith("\n"):
        return "\n"
    ####
    if line.endswith("\r"):
        return "\r"
    ####
    return None
####


def _line_body(line: str) -> str:
    ending = line_ending_of(line)
    if ending is None:
        return line
    ####
    return line[: -len(ending)]
####


def choose_newline(source: str) -> str:
    counts = {"\r\n": 0, "\n": 0, "\r": 0}
    first_seen: dict[str, int] = {}
    for index, line in enumerate(physical_lines(source)):
        ending = line_ending_of(line)
        if ending is None:
            continue
        ####
        counts[ending] += 1
        first_seen.setdefault(ending, index)
    ####
    if not any(counts.values()):
        return os.linesep
    ####
    return max(
        counts,
        key=lambda line_ending: (
            counts[line_ending],
            -first_seen.get(line_ending, sys.maxsize),
        ),
    )
####


def newline_for_insertion(lines: Sequence[str], index: int, default: str) -> str:
    for neighbor in range(index - 1, -1, -1):
        ending = line_ending_of(lines[neighbor])
        if ending is not None:
            return ending
        ####
    ####
    for neighbor in range(index, len(lines)):
        ending = line_ending_of(lines[neighbor])
        if ending is not None:
            return ending
        ####
    ####
    return default
####


def leading_whitespace(line: str) -> str:
    index = 0
    while index < len(line) and line[index] in " \t\f":
        index += 1
    ####
    return line[:index]
####


def measure_indentation(indentation: str) -> int:
    """Return Python's visual indentation width for spaces, tabs, and form-feed characters."""
    width = 0
    for character in indentation:
        match character:
            case " ":
                width += 1
            case "\t":
                width = (width // 8 + 1) * 8
            case "\f":
                width = 0
            case _:
                continue
            ####
        ####
    ####
    return width
####


def _token_stream(source: str) -> Iterable[tokenize.TokenInfo]:
    """Tokenize source using LF records while preserving physical source rows."""
    source_lines = physical_lines(source)
    lines = iter(source_lines)

    def readline() -> str:
        line = next(lines, "")
        ending = line_ending_of(line)
        if ending is None:
            return line
        ####
        return f"{line[: -len(ending)]}\n"
    ####

    def tokens() -> Iterator[tokenize.TokenInfo]:
        try:
            yield from tokenize.generate_tokens(readline)
        except tokenize.TokenError as error:
            if error.args and error.args[0] == "EOF in multi-line statement":
                line_number = max(len(source_lines), 1)
                raise tokenize.TokenError("unexpected EOF in multi-line statement", (line_number, 0)) from error
            ####
            raise
        ####
    ####

    return tokens()
####


def _marker_styles_from_tokens(tokens: Iterable[tokenize.TokenInfo], lines: Sequence[str]) -> dict[str, set[int]]:
    """Map each standalone marker string to its set of zero-based indices in ``lines``.

    Keys contain only the hash characters, so indentation and trailing whitespace
    do not split occurrences of the same marker into separate sets.
    """
    marker_lines: dict[str, set[int]] = {}
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        ####
        marker = token.string.rstrip(" \t\f")
        if len(marker) < MIN_MARKER_LENGTH or set(marker) != {"#"}:
            continue
        ####
        row = token.start[0]
        if 1 <= row <= len(lines) and _line_body(lines[row - 1]).strip(" \t\f") == marker:
            marker_lines.setdefault(marker, set()).add(row - 1)
        ####
    ####
    return marker_lines
####


def _indentation_safe_source(source: str) -> str:
    """Make indentation recoverable for lexical comment scanning."""
    levels = [0]
    normalized: list[str] = []
    for line in physical_lines(source):
        body = _line_body(line)
        prefix_length = len(body) - len(body.lstrip(" \t\f"))
        if not body.strip(" \t\f"):
            normalized.append(line)
            continue
        ####
        width = measure_indentation(body[:prefix_length])
        if width > levels[-1]:
            levels.append(width)
        elif width in levels:
            levels = levels[: levels.index(width) + 1]
        else:
            width = max(level for level in levels if level < width)
            levels = levels[: levels.index(width) + 1]
        ####
        ending = line_ending_of(line) or ""
        normalized.append(" " * width + body[prefix_length:] + ending)
    ####
    return "".join(normalized)
####


def _standalone_marker_lines(source: str, marker: str) -> set[int]:
    """Return zero-based physical line indices where ``marker`` appears alone."""
    return _standalone_marker_styles(source).get(marker, set())
####


def _standalone_marker_styles(source: str) -> dict[str, set[int]]:
    """Map each standalone run of hashes to its set of zero-based physical line indices.

    For example, ``{"##": {0, 3}}`` means the first and fourth lines contain only
    the marker ``##`` apart from whitespace. Only observed styles have entries.
    """
    lines = physical_lines(source)
    try:
        return _marker_styles_from_tokens(_token_stream(source), lines)
    except IndentationError:
        return _marker_styles_from_tokens(_token_stream(_indentation_safe_source(source)), lines)
    ####
####


def detect_marker_style(source: str) -> str:
    styles = set(_standalone_marker_styles(source))
    if len(styles) > 1:
        found = ", ".join(sorted(styles))
        raise ScopeMarkersError(
            f"conflicting standalone marker styles: {found}; "
            "keep one marker style per file or remove the conflicting markers"
        )
    ####
    return next(iter(styles), MARKER)
####


def without_markers(source: str, marker: str) -> str:
    marker_lines = _standalone_marker_lines(source, marker)
    if not marker_lines:
        return source
    ####
    lines = physical_lines(source)
    return "".join(line for index, line in enumerate(lines) if index not in marker_lines)
####


def strip_markers(source: str) -> str:
    """Remove every standalone recognized scope-marker comment from source."""
    marker_lines = {line_number for lines in _standalone_marker_styles(source).values() for line_number in lines}
    if not marker_lines:
        return source
    ####
    lines = physical_lines(source)
    return "".join(line for index, line in enumerate(lines) if index not in marker_lines)
####


def build_parent_map(tree: ast.AST) -> dict[int, ast.AST]:
    """Map ``id(child)`` to its immediate parent node, omitting the root."""
    parents: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
        ####
    ####
    return parents
####


def header_indentation_width(node: ast.stmt, lines: Sequence[str]) -> int | None:
    """Return a header's effective Python indentation when it is available."""
    if not 1 <= node.lineno <= len(lines):
        return None
    ####
    return measure_indentation(leading_whitespace(lines[node.lineno - 1]))
####


def _is_elif(node: ast.If, parents: Mapping[int, ast.AST], lines: Sequence[str]) -> bool:
    parent = parents.get(id(node))
    parent_width = header_indentation_width(parent, lines) if isinstance(parent, ast.If) else None
    node_width = header_indentation_width(node, lines)
    return (
        isinstance(parent, ast.If)
        and bool(parent.orelse)
        and parent.orelse[0] is node
        and parent_width is not None
        and parent_width == node_width
    )
####


def find_next_elif(node: ast.If, parents: Mapping[int, ast.AST], lines: Sequence[str]) -> ast.If | None:
    if len(node.orelse) != 1:
        return None
    ####
    candidate = node.orelse[0]
    if isinstance(candidate, ast.If) and _is_elif(candidate, parents, lines):
        return candidate
    ####
    return None
####


def is_stub_function(node: ast.stmt) -> bool:
    if not isinstance(node, FUNCTION_STATEMENTS) or not node.body:
        return False
    ####
    return all(
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and (isinstance(statement.value.value, str) or statement.value.value is Ellipsis)
        for statement in node.body
    )
####


def compound_nodes(tree: ast.AST, lines: Sequence[str]) -> list[ast.stmt]:
    """Return compound statements in AST walk order, grouping elif arms under their initial if."""
    parents = build_parent_map(tree)
    nodes: list[ast.stmt] = []
    for candidate in ast.walk(tree):
        if not isinstance(candidate, ast.stmt) or not isinstance(candidate, COMPOUND_STATEMENTS):
            continue
        ####
        node = candidate
        if isinstance(node, ast.If) and _is_elif(node, parents, lines):
            continue
        ####
        nodes.append(node)
    ####
    return nodes
####


def find_insertion_index(lines: Sequence[str], node: ast.stmt, indentation_width: int) -> int:
    """Return the zero-based insertion index, or ``len(lines)`` to append at EOF."""
    if node.end_lineno is None:
        raise ScopeMarkersError(f"{type(node).__name__} at line {node.lineno} has no end location")
    ####
    for index in range(node.end_lineno, len(lines)):
        line = lines[index]
        if not _line_body(line).strip(" \t\f"):
            return index
        ####
        following_width = measure_indentation(leading_whitespace(line))
        if following_width <= indentation_width:
            return index
        ####
    ####
    return len(lines)
####


def find_clause_header_lines(lines: Sequence[str]) -> Mapping[str, list[int]]:
    """Map each clause keyword to one-based line numbers in source order.

    Only names at logical statement starts count. A missing keyword has an empty list.
    """
    headers: dict[str, list[int]] = {keyword: [] for keyword in ("case", "else", "except", "finally")}
    at_statement_start = True
    for token in _token_stream("".join(lines)):
        match token.type:
            case tokenize.NEWLINE:
                at_statement_start = True
            case tokenize.INDENT | tokenize.DEDENT | tokenize.COMMENT | tokenize.NL:
                # A continuation does not start a new logical statement.
                continue
            case _:
                if at_statement_start and token.type == tokenize.NAME and token.string in headers:
                    headers[token.string].append(token.start[0])
                ####
                at_statement_start = False
            ####
        ####
    ####
    return headers
####


def _match_case_line_number(case_header_lines: Sequence[int], pattern_line: int) -> int:
    header_index = bisect_right(case_header_lines, pattern_line) - 1
    if header_index >= 0:
        return case_header_lines[header_index]
    ####
    raise ScopeMarkersError("match case has no case header")
####


def match_case_boundary(
    case: ast.match_case,
    lines: Sequence[str],
    case_header_lines: Sequence[int],
) -> ScopeBoundary | None:
    if not case.body:
        return None
    ####
    pattern_line = getattr(case.pattern, "lineno", None)
    if not isinstance(pattern_line, int) or not 1 <= pattern_line <= len(lines):
        raise ScopeMarkersError("match case has an invalid source location")
    ####
    line_number = _match_case_line_number(case_header_lines, pattern_line)
    indentation = leading_whitespace(lines[line_number - 1])
    width = measure_indentation(indentation)
    return ScopeBoundary(
        index=find_insertion_index(lines, case.body[-1], width),
        indentation=indentation,
        indentation_width=width,
        line_number=line_number,
    )
####


def compound_boundary(node: ast.stmt, lines: Sequence[str]) -> ScopeBoundary:
    if not 1 <= node.lineno <= len(lines):
        raise ScopeMarkersError("compound statement has an invalid source location")
    ####
    indentation = leading_whitespace(lines[node.lineno - 1])
    width = measure_indentation(indentation)
    return ScopeBoundary(
        index=find_insertion_index(lines, node, width),
        indentation=indentation,
        indentation_width=width,
        line_number=node.lineno,
    )
####


def ast_equivalent(left: ast.AST, right: ast.AST) -> bool:
    """Compare AST structure iteratively, excluding source-location attributes."""
    pending: list[tuple[object, object]] = [(left, right)]
    while pending:
        current_left, current_right = pending.pop()
        if isinstance(current_left, ast.AST):
            if not isinstance(current_right, ast.AST):
                return False
            ####
            if type(current_left) is not type(current_right):
                return False
            ####
            for field in reversed(current_left._fields):
                pending.append((getattr(current_left, field), getattr(current_right, field)))
            ####
            continue
        ####
        if isinstance(current_left, list):
            if not isinstance(current_right, list):
                return False
            ####
            left_items = cast(list[object], current_left)
            right_items = cast(list[object], current_right)
            if len(left_items) != len(right_items):
                return False
            ####
            pending.extend(zip(reversed(left_items), reversed(right_items), strict=True))
            continue
        ####
        if current_left != current_right:
            return False
        ####
    ####
    return True
####


def _block_indentation_depths(lines: Sequence[str], source: str) -> dict[str, int]:
    """Map each block's literal whitespace prefix to its nesting depth.

    The empty prefix has depth zero. Each INDENT token adds one level regardless of width.
    """
    depths = {"": 0}
    depth = 0
    for token in _token_stream(source):
        if token.type == tokenize.INDENT:
            depth += 1
            row = token.start[0]
            if 1 <= row <= len(lines):
                depths[leading_whitespace(lines[row - 1])] = depth
            ####
        elif token.type == tokenize.DEDENT:
            depth -= 1
        ####
    ####
    return depths
####


class _LineStart(NamedTuple):
    """A statement start or standalone comment eligible for reindentation."""

    row: int
    depth: int
    comment: bool
####


def _line_starts(source: str) -> Iterator[_LineStart]:
    depth = 0
    at_statement_start = True
    for token in _token_stream(source):
        match token.type:
            case tokenize.INDENT:
                depth += 1
            case tokenize.DEDENT:
                depth -= 1
            case tokenize.NEWLINE:
                at_statement_start = True
            case tokenize.COMMENT:
                if at_statement_start:
                    yield _LineStart(token.start[0], depth, comment=True)
                ####
            case tokenize.NL | tokenize.ENDMARKER:
                continue
            case _:
                if at_statement_start:
                    yield _LineStart(token.start[0], depth, comment=False)
                    at_statement_start = False
                ####
            ####
        ####
    ####
####


def compound_header_lines(tree: ast.AST, clauses: Mapping[str, Sequence[int]]) -> set[int]:
    """Return one-based line numbers where compound statements or clauses begin."""
    headers = {
        candidate.lineno
        for candidate in ast.walk(tree)
        if isinstance(candidate, ast.stmt) and isinstance(candidate, COMPOUND_STATEMENTS)
    }
    for rows in clauses.values():
        headers.update(rows)
    ####
    return headers
####


def inline_suite_header_lines(source: str, header_lines: Set[int]) -> set[int]:
    """Return one-based line numbers of colons that introduce inline suites."""
    inline_headers: set[int] = set()
    ignored = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.ENDMARKER}
    closing = {
        ")": "(",
        "]": "[",
        "}": "{",
    }
    active_row: int | None = None
    bracket_stack: list[str] = []
    colon_row: int | None = None
    for token in _token_stream(source):
        if active_row is None:
            if token.start[0] in header_lines:
                active_row = token.start[0]
            else:
                continue
            ####
        ####
        if token.type == tokenize.NEWLINE:
            active_row = None
            bracket_stack.clear()
            colon_row = None
            continue
        ####
        if colon_row is None:
            if token.type != tokenize.OP:
                continue
            ####
            match token.string:
                case "(" | "[" | "{":
                    bracket_stack.append(token.string)
                case ")" | "]" | "}":
                    if bracket_stack and bracket_stack[-1] == closing[token.string]:
                        bracket_stack.pop()
                    ####
                case ":" if not bracket_stack:
                    colon_row = token.start[0]
                case _:
                    pass
                ####
            ####
        elif token.type not in ignored:
            inline_headers.add(colon_row)
            active_row = None
            bracket_stack.clear()
            colon_row = None
        ####
    ####
    return inline_headers
####


def _inline_suite_comment_depths(
    tree: ast.AST, lines: Sequence[str], statement_depths: Mapping[int, int]
) -> dict[int, int]:
    """Map one-based comment line numbers to inferred nesting depths after inline suites.

    Each qualifying comment gets one level more than the header statement.
    """
    comments: dict[int, int] = {}
    source = "".join(lines)
    clauses = find_clause_header_lines(lines)
    headers = inline_suite_header_lines(source, compound_header_lines(tree, clauses))
    for row in headers:
        depth = statement_depths.get(row)
        if depth is None:
            preceding_rows = [candidate for candidate in statement_depths if candidate < row]
            if preceding_rows:
                depth = statement_depths[max(preceding_rows)]
            ####
        ####
        if depth is None:
            continue
        ####
        header_width = measure_indentation(leading_whitespace(lines[row - 1]))
        for comment_row in range(row + 1, len(lines) + 1):
            line = _line_body(lines[comment_row - 1])
            if not line.strip(" \t\f"):
                continue
            ####
            prefix = leading_whitespace(line)
            if not line[len(prefix) :].startswith("#"):
                break
            ####
            if measure_indentation(prefix) > header_width:
                comments[comment_row] = depth + 1
            ####
        ####
    ####
    return comments
####


def _replace_indentation(line: str, indentation: str) -> str:
    prefix = leading_whitespace(line)
    return f"{indentation}{line[len(prefix) :]}"
####


def reindent_source(source: str, indent_width: int) -> str:
    """Normalize logical block indentation while retaining continuation alignment."""
    if indent_width < 1:
        raise ScopeMarkersError("indent_width must be a positive integer")
    ####
    original_tree = ast.parse(source)
    lines = physical_lines(source)
    prefix_depths = _block_indentation_depths(lines, source)
    starts = list(_line_starts(source))
    statement_depths = {start.row: start.depth for start in starts if not start.comment}
    inline_comment_depths = _inline_suite_comment_depths(original_tree, lines, statement_depths)
    for start in starts:
        row = start.row
        if not 1 <= row <= len(lines):
            continue
        ####
        depth = start.depth
        if start.comment:
            prefix = leading_whitespace(lines[row - 1])
            comment_depth = inline_comment_depths.get(row, prefix_depths.get(prefix))
            if comment_depth is None:
                continue
            ####
            depth = comment_depth
        ####
        lines[row - 1] = _replace_indentation(lines[row - 1], " " * (indent_width * depth))
    ####
    reindented = "".join(lines)
    if not ast_equivalent(ast.parse(reindented), original_tree):
        raise ScopeMarkersError("indentation normalization changed the Python AST")
    ####
    return reindented
####
