# Changelog

## 0.0.1 (planned)

- Return `DiscoveryResult` and `ProcessingResult` named tuples from the file APIs, preserving tuple order.
- Add explicit checks, file listing, stdin filtering, JSON reports and file statistics.
- Reject abbreviated options, conflicting modes and extra inspection paths. Accept options between file paths.
- Preflight discovery before writes. In fix mode, fail fast on errors while continuing past successful changes.
- Report empty discovery, file opt-outs, resolved policy sources, rule overrides and configuration error locations.
- Clarify early-final release expectations and repeatable Ruff composition.
- Correct marker-style and development-tool documentation.
- Add Python 3.15 to the Linux/Windows CI matrix, using oldest/newest lanes.
- Remove redundant Flake8 tooling; retain Ruff lint and strict Pyright checks.
- Avoid duplicate branch/PR runs and cancel superseded CI runs.

## 0.0.1a0

- Covers every compound-statement family in the Python 3.11–3.14 grammar.
- Adds `--diff`, `--quiet`, `--version`, and `--mark-stubs`.
- Correctly handles bare-CR and locally mixed newline files.
- Uses physical Python line boundaries rather than broad Unicode `splitlines()`.
- Handles tabs and leading form-feed characters using Python indentation expansion.
- Preserves BOMs, declared source encodings, and executable permission bits.
- Uses atomic replacement and preserves explicit symlinks.
- Skips recursively discovered symlink targets and common generated trees.
- Reports missing and non-Python explicit paths instead of silently succeeding.
- Reports tokenizer failures with line and column information.
- Verifies AST-shape preservation and formatter idempotence.
- Initial isolated AST-based checker and fixer extracted from the IMU error-model
  repository.
