"""Command-line interface for scope markers."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import NamedTuple

from ._arguments import build_parser, validate_options
from ._diff import render_diff, write_diff
from ._discovery import MARKDOWN_SUFFIXES
from ._errors import FILE_PROCESSING_ERRORS, format_error
from ._markdown import inspect_markdown_file
from ._paths import display_path
from ._policy import (
    ALL_BOUNDARY_KINDS,
    PRESETS,
    SELECTOR_GROUPS,
    MarkerPolicy,
    PerFileOverride,
    PolicyError,
    find_config,
    list_selectors,
    policy_with_cli_overrides,
    resolve_with_overrides,
)
from ._reports import FileReport, emit_json, show_settings
from ._source import decode_source, physical_lines, read_source, write_atomic
from ._syntax import has_file_scope_opt_out
from .api import (
    FileInspection,
    discover_python_files,
    explain_source,
    format_markdown_source,
    format_source,
    inspect_file,
    inspect_stripped_file,
    strip_markers,
)


class ResolvedSettings(NamedTuple):
    """Effective CLI policy with its configuration source and matching overrides."""

    policy: MarkerPolicy
    config: Path | None
    overrides: tuple[PerFileOverride, ...]
####


def _resolved_policy(args: argparse.Namespace, path: Path) -> ResolvedSettings:
    config = args.config
    if config is None and not bool(args.isolated):
        config = find_config(path)
    ####
    resolution = resolve_with_overrides(config, path)
    effective = policy_with_cli_overrides(
        resolution.policy,
        preset=args.preset,
        select=tuple(args.select),
        extend_select=tuple(args.extend_select),
        ignore=tuple(args.ignore),
        skip_inline_suites=args.skip_inline_suites,
        min_span_lines=args.min_span_lines,
        min_body_lines=args.min_body_lines,
        min_body_statements=args.min_body_statements,
        min_clauses=args.min_clauses,
        min_depth=args.min_depth,
        max_depth=args.max_depth,
        mark_stubs=args.mark_stubs,
    )
    return ResolvedSettings(policy=effective, config=config, overrides=resolution.overrides)
####


def _explain(args: argparse.Namespace, path: Path, policy: MarkerPolicy) -> None:
    source = read_source(path).source
    opted_out = has_file_scope_opt_out(physical_lines(source))
    decisions = explain_source(
        source, filename=str(path), mark_stubs=args.mark_stubs, indent_width=args.indent_width, policy=policy
    )
    if args.output_format == "json":
        emit_json(path=str(path), opted_out=opted_out, decisions=[asdict(item) for item in decisions])
        return
    ####
    if not decisions:
        reason = "skipped by # scope-markers: off" if opted_out else "no boundary candidates"
        print(f"{display_path(path)}: {reason}")
    ####
    for item in decisions:
        action = "mark" if item.will_mark else "skip"
        print(f"{display_path(path)}:{item.line_number}: {action} {item.kind}: {item.reason}")
    ####
####


def _report_policy(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    as_json = args.output_format == "json"
    if args.list_selectors:
        if as_json:
            emit_json(presets=list(PRESETS), groups=sorted(SELECTOR_GROUPS), selectors=sorted(ALL_BOUNDARY_KINDS))
        else:
            print(list_selectors())
        ####
        return 0
    ####
    path: Path = args.show_settings or args.explain
    try:
        settings = _resolved_policy(args, path)
        if args.show_settings is not None:
            show_settings(path, settings.config, settings.policy, settings.overrides, as_json=as_json)
        else:
            _explain(args, path, settings.policy)
        ####
    except FILE_PROCESSING_ERRORS as error:
        message = format_error(path, error)
        if as_json:
            emit_json(errors=[message], exit_code=2)
            return 2
        ####
        parser.error(message)
    ####
    return 0
####


def _preflight(args: argparse.Namespace, paths: Sequence[Path], report: FileReport) -> dict[Path, MarkerPolicy]:
    """Map each successfully checked input path to its effective marker policy.

    Record policy errors in ``report``. Strip mode skips policy lookup and returns an empty map.
    """
    policies: dict[Path, MarkerPolicy] = {}
    if args.strip:
        return policies
    ####
    seen: set[str] = set()
    for path in paths:
        try:
            policies[path] = _resolved_policy(args, path).policy
        except PolicyError as error:
            if str(error) not in seen:
                report.errors.append(format_error(path, error))
                seen.add(str(error))
            ####
            if args.fail_fast:
                break
            ####
        ####
    ####
    return policies
####


def _inspect(args: argparse.Namespace, path: Path, policy: MarkerPolicy | None, *, stdin: bool) -> FileInspection:
    markdown = args.markdown and path.suffix.casefold() in MARKDOWN_SUFFIXES
    if stdin:
        decoded = decode_source(sys.stdin.buffer.read())
        source = decoded.source
        if markdown:
            formatted = format_markdown_source(
                source,
                filename=str(path),
                mark_stubs=args.mark_stubs,
                indent_width=args.indent_width,
                strip=args.strip,
                policy=policy,
            )
        elif args.strip:
            formatted = strip_markers(source)
        else:
            formatted = format_source(
                source, filename=str(path), mark_stubs=args.mark_stubs, indent_width=args.indent_width, policy=policy
            )
        ####
        return FileInspection(path, source, formatted, decoded.encoding)
    ####
    if markdown:
        return inspect_markdown_file(
            path, mark_stubs=args.mark_stubs, indent_width=args.indent_width, strip=args.strip, policy=policy
        )
    ####
    if args.strip:
        return inspect_stripped_file(path)
    ####
    return inspect_file(path, mark_stubs=args.mark_stubs, indent_width=args.indent_width, policy=policy)
####


def _process(args: argparse.Namespace, inspection: FileInspection, mode: str) -> str:
    path = inspection.path
    if mode == "filter":
        sys.stdout.buffer.write(inspection.formatted.encode(inspection.encoding))
        return "changed" if inspection.changed else "clean"
    ####
    stream = sys.stderr if args.diff else sys.stdout
    if not inspection.changed:
        if args.verbose:
            print(f"clean: {display_path(path)}", file=stream)
        ####
        return "clean"
    ####
    message = "markers to strip" if args.strip else "needs markers"
    result = "changed"
    if mode == "diff":
        write_diff(render_diff(inspection), inspection.encoding)
    elif mode == "fix":
        write_atomic(path, inspection.formatted.encode(inspection.encoding))
        message = result = "stripped" if args.strip else "fixed"
    ####
    if args.output_format == "text" and not args.quiet and (not args.diff or args.verbose):
        print(f"{message}: {display_path(path)}", file=stream)
    ####
    return result
####


def _process_files(
    args: argparse.Namespace, report: FileReport, paths: Sequence[Path], mode: str, *, stdin: bool
) -> None:
    policies = _preflight(args, report.files or paths, report)
    if report.errors:
        return
    ####
    for path in report.files:
        try:
            inspection = _inspect(args, path, policies.get(path), stdin=stdin)
            result = _process(args, inspection, mode)
            report.results[path] = result
            if args.fail_fast and result == "changed":
                break
            ####
        except FILE_PROCESSING_ERRORS as error:
            report.results[path] = "error"
            report.errors.append(format_error(path, error))
            if args.fail_fast:
                break
            ####
        ####
    ####
####


def _run_files(args: argparse.Namespace) -> int:
    stdin = args.paths == ["-"]
    paths = [Path(path) for path in args.paths] or [Path(".")]
    if stdin:
        paths = [args.stdin_filename or Path("stdin.md" if args.markdown else "stdin.py")]
        report = FileReport(paths, [])
    else:
        discovery = discover_python_files(
            paths,
            include_patterns=tuple(args.include),
            exclude_patterns=tuple(args.exclude),
            use_default_excludes=not args.no_default_excludes,
            respect_ignores=not args.no_ignore,
            include_stubs=args.mark_stubs,
            include_markdown=args.markdown,
        )
        report = FileReport(discovery.files, discovery.errors)
    ####

    as_json = args.output_format == "json"
    if args.list_files:
        mode = "list"
        if not as_json:
            for path in report.files:
                print(display_path(path))
            ####
        ####
    else:
        if stdin and not (args.check or args.diff):
            mode = "filter"
        elif args.diff:
            mode = "diff"
        else:
            mode = "fix" if args.fix else "check"
        ####
        if not report.errors:
            _process_files(args, report, paths, mode, stdin=stdin)
        ####
    ####
    return report.finish(mode=mode, as_json=as_json, statistics=args.statistics, quiet=args.quiet, strip=args.strip)
####


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return its exit status."""
    parser = build_parser()
    # Older argparse versions can parse a leading "--" twice in intermixed
    # mode, turning a literal filename like "--fix" into a write request.
    tokens = list(sys.argv[1:] if argv is None else argv)
    separator = tokens.index("--") if "--" in tokens else len(tokens)
    args = parser.parse_intermixed_args(tokens[:separator])
    args.paths = [*args.paths, *tokens[separator + 1 :]]
    validate_options(parser, args)
    if args.list_selectors or args.show_settings is not None or args.explain is not None:
        return _report_policy(parser, args)
    ####
    return _run_files(args)
####
