# Changelog

## 0.0.4 (unreleased)

- When Git cannot interpret a discovered repository, ignore discovery now names the `.git`
  path that was found. The diagnostic suggests `git -C <directory> rev-parse --show-toplevel`
  so Git can print its own explanation, `--no-detect-vcs` to skip repository detection while
  `.gitignore` files are still followed, or `--no-ignore` to skip ignore rules. Files normally
  excluded by `.gitignore` are processed only after `--no-ignore`. Git stderr stays withheld,
  and the scan still fails without writing files.
- Add `--ignore-root PATH` to stop workspace and ignore-file discovery above `PATH`. `PATH`
  itself and its descendants still apply. A scan path outside `PATH`, or a `PATH` that is
  missing or not a directory, is a usage error and writes no files.
- Add `--detect-vcs` / `--no-detect-vcs` (default on). `--no-detect-vcs` detects no workspace
  and runs no version-control client, but `.gitignore` files are still followed from
  `--ignore-root` when given, otherwise from the scan directory down. `--no-ignore` still
  skips ignore rules completely and cannot be combined with these options.
- Configuration may set `ignore-root` and `detect-vcs`. Command-line flags override those values.
  A relative configured `ignore-root` is resolved against the configuration file's directory.
  `--show-settings` reports the effective values. The Python discovery API accepts
  `ignore_root` and `detect_vcs` with defaults that keep the previous behaviour.
- Require `ignore-walk` 0.0.4. Empty or otherwise invalid `.git` directories are skipped during
  workspace discovery, so a scan of `./src` can proceed when a stray `.git` directory sits
  several folders above a project with no repository. A broken `.git` file and an unreadable
  Git marker still fail with exit status 2 and write no files.

## 0.0.3

- Recursive scans now use `ignore-walk` to skip ignored files and retain files known to be tracked.
  Discovery can run installed version control clients. Explicit files still bypass recursive exclusions.
- Use `--no-ignore` or `respect_ignores=False` in the discovery API to restore the previous scan behavior.
  Built-in directory exclusions and `--exclude` remain independent.

## 0.0.2

### CLI and editor support

- Use `--check` for an explicit read-only check and `--list-files` to preview which files a scan will include.
- Pipe source through `scope-markers -` to write formatted code to stdout. Use `--stdin-filename` to apply the
  intended file's configuration without writing to that path. Use `--check -` or `--diff -` for a report or patch.
- Add `--statistics` for file counts and `--output-format json` for automation. Empty scans now report
  `no matching files` and still exit with status 0.
- Show the configuration source, matching per-file overrides and effective rules in `--show-settings`.
  Explain file opt-outs in `--explain`, suggest closer selector names and report configuration lines when available.

### Changes for existing scripts

- Spell out long options. Abbreviations such as `--fi` no longer trigger `--fix`. Options can appear between
  paths, and `--` ends option parsing. Conflicting modes and extra paths on inspection commands now produce usage errors.
- Remove `--config` and `--isolated` from `--strip` commands. Stripping skips policy discovery and now rejects
  these previously ignored flags.
- Discovery and policy errors prevent all writes. With `--fix --fail-fast`, successful fixes continue until an
  error occurs. Writes remain atomic per file, so earlier fixes can remain after a later parse or write error.
- Repeated policy diagnostics appear once. Text summaries use `1 file` for a single file.

### Python API

- `discover_python_files` returns `DiscoveryResult(files, errors)`. `process_file`, `strip_file` and
  `process_markdown_file` return `ProcessingResult(changed, error)`. Import both types from `scope_markers.api`.
  Existing tuple unpacking, indexing and equality comparisons continue to work.

## 0.0.1

- Documented how to preserve marker styles and run Ruff formatting before regenerating markers.
- Added Python 3.15 to CI and tested the oldest and newest supported interpreters on Linux and Windows.
- Consolidated linting on Ruff and retained strict Pyright checks.
- Removed duplicate CI runs for pull requests and cancelled superseded runs.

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
