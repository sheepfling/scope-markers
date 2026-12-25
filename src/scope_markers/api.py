"""Stable programmatic API for scope-marker formatting.

Import public formatting, discovery, policy, and Markdown operations from this
module. The implementation remains private so its internals can evolve without
requiring callers to depend on private names.
"""

from ._discovery import discover_python_files, python_files
from ._errors import ScopeMarkersError
from ._implementation import (
    __version__,
    explain_file,
    explain_source,
    format_source,
    inspect_file,
    inspect_stripped_file,
    process_file,
    strip_file,
)
from ._markdown import (
    format_markdown_source,
    inspect_markdown_file,
    process_markdown_file,
)
from ._policy import (
    BoundaryKind,
    MarkerPolicy,
    PolicyDecision,
    PolicyError,
    describe_policy,
    expand_selectors,
    find_config,
    load_policy,
    resolve_policy,
    statements_policy,
)
from ._syntax import strip_markers
from ._types import BoundaryExplanation, DiscoveryResult, FileInspection, ProcessingResult, ScopeBoundary

__all__ = (
    "BoundaryExplanation",
    "BoundaryKind",
    "DiscoveryResult",
    "FileInspection",
    "MarkerPolicy",
    "PolicyDecision",
    "PolicyError",
    "ProcessingResult",
    "ScopeBoundary",
    "ScopeMarkersError",
    "__version__",
    "describe_policy",
    "discover_python_files",
    "expand_selectors",
    "explain_file",
    "explain_source",
    "find_config",
    "format_markdown_source",
    "format_source",
    "inspect_file",
    "inspect_markdown_file",
    "inspect_stripped_file",
    "load_policy",
    "process_file",
    "process_markdown_file",
    "python_files",
    "resolve_policy",
    "statements_policy",
    "strip_file",
    "strip_markers",
)
