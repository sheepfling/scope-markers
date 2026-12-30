"""Marker-selection policy, selector expansion, and TOML configuration."""

from __future__ import annotations

import tomllib
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from difflib import get_close_matches
from enum import StrEnum
from fnmatch import fnmatchcase
from pathlib import Path
from types import MappingProxyType
from typing import Final, NamedTuple, TypeVar, cast

from ._paths import display_path
from ._toml_location import setting_location

_Setting = TypeVar("_Setting")


class PolicyError(ValueError):
    """Raised when marker-policy configuration is invalid."""

    def __init__(self, message: str, *keys: str | int) -> None:
        super().__init__(message)
        self.keys = keys
    ####
####


@contextmanager
def _setting(*keys: str | int) -> Generator[None, None, None]:
    """Keep the nested TOML key path while propagating a validation error."""
    try:
        yield
    except PolicyError as error:
        raise PolicyError(str(error), *keys, *error.keys) from error
    ####
####


def _located_error(config: Path, error: PolicyError) -> PolicyError:
    keys = error.keys
    if config.name == "pyproject.toml":
        keys = ("tool", "scope-markers", *keys)
    ####
    location = setting_location(config, keys)
    name = ".".join(str(key) for key in keys)
    detail = f"{name}: " if name else ""
    return PolicyError(f"{display_path(config)}{location}: {detail}{error}")
####


class BoundaryKind(StrEnum):
    """A supported kind of marker boundary."""

    STATEMENT_FUNCTION = "statement.function"
    STATEMENT_METHOD = "statement.method"
    STATEMENT_CLASS = "statement.class"
    STATEMENT_IF = "statement.if"
    STATEMENT_FOR = "statement.for"
    STATEMENT_WHILE = "statement.while"
    STATEMENT_WITH = "statement.with"
    STATEMENT_TRY = "statement.try"
    STATEMENT_MATCH = "statement.match"
    CLAUSE_IF_BODY = "clause.if.body"
    CLAUSE_IF_ELIF = "clause.if.elif"
    CLAUSE_IF_ELSE = "clause.if.else"
    CLAUSE_FOR_BODY = "clause.for.body"
    CLAUSE_FOR_ELSE = "clause.for.else"
    CLAUSE_WHILE_BODY = "clause.while.body"
    CLAUSE_WHILE_ELSE = "clause.while.else"
    CLAUSE_TRY_BODY = "clause.try.body"
    CLAUSE_TRY_EXCEPT = "clause.try.except"
    CLAUSE_TRY_ELSE = "clause.try.else"
    CLAUSE_TRY_FINALLY = "clause.try.finally"
    CLAUSE_MATCH_CASE = "clause.match.case"
####


def _empty_boundary_kind_set() -> frozenset[BoundaryKind]:
    """Return an empty set of boundary kinds for selector extensions or exclusions."""
    return frozenset()
####


ALL_BOUNDARY_KINDS: Final[frozenset[BoundaryKind]] = frozenset(kind for kind in BoundaryKind)
COMPLETE_STATEMENT_BOUNDARY_KINDS: Final[frozenset[BoundaryKind]] = frozenset(
    kind for kind in ALL_BOUNDARY_KINDS if str(kind).startswith("statement.")
)
STATEMENTS_BOUNDARY_KINDS: Final[frozenset[BoundaryKind]] = frozenset(
    (*COMPLETE_STATEMENT_BOUNDARY_KINDS, BoundaryKind.CLAUSE_MATCH_CASE)
)
DEFINITION_BOUNDARY_KINDS: Final[frozenset[BoundaryKind]] = frozenset(
    {
        BoundaryKind.STATEMENT_FUNCTION,
        BoundaryKind.STATEMENT_METHOD,
        BoundaryKind.STATEMENT_CLASS,
    }
)
LOGIC_BOUNDARY_KINDS: Final[frozenset[BoundaryKind]] = STATEMENTS_BOUNDARY_KINDS - DEFINITION_BOUNDARY_KINDS

SELECTOR_GROUPS: Final[Mapping[str, frozenset[BoundaryKind]]] = MappingProxyType(
    {
        "all": ALL_BOUNDARY_KINDS,
        "complete-statements": COMPLETE_STATEMENT_BOUNDARY_KINDS,
        "definitions": DEFINITION_BOUNDARY_KINDS,
        "logic": LOGIC_BOUNDARY_KINDS,
        "statements": STATEMENTS_BOUNDARY_KINDS,
        "clauses": frozenset(kind for kind in ALL_BOUNDARY_KINDS if str(kind).startswith("clause.")),
        "conditionals": frozenset(
            kind
            for kind in ALL_BOUNDARY_KINDS
            if str(kind).startswith("statement.if") or str(kind).startswith("clause.if.")
        ),
        "loops": frozenset(
            kind
            for kind in ALL_BOUNDARY_KINDS
            if str(kind).startswith(("statement.for", "statement.while", "clause.for.", "clause.while."))
        ),
        "contexts": frozenset({BoundaryKind.STATEMENT_WITH}),
        "exceptions": frozenset(
            kind for kind in ALL_BOUNDARY_KINDS if str(kind).startswith(("statement.try", "clause.try."))
        ),
        "patterns": frozenset({BoundaryKind.STATEMENT_MATCH, BoundaryKind.CLAUSE_MATCH_CASE}),
    }
)

PRESETS: Final[Mapping[str, frozenset[BoundaryKind]]] = MappingProxyType(
    {
        "none": frozenset(),
        "definitions": SELECTOR_GROUPS["definitions"],
        "logic": SELECTOR_GROUPS["logic"],
        "statements": SELECTOR_GROUPS["statements"],
        "all": ALL_BOUNDARY_KINDS,
    }
)
FINAL_CASE_ONLY_PRESETS: Final[frozenset[str]] = frozenset({"logic", "statements"})

_GENERIC_PREDICATES: Final = frozenset({"nested", "module-level", "class-level", "function-level", "stub"})
_PREDICATES_BY_KIND: Final[Mapping[BoundaryKind, frozenset[str]]] = MappingProxyType(
    {
        BoundaryKind.STATEMENT_IF: _GENERIC_PREDICATES | {"has-elif", "has-else"},
        BoundaryKind.STATEMENT_TRY: _GENERIC_PREDICATES | {"multiple-handlers", "has-finally"},
        BoundaryKind.STATEMENT_MATCH: _GENERIC_PREDICATES | {"multiple-cases"},
        **{
            kind: _GENERIC_PREDICATES
            for kind in ALL_BOUNDARY_KINDS
            - {
                BoundaryKind.STATEMENT_IF,
                BoundaryKind.STATEMENT_TRY,
                BoundaryKind.STATEMENT_MATCH,
            }
        },
    }
)

_POLICY_KEYS: Final = frozenset(
    {
        "preset",
        "select",
        "extend-select",
        "ignore",
        "skip-inline-suites",
        "min-span-lines",
        "min-body-lines",
        "min-body-statements",
        "min-clauses",
        "min-depth",
        "max-depth",
        "stub-policy",
        "rules",
    }
)
_DISCOVERY_KEYS: Final = frozenset({"ignore-root", "detect-vcs"})
_CONFIG_KEYS: Final = _POLICY_KEYS | _DISCOVERY_KEYS | {"per-file"}
_PER_FILE_KEYS: Final = _POLICY_KEYS | {"patterns"}
_RULE_KEYS: Final = _POLICY_KEYS - {"preset", "select", "extend-select", "ignore", "rules"}
_FILTER_KEYS: Final = frozenset(
    {
        "skip-inline-suites",
        "min-span-lines",
        "min-body-lines",
        "min-body-statements",
        "min-clauses",
        "min-depth",
        "max-depth",
        "stub-policy",
    }
)


@dataclass(frozen=True, slots=True)
class RuleOverride:
    """Optional filters that replace global settings for one boundary kind."""

    skip_inline_suites: bool | None = None
    min_span_lines: int | None = None
    min_body_lines: int | None = None
    min_body_statements: int | None = None
    min_clauses: int | None = None
    min_depth: int | None = None
    max_depth: int | None = None
    stub_policy: str | None = None
    require: frozenset[str] = frozenset()
####


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """The result and human-readable reason for evaluating one candidate."""

    allowed: bool
    reason: str
####


@dataclass(frozen=True, slots=True)
class MarkerPolicy:
    """The resolved rule set that decides which candidates produce markers."""

    selected: frozenset[BoundaryKind]
    skip_inline_suites: bool = False
    min_span_lines: int = 1
    min_body_lines: int = 1
    min_body_statements: int = 1
    min_clauses: int = 1
    min_depth: int = 0
    max_depth: int | None = None
    stub_policy: str = "skip"
    rules: Mapping[BoundaryKind, RuleOverride] = field(default_factory=lambda: MappingProxyType({}))
    final_case_only: bool = False
    selector_extensions: frozenset[BoundaryKind] = field(
        default_factory=_empty_boundary_kind_set, repr=False, compare=False
    )
    selector_exclusions: frozenset[BoundaryKind] = field(
        default_factory=_empty_boundary_kind_set, repr=False, compare=False
    )

    def allows(
        self,
        kind: BoundaryKind,
        *,
        span_lines: int,
        suite_line_counts: tuple[int, ...],
        suite_statement_counts: tuple[int, ...],
        clause_count: int,
        depth: int,
        facts: frozenset[str],
        inline_suite: bool,
    ) -> bool:
        """Return whether one fully analyzed candidate should be rendered."""
        return self.decision(
            kind,
            span_lines=span_lines,
            suite_line_counts=suite_line_counts,
            suite_statement_counts=suite_statement_counts,
            clause_count=clause_count,
            depth=depth,
            facts=facts,
            inline_suite=inline_suite,
        ).allowed
    ####

    def decision(
        self,
        kind: BoundaryKind,
        *,
        span_lines: int,
        suite_line_counts: tuple[int, ...],
        suite_statement_counts: tuple[int, ...],
        clause_count: int,
        depth: int,
        facts: frozenset[str],
        inline_suite: bool,
    ) -> PolicyDecision:
        """Explain whether one fully analyzed candidate should be rendered."""
        if kind not in self.selected:
            return PolicyDecision(False, "selector is not enabled")
        ####
        if kind == BoundaryKind.CLAUSE_MATCH_CASE and self.final_case_only and "final-case" not in facts:
            return PolicyDecision(False, "only the final match case is selected")
        ####
        rule = self.rules.get(kind, RuleOverride())
        stub_policy = rule.stub_policy or self.stub_policy
        if "stub" in facts and stub_policy == "skip":
            return PolicyDecision(False, "stub policy skips this definition")
        ####
        if not rule.require.issubset(facts):
            required = ", ".join(sorted(rule.require - facts))
            return PolicyDecision(False, f"missing required facts: {required}")
        ####
        skip_inline = _effective(rule.skip_inline_suites, self.skip_inline_suites)
        if skip_inline and inline_suite:
            return PolicyDecision(False, "inline suite is skipped")
        ####
        min_span_lines = _effective(rule.min_span_lines, self.min_span_lines)
        if span_lines < min_span_lines:
            return PolicyDecision(False, f"span is below min-span-lines ({min_span_lines})")
        ####
        min_body_lines = _effective(rule.min_body_lines, self.min_body_lines)
        if max(suite_line_counts, default=0) < min_body_lines:
            return PolicyDecision(False, f"body is below min-body-lines ({min_body_lines})")
        ####
        min_body_statements = _effective(rule.min_body_statements, self.min_body_statements)
        if max(suite_statement_counts, default=0) < min_body_statements:
            return PolicyDecision(
                False,
                f"body is below min-body-statements ({min_body_statements})",
            )
        ####
        min_clauses = _effective(rule.min_clauses, self.min_clauses)
        if clause_count < min_clauses:
            return PolicyDecision(False, f"has fewer than min-clauses ({min_clauses})")
        ####
        min_depth = _effective(rule.min_depth, self.min_depth)
        if depth < min_depth:
            return PolicyDecision(False, f"depth is below min-depth ({min_depth})")
        ####
        max_depth = _effective(rule.max_depth, self.max_depth)
        if max_depth is not None and depth > max_depth:
            return PolicyDecision(False, f"depth exceeds max-depth ({max_depth})")
        ####
        return PolicyDecision(True, "selected")
    ####
####


# opaque-boundary: TOML tables contain heterogeneous values until each setting is validated.
Settings = Mapping[str, object]


@dataclass(frozen=True, slots=True)
class PerFileOverride:
    """One ordered TOML override resolved relative to its configuration file."""

    index: int
    patterns: tuple[str, ...]
    settings: Settings
####


class DiscoveryConfig(NamedTuple):
    """Scan-wide ignore discovery settings loaded from one configuration file.

    ``detect_vcs`` is ``None`` when the file does not set the key, so callers keep
    the default of detecting a workspace. ``ignore_root`` is an absolute path
    resolved against the configuration directory, or ``None`` when unset.
    Existence is checked later, when a scan uses the path.
    """

    detect_vcs: bool | None
    ignore_root: Path | None
####


@dataclass(frozen=True, slots=True)
class _PolicyConfiguration:
    """A base policy, discovery settings, and per-file overrides from one TOML file."""

    policy: MarkerPolicy
    directory: Path
    overrides: tuple[PerFileOverride, ...]
    discovery: DiscoveryConfig
####


@dataclass(frozen=True, slots=True)
class _SelectionState:
    """The atomic result of applying preset and selector settings."""

    selected: frozenset[BoundaryKind]
    selector_extensions: frozenset[BoundaryKind]
    selector_exclusions: frozenset[BoundaryKind]
    final_case_only: bool
####


def _effective(override: _Setting | None, default: _Setting) -> _Setting:
    return default if override is None else override
####


def statements_policy(*, mark_stubs: bool = False) -> MarkerPolicy:
    """Return the recommended policy for complete statements and final cases."""
    return MarkerPolicy(
        selected=STATEMENTS_BOUNDARY_KINDS,
        stub_policy="mark" if mark_stubs else "skip",
        final_case_only=True,
    )
####


def _selection_state(
    policy: MarkerPolicy,
    *,
    preset: str | None,
    select: tuple[str, ...] | None,
    extend_select: tuple[str, ...],
    ignore: tuple[str, ...],
    reset_preset_arithmetic: bool,
    reset_select_arithmetic: bool,
) -> _SelectionState:
    """Resolve selector layers and preset-only constraints as one transition."""
    base_selection = policy.selected
    extensions = policy.selector_extensions
    exclusions = policy.selector_exclusions
    final_case_only = policy.final_case_only
    if preset is not None:
        if preset not in PRESETS:
            raise PolicyError(f"unknown preset {preset!r}; expected one of {', '.join(PRESETS)}", "preset")
        ####
        base_selection = PRESETS[preset]
        final_case_only = preset in FINAL_CASE_ONLY_PRESETS
        if reset_preset_arithmetic:
            extensions = frozenset[BoundaryKind]()
            exclusions = frozenset[BoundaryKind]()
        ####
    ####
    if select is not None:
        with _setting("select"):
            base_selection = expand_selectors(select)
        ####
        final_case_only = False
        if reset_select_arithmetic:
            extensions = frozenset[BoundaryKind]()
            exclusions = frozenset[BoundaryKind]()
        ####
    ####
    with _setting("extend-select"):
        extensions |= expand_selectors(extend_select)
    ####
    with _setting("ignore"):
        exclusions |= expand_selectors(ignore)
    ####
    return _SelectionState(
        selected=(base_selection | extensions) - exclusions,
        selector_extensions=extensions,
        selector_exclusions=exclusions,
        final_case_only=final_case_only,
    )
####


def expand_selectors(selectors: tuple[str, ...]) -> frozenset[BoundaryKind]:
    """Expand exact selector names, groups, and namespace prefixes."""
    expanded: set[BoundaryKind] = set()
    for selector in selectors:
        name = selector.strip().casefold()
        if not name:
            raise PolicyError("selector names must not be empty")
        ####
        group = SELECTOR_GROUPS.get(name)
        if group is not None:
            expanded.update(group)
            continue
        ####
        try:
            expanded.add(BoundaryKind(name))
            continue
        except ValueError:
            pass
        ####
        prefix = f"{name}."
        prefixed: set[BoundaryKind] = {kind for kind in ALL_BOUNDARY_KINDS if str(kind).startswith(prefix)}
        if prefixed:
            expanded.update(prefixed)
            continue
        ####
        suggestion = _selector_suggestion(name)
        message = f'unknown selector "{selector}"'
        if suggestion is not None:
            message += f'; did you mean "{suggestion}"?'
        ####
        raise PolicyError(message)
    ####
    return frozenset(expanded)
####


def _selector_suggestion(selector: str) -> str | None:
    candidates = sorted((*SELECTOR_GROUPS, *(str(kind) for kind in ALL_BOUNDARY_KINDS)))
    matches = get_close_matches(selector, candidates, n=1, cutoff=0.86)
    return matches[0] if matches else None
####


def selector_values(values: tuple[str, ...]) -> tuple[str, ...]:
    """Split repeatable command-line selector values on commas."""
    return tuple(part.strip() for value in values for part in value.split(","))
####


def policy_from_mapping(settings: Settings) -> MarkerPolicy:
    """Build a strict policy from a ``[tool.scope-markers]`` TOML table."""
    _validate_settings(settings, _CONFIG_KEYS, "scope-markers setting")
    _per_file_overrides(settings)
    return _apply_settings(statements_policy(), settings)
####


def policy_with_cli_overrides(
    policy: MarkerPolicy,
    *,
    preset: str | None = None,
    select: tuple[str, ...] = (),
    extend_select: tuple[str, ...] = (),
    ignore: tuple[str, ...] = (),
    skip_inline_suites: bool | None = None,
    min_span_lines: int | None = None,
    min_body_lines: int | None = None,
    min_body_statements: int | None = None,
    min_clauses: int | None = None,
    min_depth: int | None = None,
    max_depth: int | None = None,
    mark_stubs: bool = False,
) -> MarkerPolicy:
    """Apply command-line policy values after TOML settings."""
    selection = _selection_state(
        policy,
        preset=preset,
        select=selector_values(select) if select else None,
        extend_select=selector_values(extend_select),
        ignore=selector_values(ignore),
        reset_preset_arithmetic=True,
        reset_select_arithmetic=True,
    )
    rules = dict(policy.rules)
    values: dict[str, int | str | frozenset[BoundaryKind] | Mapping[BoundaryKind, RuleOverride]] = {
        "selected": selection.selected,
        "selector_extensions": selection.selector_extensions,
        "selector_exclusions": selection.selector_exclusions,
        "rules": MappingProxyType(rules),
        "final_case_only": selection.final_case_only,
    }
    for key, value in (
        ("skip_inline_suites", skip_inline_suites),
        ("min_span_lines", min_span_lines),
        ("min_body_lines", min_body_lines),
        ("min_body_statements", min_body_statements),
        ("min_clauses", min_clauses),
        ("min_depth", min_depth),
        ("max_depth", max_depth),
    ):
        if value is not None:
            values[key] = value
        ####
    ####
    if mark_stubs:
        values["stub_policy"] = "mark"
    ####
    updated = replace(policy, **values)
    _validate_policy(updated)
    return updated
####


def load_policy(config: Path | None) -> MarkerPolicy:
    """Load one explicit TOML configuration file or return the statements policy."""
    return _load_configuration(config).policy
####


def load_discovery_config(config: Path | None) -> DiscoveryConfig:
    """Return scan-wide discovery settings from one configuration file.

    A missing file argument yields unset values. Relative ``ignore-root`` paths
    are resolved against the configuration file's directory. Marker-policy keys
    are not validated here, so listing and stripping can still read discovery
    settings from a file whose selectors are invalid.
    """
    if config is None:
        return _empty_discovery()
    ####
    try:
        with config.open("rb") as stream:
            document: object = tomllib.load(stream)
        ####
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise PolicyError(f"{display_path(config)}: {error}") from error
    ####
    directory = config.resolve().parent
    if config.name == "pyproject.toml":
        project = _table(document, f"{display_path(config)} root")
        tool = project.get("tool")
        if tool is None:
            return _empty_discovery()
        ####
        settings = _table(tool, f"{display_path(config)} tool table").get("scope-markers")
    else:
        settings = document
    ####
    if settings is None:
        return _empty_discovery()
    ####
    try:
        table = _table(settings, f"{display_path(config)} scope-markers settings")
        return _discovery_from_mapping(table, directory)
    except PolicyError as error:
        raise _located_error(config, error) from error
    ####
####


def resolve_policy(config: Path | None, path: Path) -> MarkerPolicy:
    """Resolve one configuration's ordered per-file overrides for ``path``."""
    return resolve_with_overrides(config, path).policy
####


class PolicyResolution(NamedTuple):
    """Policy after applying the matching overrides in declaration order."""

    policy: MarkerPolicy
    overrides: tuple[PerFileOverride, ...]
####


def resolve_with_overrides(config: Path | None, path: Path) -> PolicyResolution:
    """Return the policy and matching overrides in declaration order."""
    configuration = _load_configuration(config)
    matched: list[PerFileOverride] = []
    policy = configuration.policy
    for override in configuration.overrides:
        if _matches_per_file_pattern(path, configuration.directory, override.patterns):
            matched.append(override)
            try:
                with _setting("per-file", override.index):
                    policy = _apply_settings(policy, override.settings)
                ####
            except PolicyError as error:
                if config is None:
                    raise
                ####
                raise _located_error(config, error) from error
            ####
        ####
    ####
    return PolicyResolution(policy=policy, overrides=tuple(matched))
####


def _discovery_from_mapping(settings: Settings, directory: Path) -> DiscoveryConfig:
    """Return discovery settings from a validated configuration table.

    ``ignore-root`` is resolved against ``directory`` when the value is relative.
    """
    detect_vcs = _bool(settings["detect-vcs"], "detect-vcs") if "detect-vcs" in settings else None
    if "ignore-root" not in settings:
        return DiscoveryConfig(detect_vcs=detect_vcs, ignore_root=None)
    ####
    raw = settings["ignore-root"]
    if not isinstance(raw, str) or not raw:
        raise PolicyError("ignore-root must be a non-empty path string", "ignore-root")
    ####
    candidate = Path(raw)
    resolved = candidate if candidate.is_absolute() else directory / candidate
    return DiscoveryConfig(detect_vcs=detect_vcs, ignore_root=resolved.expanduser().resolve(strict=False))
####


def _empty_discovery() -> DiscoveryConfig:
    """Return unset discovery settings."""
    return DiscoveryConfig(detect_vcs=None, ignore_root=None)
####


def _load_configuration(config: Path | None) -> _PolicyConfiguration:
    if config is None:
        return _PolicyConfiguration(statements_policy(), Path().absolute(), (), _empty_discovery())
    ####
    try:
        with config.open("rb") as stream:
            document: object = tomllib.load(stream)
        ####
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise PolicyError(f"{display_path(config)}: {error}") from error
    ####
    directory = config.resolve().parent
    if config.name == "pyproject.toml":
        project = _table(document, f"{display_path(config)} root")
        tool = project.get("tool")
        if tool is None:
            return _PolicyConfiguration(statements_policy(), directory, (), _empty_discovery())
        ####
        settings = _table(tool, f"{display_path(config)} tool table").get("scope-markers")
    else:
        settings = document
    ####
    if settings is None:
        return _PolicyConfiguration(statements_policy(), directory, (), _empty_discovery())
    ####
    try:
        table = _table(settings, f"{display_path(config)} scope-markers settings")
        return _PolicyConfiguration(
            policy_from_mapping(table),
            directory,
            _per_file_overrides(table),
            _discovery_from_mapping(table, directory),
        )
    except PolicyError as error:
        raise _located_error(config, error) from error
    ####
####


def _apply_settings(policy: MarkerPolicy, settings: Settings) -> MarkerPolicy:
    selection = _selection_state(
        policy,
        preset=(_string(settings, "preset", "statements") if "preset" in settings else None),
        select=(_string_array(settings, "select") if "select" in settings else None),
        extend_select=_string_array(settings, "extend-select"),
        ignore=_string_array(settings, "ignore"),
        reset_preset_arithmetic=False,
        reset_select_arithmetic=False,
    )
    rules = dict(policy.rules)
    policy = _replace_filters(
        replace(
            policy,
            selected=selection.selected,
            selector_extensions=selection.selector_extensions,
            selector_exclusions=selection.selector_exclusions,
            rules=MappingProxyType(rules),
            final_case_only=selection.final_case_only,
        ),
        settings,
    )
    if "rules" not in settings:
        return policy
    ####
    rules.update(_rules_from_mapping(settings["rules"]))
    return replace(policy, rules=MappingProxyType(rules))
####


def _per_file_overrides(settings: Settings) -> tuple[PerFileOverride, ...]:
    """Return per-file rules in configuration order, or an empty tuple when none are configured."""
    raw = settings.get("per-file")
    if raw is None:
        return ()
    ####
    if not isinstance(raw, list):
        raise PolicyError("per-file must be an array of tables", "per-file")
    ####
    overrides: list[PerFileOverride] = []
    for index, item in enumerate(cast(list[object], raw), start=1):
        with _setting("per-file", index):
            table = _table(item, f"per-file override {index}")
            _validate_settings(table, _PER_FILE_KEYS, f"per-file override {index} setting")
            patterns = _string_array(table, "patterns")
            if not patterns:
                raise PolicyError(f"per-file override {index} requires at least one pattern")
            ####
            if any(not pattern for pattern in patterns):
                raise PolicyError(f"per-file override {index} patterns must not be empty")
            ####
            overrides.append(
                PerFileOverride(
                    index=index,
                    patterns=patterns,
                    settings=MappingProxyType({key: value for key, value in table.items() if key != "patterns"}),
                )
            )
        ####
    ####
    return tuple(overrides)
####


def _matches_per_file_pattern(path: Path, directory: Path, patterns: tuple[str, ...]) -> bool:
    lexical = path.absolute()
    resolved = path.resolve(strict=False)
    try:
        lexical_relative = lexical.relative_to(directory).as_posix()
    except ValueError:
        lexical_relative = None
    ####
    candidates = [path.name, lexical.as_posix(), resolved.as_posix()]
    if lexical_relative is not None:
        candidates.append(lexical_relative)
    ####
    return any(fnmatchcase(candidate, pattern) for candidate in candidates for pattern in patterns)
####


def _validate_settings(settings: Settings, allowed: frozenset[str], description: str) -> None:
    unknown = set(settings) - allowed
    if unknown:
        raise PolicyError(f"unknown {description}: {min(unknown)!r}", min(unknown))
    ####
####


def find_config(start: Path) -> Path | None:
    """Find the nearest supported configuration, starting at ``start``."""
    lexical = start.absolute()
    directory = lexical if start.is_dir() else lexical.parent
    while True:
        for name in ("scope-markers.toml", ".scope-markers.toml", "pyproject.toml"):
            candidate = directory / name
            if candidate.is_file() and (name != "pyproject.toml" or _has_scope_markers_table(candidate)):
                return candidate
            ####
        ####
        if directory.parent == directory:
            return None
        ####
        directory = directory.parent
    ####
####


def _has_scope_markers_table(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            document: object = tomllib.load(stream)
        ####
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise PolicyError(f"{display_path(path)}: {error}") from error
    ####
    project = _table(document, f"{display_path(path)} root")
    tool = project.get("tool")
    return tool is not None and "scope-markers" in _table(tool, f"{display_path(path)} tool table")
####


def describe_policy(policy: MarkerPolicy) -> str:
    """Render a stable, human-readable policy summary."""
    selectors = ", ".join(sorted(str(kind) for kind in policy.selected)) or "(none)"
    max_depth = "unlimited" if policy.max_depth is None else str(policy.max_depth)
    return "\n".join(
        (
            f"select = [{selectors}]",
            f"skip-inline-suites = {str(policy.skip_inline_suites).lower()}",
            f"min-span-lines = {policy.min_span_lines}",
            f"min-body-lines = {policy.min_body_lines}",
            f"min-body-statements = {policy.min_body_statements}",
            f"min-clauses = {policy.min_clauses}",
            f"min-depth = {policy.min_depth}",
            f"max-depth = {max_depth}",
            f"stub-policy = {policy.stub_policy}",
        )
    )
####


def list_selectors() -> str:
    """Render the supported presets, groups, and exact selector names."""
    lines = ["presets:", *[f"  {name}" for name in PRESETS], "groups:"]
    lines.extend(f"  {name}" for name in SELECTOR_GROUPS)
    lines.append("selectors:")
    lines.extend(f"  {kind}" for kind in sorted(ALL_BOUNDARY_KINDS, key=str))
    return "\n".join(lines)
####


def _replace_filters(policy: MarkerPolicy, values: Settings) -> MarkerPolicy:
    replacements: dict[str, int | str | None] = {}
    for key in _FILTER_KEYS:
        if key not in values:
            continue
        ####
        attribute = key.replace("-", "_")
        value = values[key]
        match key:
            case "stub-policy":
                replacements[attribute] = _stub_policy(value)
            case "skip-inline-suites":
                replacements[attribute] = _bool(value, key)
            case "max-depth" if value is None:
                replacements[attribute] = None
            case _:
                replacements[attribute] = _non_negative_integer(value, key)
            ####
        ####
    ####
    updated = replace(policy, **replacements)
    _validate_policy(updated)
    return updated
####


def _rules_from_mapping(raw: object) -> dict[BoundaryKind, RuleOverride]:
    """Map each explicitly configured boundary kind to its validated rule override."""
    if raw is None:
        return {}
    ####
    rules: dict[BoundaryKind, RuleOverride] = {}
    with _setting("rules"):
        table = _table(raw, "rules")
    ####
    for selector, values in table.items():
        with _setting("rules", selector):
            kinds = expand_selectors((selector,))
            if len(kinds) != 1:
                raise PolicyError(f"rule {selector!r} must name one exact selector")
            ####
            rule_table = _table(values, f"rule {selector!r}")
            unknown = set(rule_table) - (_RULE_KEYS | {"require"})
            if unknown:
                raise PolicyError(f"unknown setting for rule {selector!r}: {min(unknown)!r}", min(unknown))
            ####
            rule_values = _replace_filters(MarkerPolicy(selected=frozenset()), rule_table)
            require = frozenset(_string_array(rule_table, "require"))
            kind = next(iter(kinds))
            invalid_predicates = require - _PREDICATES_BY_KIND[kind]
            if invalid_predicates:
                raise PolicyError(
                    f"rule {selector!r} does not support predicate {min(invalid_predicates)!r}", "require"
                )
            ####
            rules[kind] = RuleOverride(
                skip_inline_suites=(rule_values.skip_inline_suites if "skip-inline-suites" in rule_table else None),
                min_span_lines=(rule_values.min_span_lines if "min-span-lines" in rule_table else None),
                min_body_lines=(rule_values.min_body_lines if "min-body-lines" in rule_table else None),
                min_body_statements=(rule_values.min_body_statements if "min-body-statements" in rule_table else None),
                min_clauses=rule_values.min_clauses if "min-clauses" in rule_table else None,
                min_depth=rule_values.min_depth if "min-depth" in rule_table else None,
                max_depth=rule_values.max_depth if "max-depth" in rule_table else None,
                stub_policy=rule_values.stub_policy if "stub-policy" in rule_table else None,
                require=require,
            )
        ####
    ####
    return rules
####


def _validate_policy(policy: MarkerPolicy) -> None:
    if policy.stub_policy not in {"skip", "mark"}:
        raise PolicyError("stub-policy must be 'skip' or 'mark'", "stub-policy")
    ####
    if policy.max_depth is not None and policy.max_depth < policy.min_depth:
        raise PolicyError("max-depth must be greater than or equal to min-depth", "max-depth")
    ####
####


def _string(settings: Settings, key: str, default: str) -> str:
    value = settings.get(key, default)
    if not isinstance(value, str):
        raise PolicyError(f"{key} must be a string", key)
    ####
    return value.casefold()
####


def _string_array(settings: Settings, key: str) -> tuple[str, ...]:
    """Return strings in configuration order, retaining duplicates, or an empty tuple for a missing key."""
    if key not in settings:
        return ()
    ####
    value = settings[key]
    if not isinstance(value, list):
        raise PolicyError(f"{key} must be an array of strings", key)
    ####
    strings: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str):
            raise PolicyError(f"{key} must be an array of strings", key)
        ####
        strings.append(item)
    ####
    return tuple(strings)
####


def _table(value: object, description: str) -> Settings:
    """Map string keys from a TOML table to raw values awaiting setting-specific validation."""
    if not isinstance(value, dict):
        raise PolicyError(f"{description} must be a table")
    ####
    # opaque-boundary: Only the keys have been checked before individual TOML settings are parsed.
    table: dict[str, object] = {}
    for key, item in cast(dict[object, object], value).items():
        if not isinstance(key, str):
            raise PolicyError(f"{description} keys must be strings")
        ####
        table[key] = item
    ####
    return table
####


def _bool(value: object, key: str) -> bool:
    if not isinstance(value, bool):
        raise PolicyError(f"{key} must be true or false", key)
    ####
    return value
####


def _non_negative_integer(value: object, key: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise PolicyError(f"{key} must be a non-negative integer", key)
    ####
    return value
####


def _stub_policy(value: object) -> str:
    if not isinstance(value, str) or value.casefold() not in {"skip", "mark"}:
        raise PolicyError("stub-policy must be 'skip' or 'mark'", "stub-policy")
    ####
    return value.casefold()
####
