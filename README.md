# Scope Markers

[![Python 3.11-3.15][python-badge]][python]

**Explicit visual endings for Python's indented compound statements.**

Scope Markers is an opinionated Python formatter that inserts
standalone `####` comments at selected compound-statement and clause boundaries.

It can apply one consistent convention everywhere, or use a fine-grained policy based on
AST structure, body size, nesting depth, file patterns, and statement-specific predicates.
It can also format Python code inside Markdown fences.

Scope Markers is deterministic, idempotent, reversible with `--strip`, and guarded by an
AST-equivalence check. Its markers are ordinary Python comments and have no runtime effect.
The recommended default is the `statements` preset: it closes complete compound statements
and adds one marker for the final `match` case before the enclosing `match` marker.

## What it does

- marks complete functions, classes, conditionals, loops, context managers, exception
  handlers, and pattern matches;
- optionally marks individual `if`, loop, `try`, and `match case` suites;
- supports density presets from definitions-only through every available clause;
- filters markers by inline layout, line span, statement count, clause count, and depth;
- supports strict project configuration, per-selector rules, and ordered per-file overrides;
- formats standalone `python`, `py`, and `python3` Markdown fences with `--markdown`;
- supports file and next-boundary opt-out directives;
- respects version control ignore rules during recursive scans;
- checks, diffs, fixes, or strips markers.

## Example

```diff
 def absolute(value: int) -> int:
     if value < 0:
         return -value
+    ####
     return value
+####
```

A marker's indentation identifies the statement it closes. Unlike `# end if` or
`# end function`, `####` copies no name or clause label that can become stale. Scope
Markers removes recognized managed markers and regenerates their canonical placement from
parsed source.

`####` is the default marker style. For compatibility with an existing file, a standalone
run of two or more hash characters such as `###` or `#####` establishes that file's local
style, which formatting preserves. Hash comments containing text, such as `### section`,
are ordinary comments. Mixing standalone styles in one file is rejected so the boundary
convention remains unambiguous.

This is a project convention, not a claim about universal Python style. Use it where
visible closing boundaries make code easier for your team to scan.

## Installation

Scope Markers requires Python 3.11 or newer. Installation includes
[ignore-walk](https://pypi.org/project/ignore-walk/) and its Pydantic dependency.

Install the published package with `uv`:

```bash
uv tool install scope-markers
```

Or with `pipx`:

```bash
pipx install scope-markers
```

For a one-off invocation:

```bash
uvx scope-markers --diff .
```

From a local checkout, change into its directory and use `uv tool install .`,
`pipx install .`, or `python -m pip install -e .` inside a virtual environment.

The installed command and module entry point are equivalent:

```bash
scope-markers --help
python -m scope_markers --help
```

## Quick start

Check files without modifying them:

```bash
scope-markers .
```

Inspect or apply the proposed changes:

```bash
scope-markers --diff .
scope-markers --fix .
```

Remove managed markers:

```bash
scope-markers --strip --diff .
scope-markers --strip --fix .
```

Format eligible Python fences in Markdown:

```bash
scope-markers --markdown --diff README.md docs
scope-markers --markdown --fix README.md docs
```

The default invocation is check mode. It reports files that need changes, returns status
`1`, and leaves the files untouched.

For an explicit read-only check, use `scope-markers --check src tests`. Preview discovery with
`scope-markers --list-files src tests`. Options may appear between paths. Spell long options in full and put `--`
before paths beginning with a dash.

**Before stripping**, preview the diff. Python `--strip` removes standalone markers even in files with
`# scope-markers: off`. Opted-out Markdown fences stay untouched.

## Editor and shell pipelines

Use a single `-` to read standard input. By default the command writes the complete formatted source to standard
output, including when the input is already clean. The virtual filename selects the configuration, per-file
overrides and diagnostic label. Scope Markers never opens that path for writing.

```bash
scope-markers --stdin-filename src/app.py - < src/app.py > formatted.py
scope-markers --check --stdin-filename src/app.py - < src/app.py
scope-markers --diff --stdin-filename src/app.py - < src/app.py
scope-markers --strip - < formatted.py > stripped.py
scope-markers --markdown --stdin-filename README.md - < README.md > preview.md
```

Use a separate output file. Redirecting to the input path truncates it before the program starts.
The default name is `stdin.py` or `stdin.md` with `--markdown`. The filter preserves Python encoding declarations
and newline conventions. With stdin, `--fix` also writes to stdout. Choose `--check` for a status report or
`--diff` for a patch. Use `./-` to address a file literally named `-`.

## Choose a marker density

The built-in presets cover the common policies:

| Preset                     | Boundaries selected                                          |
| -------------------------- | ------------------------------------------------------------ |
| `none`                     | No generated markers                                         |
| `definitions`              | Complete functions and classes                               |
| `logic`                    | Complete control-flow statements plus the final `match case` |
| `statements` (recommended) | Complete compound statements plus the final `match case`     |
| `all`                      | Every supported statement and clause boundary                |

`statements` is the default and recommended preset for a clear, low-noise boundary
convention. Use `definitions` when only functions, methods, and classes should be closed;
use `logic` when definitions should remain untouched but control-flow scopes should be
closed. Use `all` when you also want markers after intermediate branches and every `match`
case.

For the same source, the tiers differ like this:

```text
definitions: closes functions, methods, and classes
logic:       closes if/else, loops, try blocks, match, and the final case
statements:  definitions + logic (recommended)
all:         statements + every intermediate clause and match case
```

Example source:

````text
def load(value):
    if value:
        return value
    else:
        return None
````

`definitions` adds one marker after the function. `logic` adds one marker after the
`if`/`else` chain. `statements` adds both. `all` also adds a marker after each selected
branch when there are intermediate clauses.

```bash
scope-markers --preset definitions --fix src
scope-markers --preset logic --fix src
scope-markers --preset statements --fix src
scope-markers --preset statements --ignore clause.match.case --fix src
```

## Marker policy

A policy has three independent layers:

1. **Selection** chooses which kinds of boundaries are eligible.
2. **Shape filters** decide how substantial a candidate must be.
3. **Overrides** specialize a selector or a set of matching files.

This avoids a separate boolean option for every Python statement form.

### Boundary selectors

`statement.*` selectors close a complete compound statement:

| Selector             | Boundary                                          |
| -------------------- | ------------------------------------------------- |
| `statement.function` | Complete standalone or nested `def` / `async def` |
| `statement.method`   | Complete `def` or `async def` directly in a class |
| `statement.class`    | Complete `class`                                  |
| `statement.if`       | Complete `if` / `elif` / `else` chain             |
| `statement.for`      | Complete `for` or `async for`, including `else`   |
| `statement.while`    | Complete `while`, including `else`                |
| `statement.with`     | Complete `with` or `async with`                   |
| `statement.try`      | Complete `try`, handlers, `else`, and `finally`   |
| `statement.match`    | Complete `match`                                  |

`clause.*` selectors close one suite within a compound statement:

| Selector             | Boundary                           |
| -------------------- | ---------------------------------- |
| `clause.if.body`     | Initial `if` suite                 |
| `clause.if.elif`     | Each `elif` suite                  |
| `clause.if.else`     | Final `else` suite                 |
| `clause.for.body`    | Primary `for` or `async for` suite |
| `clause.for.else`    | Loop `else` suite                  |
| `clause.while.body`  | Primary `while` suite              |
| `clause.while.else`  | Loop `else` suite                  |
| `clause.try.body`    | Initial `try` suite                |
| `clause.try.except`  | Each `except` or `except*` suite   |
| `clause.try.else`    | `try`-`else` suite                 |
| `clause.try.finally` | `finally` suite                    |
| `clause.match.case`  | Each `case` suite                  |

Selectors may be exact names, groups, or namespace prefixes. The groups are
`complete-statements`, `definitions`, `logic`, `statements`, `clauses`, `conditionals`, `loops`, `contexts`,
`exceptions`, and `patterns`.

For example, `clause.if` expands to every `clause.if.*` selector:

```bash
scope-markers --select clause.if --diff src
```

Use `--list-selectors` to print the selectors, groups, and presets supported by the
installed version.

### Selection arithmetic

Selection is resolved in this order:

1. `preset` establishes the base policy.
2. `select` replaces the preset selection when present.
3. `extend-select` adds selectors.
4. `ignore` subtracts selectors.

For example:

```toml
[tool.scope-markers]
preset = "statements"
ignore = ["statement.if"]
extend-select = ["clause.if.else"]
```

This marks complete compound statements except complete `if` chains, while still marking
the final `else` suite when one exists.

Unknown settings, selectors, predicates, and values are errors rather than silent no-ops.

### Shape filters

Shape filters are objective and independent:

| Setting               | Meaning                                                     |
| --------------------- | ----------------------------------------------------------- |
| `skip-inline-suites`  | Skip suites whose body begins on the header line            |
| `min-span-lines`      | Minimum physical span from candidate header through its end |
| `min-body-lines`      | Minimum physical-line span of an owned suite                |
| `min-body-statements` | Minimum direct AST statements in an owned suite             |
| `min-clauses`         | Minimum number of suites owned by the candidate             |
| `min-depth`           | Minimum compound-statement nesting depth                    |
| `max-depth`           | Maximum compound-statement nesting depth                    |
| `stub-policy`         | `skip` or `mark` docstring-only and ellipsis-only functions |

These filters answer different questions. A multiline call can occupy several physical
lines while remaining one direct statement:

```python
if ready:
    run(
        first,
        second,
    )
####
```

`min-body-lines = 2` may keep that boundary. `min-body-statements = 2` skips it.

### Project configuration

Configure Scope Markers in `pyproject.toml`:

```toml
[tool.scope-markers]
preset = "statements"
skip-inline-suites = true
min-body-lines = 2
stub-policy = "skip"

[tool.scope-markers.rules."statement.function"]
min-body-lines = 1

[tool.scope-markers.rules."statement.if"]
require = ["has-else"]

[[tool.scope-markers.per-file]]
patterns = ["tests/**"]
extend-select = ["clause.match.case"]

[[tool.scope-markers.per-file]]
patterns = ["tests/unit/**"]
min-body-lines = 1
```

The complete accepted configuration shape is:

```toml
[tool.scope-markers]
preset = "statements"               # none, definitions, logic, statements, all
# select = ["definitions"]          # replace the preset selection
extend-select = ["clause.if"]       # add selectors, groups, or prefixes
ignore = ["clause.match.case"]      # subtract selectors
# ignore-root = "."                 # stop ignore discovery above this directory
# detect-vcs = true                 # detect a version-control workspace
skip-inline-suites = true
min-span-lines = 2
min-body-lines = 2
min-body-statements = 1
min-clauses = 1
min-depth = 0
max-depth = 4
stub-policy = "skip"                # skip or mark
```

A selector-specific rule inherits every global value it does not override:

```toml
[tool.scope-markers.rules."statement.if"]
min-body-lines = 1
require = ["has-else"]
```

Supported predicates include:

| Applies to         | Predicates                                                        |
| ------------------ | ----------------------------------------------------------------- |
| General candidates | `nested`, `module-level`, `class-level`, `function-level`, `stub` |
| `statement.if`     | `has-elif`, `has-else`                                            |
| `statement.try`    | `multiple-handlers`, `has-finally`                                |
| `statement.match`  | `multiple-cases`                                                  |

`require` is valid only inside a selector rule.

### Per-file policy

Each `[[tool.scope-markers.per-file]]` table requires one or more `patterns` and may
contain the global filters, `preset`, `select`, `extend-select`, `ignore`, and selector
rules.

Patterns are matched relative to the configuration file and also against the basename and
absolute path. Matching tables are applied in declaration order. Later scalar settings
replace earlier values; `extend-select` and `ignore` remain additive and subtractive.

```toml
[[tool.scope-markers.per-file]]
patterns = ["generated/**", "vendor/**"]
preset = "none"

[[tool.scope-markers.per-file]]
patterns = ["tests/**"]
extend-select = ["clause.match.case"]
ignore = ["statement.if"]
```

A policy exclusion still reads the file. Use `--exclude` when the path should not be
discovered or processed at all.

### Configuration discovery and inspection

For each processed file, the CLI finds the nearest `scope-markers.toml`,
`.scope-markers.toml`, or `pyproject.toml` containing `[tool.scope-markers]`.

Use:

```bash
scope-markers --config path/to/pyproject.toml src
scope-markers --isolated src
scope-markers --show-settings src/example.py
scope-markers --explain src/example.py
```

- `--config PATH` forces one configuration file.
- `--isolated` ignores discovered configuration.
- `--show-settings PATH` prints the config path, matching overrides with their settings in order,
  effective selectors, final-case behavior, filters and rule overrides. The path may be a proposed filename.
- `--explain PATH` reports every candidate and why it is marked or skipped.

Command-line policy settings override configuration.

### Common policy recipes

Definitions only:

```toml
[tool.scope-markers]
preset = "definitions"
```

Logic scopes only:

```toml
[tool.scope-markers]
preset = "logic"
```

This leaves function, method, and class bodies untouched while closing control-flow
statements and the final case of each `match`.

Complete statements without branch or case markers:

```toml
[tool.scope-markers]
select = ["complete-statements"]
```

Only final `else` suites:

```toml
[tool.scope-markers]
select = ["clause.if.else"]
```

Only substantial `if` chains with a final `else`:

```toml
[tool.scope-markers]
select = ["statement.if"]
skip-inline-suites = true
min-body-lines = 2
min-body-statements = 2

[tool.scope-markers.rules."statement.if"]
require = ["has-else"]
```

## Markdown code fences

Markdown support is opt-in. Scope Markers does not reflow or lint Markdown; it formats
Python source inside eligible fenced blocks.

```bash
scope-markers --markdown README.md docs
scope-markers --markdown --diff README.md docs
scope-markers --markdown --fix README.md docs
scope-markers --markdown --strip --fix README.md docs
```

Only standalone fences labeled `python`, `py`, or `python3` are processed. Other Markdown
content and non-Python fences remain unchanged. Each eligible fence must be valid as a
standalone Python source fragment; one fence cannot continue a class or function from
another fence.

For example, this Markdown:

````text
```python
def load(path: str) -> str:
    with open(path, encoding="utf-8") as stream:
        return stream.read()
```
````

becomes:

````markdown
```python
def load(path: str) -> str:
    with open(path, encoding="utf-8") as stream:
        return stream.read()
    ####
####
```
````

Unterminated outer fences are preserved rather than partially rewritten.

### Literal and instructional examples

An eligible Python fence that intentionally demonstrates unformatted source needs an
opt-out directive as its first non-empty line:

````markdown
```python
# scope-markers: off
if ready:
    run()
```
````

The equivalent `# no-scope-markers` and `# scope-markers=ignore` comments are also
accepted in Markdown fences. Keep the directive inside the code block rather than in the
fence info string.

For documentation that should not display a directive, use a `text` or `diff` fence, or
place the nested example inside a longer outer fence. This keeps the README itself stable
when checked with `scope-markers --markdown`.

An opted-out Markdown fence remains untouched, including during `--strip`.

## Source directives

### Disable one Python file

Place this comment on the first non-empty line:

```python
# scope-markers: off

def generated_module_entry() -> None:
    pass
```

Normal marker formatting leaves the file untouched. Explicit `--strip` still removes Python markers.

### Ignore the next boundary

Place `ignore-next` immediately before the selected scope. Decorators may follow the
directive. Nested candidates remain eligible:

```python
# scope-markers: ignore-next
@generated
class GeneratedContainer:
    def useful_helper(self) -> None:
        pass
    ####
```

This suppresses the class boundary but retains the function boundary.

For a legacy class or function whose entire nested region should remain untouched, use
`ignore-next-block` instead:

```python
# scope-markers: ignore-next-block
class LegacyContainer:
    def old_method(self) -> None:
        pass
```

This suppresses the selected boundary and every nested boundary beneath it. The ordinary
`ignore-next` directive remains the one-boundary form.

There is currently no range-based `off` / `on` directive. Use a per-file policy for a
generated or vendor tree.

## Discovery and file types

With no paths, the current directory is scanned recursively. Multiple files and
directories may be supplied. Each directory scan uses the nearest version control workspace.
Ignored files are skipped unless the client identifies them as tracked. For example, a tracked
`generated/schema.py` remains eligible even when `generated/` is in `.gitignore`.

Discovery can run installed version control clients to check tracking status. When a client is
unavailable, portable rules may also exclude tracked files. Outside a workspace, local `.gitignore`
files apply from the scan root down. Use `--no-ignore` to skip workspace detection, client calls
and ignore rules. Use it when scanning untrusted trees. Explicit file arguments bypass these checks.

`--ignore-root PATH` is an upper limit on that discovery. Nothing above `PATH` is considered,
including workspace markers and ignore files. `PATH` itself and everything below it still apply.
A relative command-line path is resolved from the current directory. Configuration may set
`ignore-root`; a relative value is resolved against the configuration file's directory. The
command line overrides configuration. A scan path outside `PATH`, or a `PATH` that does not
exist or is not a directory, is a usage error and writes no files.

`--detect-vcs` / `--no-detect-vcs` control workspace detection. The default is on, including
walking upward, so a scan of `./src` still sees the repository root `.gitignore`.
`--no-detect-vcs` detects no workspace and runs no version-control client, but `.gitignore`
files are still followed: from `--ignore-root` down when that option is given, otherwise from
the scan directory down. `--detect-vcs` exists so a command line can override
`detect-vcs = false` in configuration. `--no-ignore` still skips ignore rules completely.
Combining `--no-ignore` with `--ignore-root`, `--detect-vcs` or `--no-detect-vcs` is a usage
error.

If Git cannot interpret a discovered repository, the scan fails and names the `.git` path that
was found. Run `git -C <directory> rev-parse --show-toplevel` to see Git's own explanation,
use `--no-detect-vcs` to skip repository detection while `.gitignore` files are still followed,
or use `--no-ignore` to skip ignore rules. `--no-ignore` processes files normally excluded by
`.gitignore`. Discovery errors do not include Git stderr.

| Option            | Repo detection                    | Client calls                       | Ignore files                               |
| ----------------- | --------------------------------- | ---------------------------------- | ------------------------------------------ |
| default           | nearest workspace, walking upward | yes, when a client is available    | workspace rules, or scan-root `.gitignore` |
| `--ignore-root`   | workspace at or below the root    | yes, only for a workspace in range | rules at or below the root                 |
| `--no-detect-vcs` | none                              | none                               | `.gitignore` from scan root or root        |
| `--no-ignore`     | none                              | none                               | none                                       |

Compare the file lists before applying fixes.

```bash
scope-markers --list-files .
scope-markers --list-files --no-ignore .
```

Recursive discovery prunes common VCS, environment, cache, dependency, and build trees,
including `.git`, `.venv`, `.uv-cache`, `.cache`, `.pytest_cache`, `.ruff_cache`, `build`,
`dist`, `*.egg-info`, and `node_modules`.

Use `--no-default-excludes` to disable this built-in pruning. Ignore rules still apply.
Combine it with `--no-ignore` to disable both filters. Repeat `--exclude` for
project-specific generated or vendor trees:

```bash
scope-markers --exclude generated --exclude "*.generated.py" src tests
```

An exclusion may match a basename, the path relative to its scan root, or the normalized
full path. Exclusions apply to recursively discovered files and directories. An explicitly
named supported source file remains an explicit input.

Use `--mark-stubs` to include recursively discovered `.pyi` files and mark docstring-only
or ellipsis-only definitions:

```bash
scope-markers --mark-stubs --fix src
```

Opt in Python-compatible files with another extension by repeating `--include`:

```bash
scope-markers --include "*.bzl" --exclude vendor --fix .
```

Included files must parse as Python syntax under the running interpreter. Exclusions and
generated-directory pruning take precedence during recursive discovery.

Recursive discovery skips symlinked files and directories. Explicit file symlinks are
processed without replacing the link itself.

## Command-line reference

### Operation modes

| Option         | Behavior                                                            |
| -------------- | ------------------------------------------------------------------- |
| `--check`      | Check without writing (default for disk files)                      |
| `--fix`        | Apply changes atomically per file                                   |
| `--list-files` | Preview discovery without parsing source or loading marker policies |
| `--diff`       | Print a unified diff without modifying files                        |
| `--strip`      | Remove recognized managed markers instead of regenerating them      |
| `--markdown`   | Include eligible Python fences in Markdown processing               |

Choose one of `--check`, `--fix`, `--diff`, or `--list-files`. Stripping skips configuration discovery and rejects
explicit configuration, policy selection, shape filters, and `--indent-width`. Use `--show-settings`, `--explain`,
and `--list-selectors` individually, without extra input paths or processing modes.

### Policy and configuration

| Option                     | Behavior                                    |
| -------------------------- | ------------------------------------------- |
| `--preset NAME`            | Set the base marker-density preset          |
| `--select SELECTOR`        | Replace the configured selector set         |
| `--extend-select SELECTOR` | Add a selector, group, or prefix            |
| `--ignore SELECTOR`        | Remove a selector, group, or prefix         |
| `--list-selectors`         | Print selectors, groups, and presets        |
| `--config PATH`            | Force one configuration file                |
| `--isolated`               | Ignore discovered configuration             |
| `--show-settings PATH`     | Print the resolved policy for a path        |
| `--explain PATH`           | Explain every candidate decision for a path |

The CLI also exposes the global shape filters:

```text
--skip-inline-suites
--min-span-lines N
--min-body-lines N
--min-body-statements N
--min-clauses N
--min-depth N
--max-depth N
```

### Discovery and output

| Option                             | Behavior                                                            |
| ---------------------------------- | ------------------------------------------------------------------- |
| `--mark-stubs`                     | Include `.pyi`; mark docstring-only and ellipsis-only definitions   |
| `--indent-width WIDTH`             | Normalize logical block indentation before marking                  |
| `--include PATTERN`                | Include another Python-compatible file pattern; repeatable          |
| `--exclude PATTERN`                | Exclude recursively discovered paths; repeatable                    |
| `--no-ignore`                      | Skip VCS client calls and ignore rules                              |
| `--ignore-root PATH`               | Stop workspace and ignore-file discovery above PATH                 |
| `--detect-vcs` / `--no-detect-vcs` | Detect a workspace (default); `.gitignore` files are still followed |
| `--no-default-excludes`            | Disable built-in generated-directory pruning                        |
| `--fail-fast`                      | Stop on errors and, in check or diff mode, the first change         |
| `--quiet`                          | Suppress normal status and summary output                           |
| `--verbose`                        | Report every processed file, including clean files                  |
| `--version`                        | Print the installed version                                         |

`--quiet` and `--verbose` are mutually exclusive.

In `--diff` mode, standard output is reserved for patch bytes. Status and diagnostic
messages go to standard error, so redirecting the patch is safe.

### Reports and automation

```bash
scope-markers --list-files --exclude generated src
scope-markers --check --statistics src
scope-markers --check --output-format json src > report.json
scope-markers --show-settings src/app.py --output-format json
```

`--statistics` prints discovered, processed, changed, clean and error totals to stderr. Processed includes
failed inspections. With `--list-files`, only discovery runs. Empty discovery returns 0 and reports
`no matching files` on stderr unless quiet. In JSON, check `statistics.discovered` to require a nonempty scan.

`--output-format json` emits one JSON document on stdout. Check, fix and list reports include `mode`, `strip`,
`exit_code`, `statistics`, `errors` and `files`. Each file has a path and a status of `listed`, `clean`, `changed`,
`fixed`, `stripped`, `error`, or `unprocessed`. The single-purpose reports return settings, decisions or selector
lists. Invalid command syntax still prints usage to stderr. JSON excludes `--diff`, source output, `--quiet`
and `--verbose`. For piped input use `--check --output-format json -`.

Discovery and policy errors prevent all writes. File processing and replacement happen individually. A later
parse or write error can leave earlier fixes in place. Run `--check` first to inspect a whole tree.
With `--fix --fail-fast`, successful changes continue until an error occurs. With `--check` or `--diff`,
`--fail-fast` also stops on the first change.

### Troubleshooting

- **File missing from a scan?** Run `--list-files` with the same paths, globs and discovery flags. Check
  `--mark-stubs`, `--markdown` and generated-directory exclusions. Compare with `--no-detect-vcs`
  or `--no-ignore` to isolate VCS rules.
- **Missing marker?** Use `--explain path.py` to see opt-outs and candidate decisions. Check stub and inline filters.
- **Unexpected policy?** Compare `--show-settings path.py` with `--isolated --show-settings path.py`. Discovery starts
  at each input directory and searches upward. Inspect matching per-file overrides in declaration order.
- **Invalid configuration?** Look for the file, setting and line number. A path such as `per-file.2.min-depth`
  denotes the second override. When a line cannot be identified, use the reported table or setting name.

### Exit statuses

| Status | Meaning                                                                        |
| -----: | ------------------------------------------------------------------------------ |
|    `0` | Clean, or all requested fixes completed successfully                           |
|    `1` | Changes are needed in check or diff mode                                       |
|    `2` | Discovery, configuration, decoding, tokenization, parsing, diff, or I/O failed |

## Indentation normalization

`--indent-width WIDTH` normalizes tokenizer-recognized logical block indentation before
markers are regenerated. It converts block-indentation tabs to spaces and adjusts attached
block comments, while preserving multiline continuation alignment and blank-line
whitespace.

It is not a replacement for a general formatter. Run Ruff format, Black, or another
ordinary formatter first.

```diff
 if ready:
-    values = (
+  values = (
         first
         + second
     )
 ####
```

The parenthesized assignment is a continuation, not another compound statement.

## Composing with formatters and linters

Scope Markers should be the final tool that rewrites Python layout:

```text
1. Import sorting and automatic fixes
2. Ruff check --fix or another linter's automatic fixes
3. Ruff format, Black, YAPF, or another Python formatter
4. Any formatter that rewrites Python inside Markdown fences
5. scope-markers --fix, including --markdown where applicable
6. Read-only linting, type checking, tests, packaging, and Markdown checks
```

Ruff format, Black, YAPF, and editor formatters treat `####` as an ordinary comment. They
may move surrounding code or normalize whitespace without restoring the marker policy.
Run Scope Markers again whenever another tool rewrites marker-managed Python.

Ruff supplies this repository's lint checks; strict Pyright supplies type checks.
Read-only linting after marker insertion is safe. Rewriting formatters are different: they
interpret markers as ordinary comments, not structural boundaries.

### Repeatable Ruff composition

Ruff formatting and Scope Markers do not commute. Running `ruff format` after marker
insertion can move comments and add spacing; running another marker pass does not promise
to undo Ruff's whitespace changes. Do not alternate independent format-on-save actions.

For projects using the default `####` style, use this complete normalization sequence:

```bash
scope-markers --strip --fix src tests
ruff check --fix src tests
ruff format src tests
scope-markers --fix src tests
scope-markers src tests
ruff check src tests
```

Strip first even when files are already marked. Review the diff before committing.
If a step fails, stop and fix it before continuing; do not continue with a partial run.
Configure one ordered editor task instead of two racing save hooks. Run `ruff format
--check` on marker-free copies, not on the final marked files.

Stripping discards the remembered marker width: regeneration uses `####`. Do not use this
recipe unchanged to preserve a legacy `##` or `###` convention. Stripping also removes
markers from Python files with a file-level opt-out; regeneration honors the opt-out and
will not restore them. Exclude such files from the whole normalization task if their
contents must remain untouched. Do not remove directives to force normalization. Markdown
fences need their own Python formatter step before `scope-markers --markdown`.

The regression suite exercises the default-style formatting core (strip, isolated Ruff
format, regenerate) twice and requires byte-identical output, including recovery after a
trailing Ruff pass, while retaining AST equivalence. It does not cover every lint auto-fix,
CLI discovery policy, or project configuration, or claim arbitrary formatters commute.

### Pre-commit

Run the complete normalization task above before pre-commit. Do not put marker stripping
and regeneration in separate hooks: pre-commit checks changes after each hook, so they
would repeatedly report modifications even when their combined result is unchanged.
The hooks below check markers and lint without rewriting; formatting belongs in the
single ordered task. Python and Markdown file types remain separate:

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: <your-ruff-version>
    hooks:
      - id: ruff-check

  - repo: local
    hooks:
      - id: scope-markers-python
        name: scope markers — Python
        entry: scope-markers
        language: system
        types: [python]

      - id: scope-markers-markdown
        name: scope markers — Markdown fences
        entry: scope-markers --markdown
        language: system
        types: [markdown]
```

The repository also includes `.pre-commit-hooks.yaml` for a remote Python hook. Pin a
release tag or commit when consuming it from another repository.

## Programmatic API

Import supported functions from `scope_markers.api`, not from the intentionally minimal
package root.

Format in-memory Python source:

```python
from scope_markers.api import format_source

formatted = format_source(source, filename="BUILD.bzl")
```

Format eligible Python fences in Markdown:

```python
from scope_markers.api import format_markdown_source

formatted_markdown = format_markdown_source(markdown_text)
```

Use `inspect_file` to compare source and formatted text without writing. For batch checks, two
named tuples are available from `scope_markers.api`.

- `discover_python_files` returns `DiscoveryResult(files, errors)`. Both fields are lists.
  Discovery can return usable files alongside errors. Pass `respect_ignores=False` to
  `discover_python_files` or `python_files` for the same behavior as `--no-ignore`.
  Pass `detect_vcs=False` for `--no-detect-vcs`, and `ignore_root=PATH` for `--ignore-root`.
  Those arguments keep the current defaults: detect a workspace and walk upward.
- `process_file`, `strip_file` and `process_markdown_file` return `ProcessingResult(changed, error)`.
  On success, `changed` means a rewrite was needed with `fix=False` or performed with `fix=True`.
  On failure, `changed` is false and `error` contains the diagnostic.

```python
from pathlib import Path

from scope_markers.api import discover_python_files, process_file

discovery = discover_python_files([Path("src")])
for message in discovery.errors:
    print(message)
for path in discovery.files:
    result = process_file(path, fix=False)
    if result.error is not None:
        print(result.error)
    elif result.changed:
        print(f"Needs markers in {path}")
```

Existing tuple unpacking, indexing and comparisons still work. For example,
`changed, error = process_file(path, fix=False)` keeps the original field order.

## Boundary semantics

A complete-statement marker appears after the entire construct:

- one marker after a complete `if` / `elif` / `else` chain;
- one marker after a loop and its optional `else`;
- one marker after a complete `try`, including handlers, `else`, and `finally`;
- one marker after a complete `match`.

Clause selectors add boundaries within those constructs. Multiple selected candidates that
resolve to the same physical boundary produce one marker. Nested statements close from
the inside out.

```python
def load(value: str) -> str:
    if value:
        with open(value, encoding="utf-8") as stream:
            return stream.read()
        ####
    ####
    return ""
####
```

Under `statements`, only the final `match` case receives a clause marker, followed by the
outer statement marker:

```python
match value:
    case 1:
        handle_one()
    case _:
        handle_other()
    ####
####
```

Documentation-only and ellipsis-only function stubs are skipped by default. Bodies that
contain `pass` or `raise NotImplementedError` are ordinary bodies and remain eligible.

The name *scope markers* describes the visual convention, not Python's exact name-binding
model. `if`, `for`, and `with` are intentionally eligible even though their suites do not
create lexical name scopes. Lambdas, comprehensions, annotation scopes, and other
expression-level scopes have no closing statement line and are not candidates.

## Marker style and stripping

The formatter recognizes standalone runs of two or more hash characters, including `##`,
`###`, and `####`. A file that already uses one style keeps it. Files with no managed
markers default to `####`. A file containing multiple standalone styles fails instead of
forcing an ambiguous choice.

`--strip` removes only recognized standalone marker lines:

```diff
 def run() -> None:
     work()
-####
```

Marker-like text inside strings, inline comments, and ordinary comments is preserved.

Normal formatting removes existing managed markers before regenerating the boundaries
selected by the active policy. Changing policy therefore removes stale markers as well as
adding newly selected ones.

## Safety and limitations

For every Python source fragment, Scope Markers:

1. detects the source encoding and tokenizes physical Python lines;
2. identifies exact standalone managed-marker comments;
3. optionally normalizes logical block indentation;
4. removes managed markers and parses the clean source with the running interpreter;
5. computes eligible statement and clause boundaries;
6. applies the resolved policy and reinserts canonical markers;
7. parses the result again and verifies AST equivalence.

The formatter is idempotent and preserves UTF-8 BOMs, PEP 263 source encodings, LF, CRLF,
bare-CR, and locally mixed newline conventions. It handles spaces, tabs, and leading
form-feed characters according to Python's indentation rules.

Regular files are replaced atomically and retain their ordinary permission bits.
Explicitly supplied file symlinks remain symlinks while their targets are updated.
Recursive discovery skips symlinked files and directories.

Atomic replacement creates a new inode on filesystems that expose that concept. Hard-link
identity, extended attributes, and nonstandard filesystem metadata are outside the
preservation contract.

Diff output preserves LF and CRLF records, reports a missing final newline explicitly,
and quotes unusual path names independently of source encoding. Changed files with
bare-CR line endings cannot be represented safely by the unified-diff renderer; use
`--fix` or convert them to LF or CRLF first.

Scope Markers uses the standard-library tokenizer and AST from the interpreter running it.
Run it with the newest Python syntax used by the target repository.

## Focused responsibility

Scope Markers owns canonical marker placement in Python source and eligible Markdown code
fences. It does not replace the surrounding toolchain.

| Concern                                      | Responsible tool                  |
| -------------------------------------------- | --------------------------------- |
| Normal Python wrapping, spacing, and quoting | Ruff format or Black              |
| Marker selection and canonical placement     | Scope Markers                     |
| Optional logical block indentation           | Scope Markers `--indent-width`    |
| Python diagnostics and type checking         | Ruff and Pyright                  |
| Markdown structure and prose style           | rumdl or another Markdown checker |

## Development

Follow the [Python engineering policy](AGENTS.md) when writing and reviewing structured returns.

```bash
cd path/to/scope-markers
uv sync --extra dev
uv run python -m scripts.ci
```

Apply safe cleanup steps before validation:

```bash
uv run python -m scripts.ci --fix
```

Without `uv`:

```bash
python -m pip install -e ".[dev]"
python -m scripts.ci
```

Python and Markdown use a 120-column limit. Run `python -m scripts.check_format` to check Python formatting alone.
It strips markers in memory, runs Ruff with the repository configuration, regenerates markers, and compares the result
with each file. Add `--fix` to apply safe Ruff lint fixes before formatting and write the normalized files.
Both modes skip files whose first nonblank line is `# scope-markers: off`. The separate lint check still reports
violations in those files. The repository formatter assumes the default `####` width.
Running Ruff format directly on marked sources can move comments.
See [Repeatable Ruff composition](#repeatable-ruff-composition).

`python -m scripts.ci` checks compilation, Ruff lint and formatting, marker placement, strict Pyright, pytest with
branch coverage (80% minimum), diff contracts, Black compatibility on temporary copies, Markdown lint and links,
pre-commit configuration, and the installed wheel. With `--fix`, cleanup runs before validation.

Run `python -m pre_commit run --all-files` in the activated development environment for the local style hooks.

GitHub Actions runs the CI command on Python 3.11 and 3.15 on Linux and Windows. Pull requests and pushes to
`main` run automatically. Other branches can use the manual workflow.

## Versioning

Scope Markers is in early development. Pin the version if exact behavior matters.
The changelog records public API changes before 1.0.

`setuptools-scm` derives the package version from Git. A clean checkout tagged `v0.0.3` builds version
`0.0.3`. Untagged development commits receive a PEP 440 development version.

GitHub Actions publishes tagged releases with PyPI Trusted Publishing. The workflow file is
`.github/workflows/publish.yml` and the GitHub environment is `pypi`. Pushing a `vX.Y.Z` tag builds
the sdist and wheel once from that tag, checks them, and uploads those exact files. A manual run of
the same workflow rehearses the checks and never uploads. Pull requests that change the workflow
also cannot upload.

A tag is published only when all of the following hold:

- the tag version matches the versions recorded in both distributions;
- the tagged commit is on `main`;
- `python -m scripts.ci` passes on Linux and Windows for that commit;
- `twine check --strict` accepts the distributions;
- the built wheel installs in a clean environment and reports the tag version;
- that version is not already on PyPI.

If the version is already on PyPI, the workflow fails with an error instead of overwriting files or
skipping the upload.

Release from a clean `main` checkout after the intended commit is merged:

```bash
git checkout main
git pull
git tag vX.Y.Z
git push origin vX.Y.Z
```

Replace `vX.Y.Z` with the new version. Approve the `pypi` environment deployment if GitHub asks.
Confirm the files on [PyPI](https://pypi.org/project/scope-markers/).

To rehearse without uploading, open the Publish workflow in GitHub Actions and run it manually on
`main` or on an existing `v*` tag.

If Trusted Publishing is unavailable, build and upload by hand from a tagged checkout that has Git
history:

```bash
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
python -m twine upload dist/*
```

See [CHANGELOG.md](CHANGELOG.md) for release notes.

[python-badge]: https://img.shields.io/badge/Python-3.11--3.15-3776AB?logo=python&logoColor=white
[python]: https://www.python.org/
