"""Format Python code fences embedded in Markdown documents."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from ._errors import FILE_PROCESSING_ERRORS, format_error
from ._implementation import format_source
from ._policy import MarkerPolicy
from ._source import physical_lines, read_source, write_atomic
from ._syntax import strip_markers
from ._types import FileInspection, ProcessingResult

PYTHON_FENCE_LANGUAGES = frozenset({"py", "python", "python3"})
_FENCE_PATTERN = re.compile(r"^( {0,3})([`~]{3,})(.*)$")
_PYTHON_IGNORE_PATTERN = re.compile(
    r"^#\s*(?:no-scope-markers|scope-markers\s*[:=]\s*(?:off|ignore|false))\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _FenceBlock:
    """One complete Markdown fence span in the original line sequence."""

    opening_index: int
    closing_index: int
    indentation: str
    fence: str
    info: str
####


class FenceParts(NamedTuple):
    """The indentation, delimiter and info string of an opening fence."""

    indentation: str
    fence: str
    info: str
####


def _fence_parts(line: str) -> FenceParts | None:
    body = line.rstrip("\r\n")
    match = _FENCE_PATTERN.match(body)
    if match is None:
        return None
    ####
    fence = match.group(2)
    if len(set(fence)) != 1 or (fence[0] == "`" and "`" in match.group(3)):
        return None
    ####
    return FenceParts(indentation=match.group(1), fence=fence, info=match.group(3).strip())
####


def _is_fence_closing(line: str, fence: str) -> bool:
    body = line.rstrip("\r\n")
    indentation_length = len(body) - len(body.lstrip(" "))
    if indentation_length > 3:
        return False
    ####
    remainder = body[indentation_length:]
    if not remainder.startswith(fence[0] * len(fence)):
        return False
    ####
    return not remainder[len(fence) :].strip(fence[0] + " \t")
####


def _fence_blocks(lines: Sequence[str]) -> tuple[_FenceBlock, ...]:
    """Collect complete, non-nested fence spans without mutating ``lines``."""
    blocks: list[_FenceBlock] = []
    index = 0
    while index < len(lines):
        parts = _fence_parts(lines[index])
        if parts is None:
            index += 1
            continue
        ####
        closing_index = index + 1
        while closing_index < len(lines) and not _is_fence_closing(lines[closing_index], parts.fence):
            closing_index += 1
        ####
        if closing_index >= len(lines):
            break
        ####
        blocks.append(
            _FenceBlock(
                opening_index=index,
                closing_index=closing_index,
                indentation=parts.indentation,
                fence=parts.fence,
                info=parts.info,
            )
        )
        index = closing_index + 1
    ####
    return tuple(blocks)
####


def _has_python_ignore_directive(lines: Sequence[str]) -> bool:
    """Return whether the first content line opts a Python fence out."""
    for line in lines:
        content = line.strip(" \t\r\n")
        if content:
            return _PYTHON_IGNORE_PATTERN.fullmatch(content) is not None
        ####
    ####
    return False
####


def _remove_fence_indentation(lines: Sequence[str], indentation: str) -> tuple[str, ...]:
    """Return fence body lines in order, removing up to the fence indentation from each line."""
    if not indentation:
        return tuple(lines)
    ####
    return tuple(line[min(len(indentation), len(line) - len(line.lstrip(" "))) :] for line in lines)
####


def _restore_fence_indentation(
    lines: Sequence[str], original_lines: Sequence[str], indentation: str
) -> tuple[str, ...]:
    """Return formatted lines in order, restoring the fence prefix when the original body used it."""
    if not indentation:
        return tuple(lines)
    ####
    had_indentation = any(line.startswith(indentation) and line.strip("\r\n") for line in original_lines)
    if not had_indentation:
        return tuple(lines)
    ####
    restored: list[str] = []
    for index, line in enumerate(lines):
        has_original_indentation = index < len(original_lines) and original_lines[index].startswith(indentation)
        if line.strip("\r\n") or has_original_indentation:
            restored.append(indentation + line)
        else:
            restored.append(line)
        ####
    ####
    return tuple(restored)
####


def format_markdown_source(
    source: str,
    *,
    filename: str = "<unknown>",
    mark_stubs: bool = False,
    indent_width: int | None = None,
    strip: bool = False,
    policy: MarkerPolicy | None = None,
) -> str:
    """Format Python fences in Markdown while preserving surrounding text."""
    lines = physical_lines(source)
    formatted_lines = list(lines)
    for block in reversed(_fence_blocks(lines)):
        language = block.info.split(maxsplit=1)
        if not language or language[0].casefold() not in PYTHON_FENCE_LANGUAGES:
            continue
        ####
        original_payload = tuple(lines[block.opening_index + 1 : block.closing_index])
        if _has_python_ignore_directive(_remove_fence_indentation(original_payload, block.indentation)):
            continue
        ####
        payload = "".join(_remove_fence_indentation(original_payload, block.indentation))
        if strip:
            formatted_payload = strip_markers(payload)
        else:
            formatted_payload = format_source(
                payload,
                filename=f"{filename}:{block.opening_index + 1}",
                mark_stubs=mark_stubs,
                indent_width=indent_width,
                policy=policy,
            )
        ####
        formatted_payload_lines = physical_lines(formatted_payload)
        restored = _restore_fence_indentation(formatted_payload_lines, original_payload, block.indentation)
        formatted_lines[block.opening_index + 1 : block.closing_index] = restored
    ####
    return "".join(formatted_lines)
####


def inspect_markdown_file(
    path: Path,
    *,
    mark_stubs: bool = False,
    indent_width: int | None = None,
    strip: bool = False,
    policy: MarkerPolicy | None = None,
) -> FileInspection:
    """Read and canonicalize Python fences in one Markdown file."""
    decoded = read_source(path)
    formatted = format_markdown_source(
        decoded.source,
        filename=str(path),
        mark_stubs=mark_stubs,
        indent_width=indent_width,
        strip=strip,
        policy=policy,
    )
    return FileInspection(path=path, source=decoded.source, formatted=formatted, encoding=decoded.encoding)
####


def process_markdown_file(
    path: Path,
    *,
    fix: bool,
    mark_stubs: bool = False,
    indent_width: int | None = None,
    strip: bool = False,
    policy: MarkerPolicy | None = None,
) -> ProcessingResult:
    """Check or fix one Markdown file and return a ``ProcessingResult`` with ``changed`` and ``error``."""
    try:
        inspection = inspect_markdown_file(
            path,
            mark_stubs=mark_stubs,
            indent_width=indent_width,
            strip=strip,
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
