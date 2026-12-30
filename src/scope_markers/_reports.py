"""Human-readable and JSON reports for command-line operations."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ._paths import display_path
from ._policy import MarkerPolicy, PerFileOverride, describe_policy


def emit_json(**fields: object) -> None:
    """Write exactly one machine-readable report."""
    print(json.dumps(fields, sort_keys=True))
####


def show_settings(
    path: Path,
    config: Path | None,
    policy: MarkerPolicy,
    matched: Sequence[PerFileOverride],
    *,
    detect_vcs: bool,
    ignore_root: Path | None,
    as_json: bool,
) -> None:
    """Describe the configuration source, matched overrides and final rule filters."""
    overrides = [{"index": item.index, "patterns": item.patterns, "settings": dict(item.settings)} for item in matched]
    rules: dict[str, dict[str, object]] = {}
    for kind, rule in sorted(policy.rules.items()):
        values: dict[str, object] = {
            key.replace("_", "-"): value for key, value in asdict(rule).items() if value is not None
        }
        values["require"] = sorted(rule.require)
        rules[str(kind)] = values
    ####
    if as_json:
        emit_json(
            path=str(path),
            config=str(config) if config else None,
            overrides=overrides,
            rules=rules,
            select=sorted(policy.selected),
            final_case_only=policy.final_case_only,
            skip_inline_suites=policy.skip_inline_suites,
            min_span_lines=policy.min_span_lines,
            min_body_lines=policy.min_body_lines,
            min_body_statements=policy.min_body_statements,
            min_clauses=policy.min_clauses,
            min_depth=policy.min_depth,
            max_depth=policy.max_depth,
            stub_policy=policy.stub_policy,
            detect_vcs=detect_vcs,
            ignore_root=str(ignore_root) if ignore_root is not None else None,
        )
        return
    ####
    print(f"path = {display_path(path)}")
    print(f"config = {display_path(config) if config else '(defaults)'}")
    print(f"detect-vcs = {str(detect_vcs).lower()}")
    print(f"ignore-root = {display_path(ignore_root) if ignore_root is not None else '(none)'}")
    print(f"matched overrides = {json.dumps(overrides, sort_keys=True)}")
    print(describe_policy(policy))
    print(f"final-case-only = {str(policy.final_case_only).lower()}")
    for name, values in rules.items():
        print(f"rule {name} = {json.dumps(values, sort_keys=True)}")
    ####
####


@dataclass(slots=True)
class FileReport:
    """Accumulate errors and per-file results as the CLI processes discovered paths."""

    files: Sequence[Path]
    errors: list[str]
    results: dict[Path, str] = field(default_factory=dict[Path, str])

    def finish(self, *, mode: str, as_json: bool, statistics: bool, quiet: bool, strip: bool) -> int:
        """Return a status code and keep patch and source streams free of messages."""
        changed = sum(status in {"changed", "fixed", "stripped"} for status in self.results.values())
        processed = len(self.results)
        counts = dict(
            discovered=len(self.files),
            processed=processed,
            changed=changed,
            clean=sum(status == "clean" for status in self.results.values()),
            errors=len(self.errors),
        )
        status = 2 if self.errors else int(bool(changed) and mode in {"check", "diff"})
        if as_json:
            emit_json(
                mode=mode,
                exit_code=status,
                strip=strip,
                errors=self.errors,
                statistics=counts,
                files=[
                    {"path": str(path), "status": self.results.get(path, "listed" if mode == "list" else "unprocessed")}
                    for path in self.files
                ],
            )
            return status
        ####
        stream = sys.stderr if mode in {"diff", "list", "filter"} else sys.stdout
        for error in self.errors:
            print(error, file=sys.stderr)
        ####
        if not self.files and not self.errors and not quiet:
            print("no matching files", file=sys.stderr)
        ####
        if statistics:
            print(" ".join(f"{key}={value}" for key, value in counts.items()), file=sys.stderr)
        elif not quiet and not status and processed and mode not in {"list", "filter"}:
            action = "clean"
            if mode == "fix":
                if strip:
                    action = "stripped" if changed else "already stripped"
                else:
                    action = "fixed" if changed else "already clean"
                ####
            ####
            count = changed or processed
            print(f"scope markers {action} ({count} {'file' if count == 1 else 'files'})", file=stream)
        ####
        return status
    ####
####
