"""Command-line syntax and option compatibility."""

from __future__ import annotations

import argparse
from pathlib import Path

from ._bounded_ignore import path_is_within, resolve_ignore_root
from ._discovery import MARKDOWN_SUFFIXES
from ._policy import PRESETS
from .api import __version__

_DESCRIPTION = """Inspect Python source or Python Markdown fences and add or remove
standalone scope-marker comments.

The default mode checks files without changing them and exits with status 1 when
markers would be added or regenerated. Use --fix to rewrite files, or --diff to
print the proposed changes as a unified diff. With no PATH arguments, the
current directory is discovered recursively. A single - reads stdin and writes
formatted source to stdout unless --check or --diff is specified.
"""

_EPILOG = """examples:
  scope-markers --check src tests
  scope-markers --list-files src
  scope-markers --stdin-filename src/example.py -
  scope-markers --diff src tests
  scope-markers --fix --indent-width 2 src
  scope-markers --strip --fix src tests
  scope-markers --markdown --fix README.md

Run rewriting formatters before marker insertion. For a repeatable default-style
pipeline: strip markers, run Ruff fixes/formatting, then regenerate markers.
Stripping resets custom marker widths to the default ####.

Exit codes: 0 clean or completed, 1 changes needed, 2 usage or processing error.
Python --strip also removes markers in opted-out files. Opted-out Markdown
fences are always preserved."""


def _positive_indent_width(value: str) -> int:
    try:
        width = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive integer") from error
    ####
    if width < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    ####
    return width
####


def _non_negative_integer(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a non-negative integer") from error
    ####
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be a non-negative integer")
    ####
    return parsed
####


def _non_empty_pattern(value: str) -> str:
    if not value:
        raise argparse.ArgumentTypeError("must not be empty")
    ####
    return value
####


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser without accepting abbreviated long options."""
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=_DESCRIPTION,
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check without writing (default for disk files)")
    mode.add_argument("--list-files", action="store_true", help="list discovered paths without reading source")
    mode.add_argument(
        "--fix",
        action="store_true",
        help="apply the requested marker operation and indentation changes in place",
    )
    mode.add_argument(
        "--diff",
        action="store_true",
        help="print a unified diff to standard output without rewriting files",
    )
    parser.add_argument(
        "--strip",
        action="store_true",
        help="remove standalone scope-marker comments instead of adding or regenerating them",
    )
    parser.add_argument(
        "--mark-stubs",
        action="store_true",
        help="include recursively discovered .pyi files; mark documentation-only and ellipsis-only definitions",
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        help="process Python code fences in recursively discovered .md and .markdown files",
    )
    parser.add_argument(
        "--indent-width",
        type=_positive_indent_width,
        metavar="WIDTH",
        help="normalize logical block indentation to WIDTH spaces before marking (cannot be combined with --strip)",
    )
    policy = parser.add_argument_group("marker policy")
    policy.add_argument("--preset", metavar="NAME", help="choose a preset: " + ", ".join(PRESETS))
    policy.add_argument(
        "--select",
        action="append",
        default=[],
        metavar="SELECTOR",
        help="replace configured selectors; repeat or separate selectors with commas",
    )
    policy.add_argument(
        "--extend-select",
        action="append",
        default=[],
        metavar="SELECTOR",
        help="add selectors; repeat or separate selectors with commas",
    )
    policy.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="SELECTOR",
        help="remove selectors; repeat or separate selectors with commas",
    )
    policy.add_argument(
        "--skip-inline-suites",
        action="store_true",
        default=None,
        help="do not mark suites whose body starts on the header line",
    )
    policy.add_argument(
        "--min-span-lines",
        type=_non_negative_integer,
        metavar="N",
        help="require candidates to span at least N physical lines",
    )
    policy.add_argument(
        "--min-body-lines",
        type=_non_negative_integer,
        metavar="N",
        help="require at least one owned suite to span N physical lines",
    )
    policy.add_argument(
        "--min-body-statements",
        type=_non_negative_integer,
        metavar="N",
        help="require at least one owned suite to contain N direct statements",
    )
    policy.add_argument(
        "--min-clauses",
        type=_non_negative_integer,
        metavar="N",
        help="require candidates to own at least N suites or branches",
    )
    policy.add_argument(
        "--min-depth",
        type=_non_negative_integer,
        metavar="N",
        help="only mark candidates nested at least N compound statements",
    )
    policy.add_argument(
        "--max-depth",
        type=_non_negative_integer,
        metavar="N",
        help="do not mark candidates nested deeper than N compound statements",
    )
    configuration = policy.add_mutually_exclusive_group()
    configuration.add_argument("--config", type=Path, metavar="PATH", help="use one TOML config")
    configuration.add_argument(
        "--isolated",
        action="store_true",
        help="ignore config found by searching upward from each input directory",
    )
    policy.add_argument(
        "--show-settings",
        type=Path,
        metavar="PATH",
        help="print the resolved policy for PATH and exit",
    )
    policy.add_argument(
        "--explain",
        type=Path,
        metavar="PATH",
        help="report why each candidate in one Python file will be marked or skipped",
    )
    policy.add_argument(
        "--list-selectors",
        action="store_true",
        help="print supported policy presets, groups, and selectors, then exit",
    )
    parser.add_argument(
        "--stdin-filename", type=Path, metavar="PATH", help="virtual path for stdin policy and diagnostics"
    )
    parser.add_argument("--output-format", choices=("text", "json"), default="text", help="select the report format")
    parser.add_argument("--statistics", action="store_true", help="show file totals, including changes and errors")
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--quiet",
        action="store_true",
        help="suppress normal status and summary output; diagnostics remain visible",
    )
    output.add_argument(
        "--verbose",
        action="store_true",
        help="report the status of every processed file, including clean files",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="stop at the first error or, in check/diff mode, the first change",
    )
    parser.add_argument(
        "--no-ignore",
        action="store_true",
        help="skip VCS ignore rules and client discovery (built-in exclusions and --exclude still apply)",
    )
    parser.add_argument(
        "--ignore-root",
        type=Path,
        metavar="PATH",
        help="stop workspace and ignore-file discovery above PATH; PATH itself and descendants still apply",
    )
    detect_vcs = parser.add_mutually_exclusive_group()
    detect_vcs.add_argument(
        "--detect-vcs",
        dest="detect_vcs",
        action="store_true",
        default=None,
        help="detect a version-control workspace and apply its ignore rules (default)",
    )
    detect_vcs.add_argument(
        "--no-detect-vcs",
        dest="detect_vcs",
        action="store_false",
        help="skip workspace detection and client calls; .gitignore files are still followed",
    )
    parser.add_argument(
        "--no-default-excludes",
        action="store_true",
        help="disable built-in directory exclusions such as .venv (ignore rules and --exclude still apply)",
    )
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        type=_non_empty_pattern,
        metavar="PATTERN",
        help="include additional recursively discovered paths matching this glob; repeat for multiple patterns",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        type=_non_empty_pattern,
        metavar="PATTERN",
        help="skip recursively discovered paths matching this glob; repeat for "
        "multiple patterns (explicit files are still processed)",
    )
    parser.add_argument("--version", action="version", version=f"scope-markers {__version__}")
    parser.add_argument(
        "paths",
        nargs="*",
        default=[],
        metavar="PATH",
        help="file or directory to inspect (default: current directory), or - for stdin",
    )
    return parser
####


def validate_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject combinations that would silently discard paths, actions or output."""
    paths: list[str] = args.paths
    stdin = "-" in paths
    if stdin and len(paths) != 1:
        parser.error("stdin (-) must be the only input")
    ####
    if args.stdin_filename is not None and not stdin:
        parser.error("--stdin-filename requires -")
    ####
    discovery = (
        args.include
        or args.exclude
        or args.no_default_excludes
        or args.no_ignore
        or args.ignore_root is not None
        or args.detect_vcs is not None
    )
    if (
        stdin
        and args.stdin_filename is not None
        and args.stdin_filename.suffix.casefold() in MARKDOWN_SUFFIXES
        and not args.markdown
    ):
        parser.error("use --markdown to process Markdown on stdin")
    ####
    if stdin and (args.list_files or discovery):
        parser.error("stdin cannot be combined with file discovery options")
    ####
    if args.no_ignore and (args.ignore_root is not None or args.detect_vcs is not None):
        parser.error("--no-ignore cannot be combined with --ignore-root, --detect-vcs or --no-detect-vcs")
    ####
    if args.ignore_root is not None:
        try:
            ignore_root = resolve_ignore_root(args.ignore_root)
        except ValueError as error:
            parser.error(str(error).replace("ignore root", "--ignore-root", 1))
        ####
        for raw in paths:
            candidate = Path(raw)
            if candidate.exists() and not path_is_within(candidate, ignore_root):
                parser.error(f"{raw} is outside --ignore-root {ignore_root}")
            ####
        ####
    ####
    if stdin and not (args.check or args.diff) and (args.quiet or args.verbose):
        parser.error("stdin source output does not accept --quiet or --verbose")
    ####
    if args.diff and args.output_format == "json":
        parser.error("--diff requires text output")
    ####
    if stdin and not (args.check or args.diff) and args.output_format == "json":
        parser.error("use --check - for JSON output on stdin")
    ####
    if args.quiet and args.statistics:
        parser.error("--quiet cannot be used with --statistics")
    ####
    if args.output_format == "json" and (args.verbose or args.quiet):
        parser.error("--quiet and --verbose are for text output only")
    ####
    if args.strip and args.indent_width is not None:
        parser.error("--indent-width cannot be used with --strip")
    ####
    policy_options = any(
        (
            args.config is not None,
            args.isolated,
            args.preset is not None,
            args.select,
            args.extend_select,
            args.ignore,
            args.skip_inline_suites,
            args.min_span_lines is not None,
            args.min_body_lines is not None,
            args.min_body_statements is not None,
            args.min_clauses is not None,
            args.min_depth is not None,
            args.max_depth is not None,
        )
    )
    if args.strip and policy_options:
        parser.error("marker-policy options cannot be used with --strip")
    ####
    if args.list_files and (
        args.preset is not None
        or args.select
        or args.extend_select
        or args.ignore
        or args.skip_inline_suites
        or args.min_span_lines is not None
        or args.min_body_lines is not None
        or args.min_body_statements is not None
        or args.min_clauses is not None
        or args.min_depth is not None
        or args.max_depth is not None
        or args.strip
        or args.indent_width is not None
        or args.verbose
        or args.quiet
        or args.fail_fast
    ):
        parser.error(
            "--list-files only accepts discovery options, --config, --isolated, --statistics and --output-format"
        )
    ####
    reports = [
        name
        for name, enabled in (
            ("--explain", args.explain is not None),
            ("--show-settings", args.show_settings is not None),
            ("--list-selectors", args.list_selectors),
        )
        if enabled
    ]
    if len(reports) > 1:
        parser.error("choose only one of --show-settings, --explain and --list-selectors")
    ####
    if not reports:
        return
    ####
    report = reports[0]
    if paths:
        parser.error(f"{report} does not accept extra paths")
    ####
    if args.fix or args.diff or args.check or args.strip or args.list_files:
        parser.error(f"{report} cannot be used with --fix or --diff, --check, --strip or --list-files")
    ####
    report_discovery = args.include or args.exclude or args.no_default_excludes or args.no_ignore
    if args.explain is not None or args.list_selectors:
        report_discovery = report_discovery or args.ignore_root is not None or args.detect_vcs is not None
    ####
    if report_discovery or args.fail_fast or args.statistics or args.quiet or args.verbose:
        parser.error(f"{report} cannot be combined with discovery or file status options")
    ####
    if args.explain is not None and (args.markdown or args.explain.suffix.casefold() in MARKDOWN_SUFFIXES):
        parser.error("--explain currently supports Python source files, not Markdown")
    ####
    if args.explain is None and (args.markdown or args.indent_width is not None):
        parser.error(f"{report} does not process source")
    ####
    if args.list_selectors and (policy_options or args.mark_stubs):
        parser.error("--list-selectors does not accept policy options")
    ####
####
