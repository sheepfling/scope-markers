from __future__ import annotations

import os
import stat
from collections.abc import Callable
from contextlib import suppress
from importlib.metadata import version as installed_version
from pathlib import Path
from typing import cast

import pytest

import scope_markers as package
from scope_markers import api, cli

# Literal ``####`` values intentionally verify the formatter's defining output.
scope_markers = api


def test_non_utf8_source_encoding_and_cookie_are_preserved(tmp_path: Path) -> None:
    path = tmp_path / "latin1.py"
    path.write_bytes(b"# -*- coding: latin-1 -*-\nLABEL = 'caf\xe9'\ndef example() -> None:\n    pass\n")

    assert scope_markers.process_file(path, fix=True) == (True, None)
    assert b"caf\xe9" in path.read_bytes()
    assert path.read_bytes().startswith(b"# -*- coding: latin-1 -*-")
####


def test_cp1252_source_encoding_is_supported(tmp_path: Path) -> None:
    path = tmp_path / "cp1252.py"
    path.write_bytes(b"# coding: cp1252\nLABEL = '\x80'\ndef example() -> None:\n    pass\n")

    assert scope_markers.process_file(path, fix=True) == (True, None)
    assert b"LABEL = '\x80'" in path.read_bytes()
    assert path.read_bytes().endswith(b"    pass\n####\n")
####


def test_utf8_bom_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "bom.py"
    path.write_bytes(b"\xef\xbb\xbfdef example():\n    pass\n")

    assert scope_markers.process_file(path, fix=True) == (True, None)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
####


@pytest.mark.skipif(os.name == "nt", reason="Windows does not expose Unix executable bits")
def test_atomic_fix_preserves_executable_bits(tmp_path: Path) -> None:
    path = tmp_path / "tool.py"
    path.write_text("def main():\n    pass\n", encoding="utf-8")
    path.chmod(0o751)

    assert scope_markers.process_file(path, fix=True) == (True, None)
    assert stat.S_IMODE(path.stat().st_mode) == 0o751
####


def test_cli_fix_updates_an_explicit_symlink_without_replacing_it(tmp_path: Path) -> None:
    if not hasattr(os, "symlink"):
        pytest.skip("symlinks are unavailable")
    ####
    target = tmp_path / "target.py"
    link = tmp_path / "link.py"
    target.write_text("def example():\n    pass\n", encoding="utf-8")
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlink creation is not permitted")
    ####

    files, errors = scope_markers.discover_python_files([link])

    assert files == [link]
    assert errors == []
    assert cli.main(["--fix", "--quiet", str(link)]) == 0
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8").endswith("####\n")
####


def test_recursive_discovery_skips_symlinked_files_and_generated_directories(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.py"
    source.write_text("pass\n", encoding="utf-8")
    generated = tmp_path / ".venv"
    generated.mkdir()
    (generated / "ignored.py").write_text("pass\n", encoding="utf-8")
    link = tmp_path / "linked.py"
    with suppress(OSError):
        link.symlink_to(source)
    ####

    files, errors = scope_markers.discover_python_files([tmp_path])

    assert files == [source]
    assert errors == []
####


def test_discovery_reports_missing_and_non_python_explicit_paths(tmp_path: Path) -> None:
    text = tmp_path / "notes.txt"
    text.write_text("notes", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([tmp_path / "missing", text])

    assert files == []
    assert len(errors) == 2
    assert "does not exist" in errors[0]
    assert "expected a supported source file" in errors[1]
####


def test_legacy_python_files_api_deduplicates_and_sorts(tmp_path: Path) -> None:
    first = tmp_path / "a.py"
    second = tmp_path / "b.py"
    first.write_text("pass\n", encoding="utf-8")
    second.write_text("pass\n", encoding="utf-8")

    assert scope_markers.python_files([second, first, second]) == [first, second]
####


def test_discovery_deduplicates_relative_and_absolute_root_spellings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "module.py"
    source.write_text("pass\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path.parent)
    relative_root = Path(tmp_path.name)

    files, errors = scope_markers.discover_python_files([relative_root, tmp_path])

    assert files == [relative_root / "module.py"]
    assert errors == []
####


def test_cli_does_not_emit_duplicate_diff_for_equivalent_roots(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "module.py"
    source.write_text("def example():\n    pass\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path.parent)
    relative_root = Path(tmp_path.name)

    assert cli.main(["--diff", str(relative_root), str(tmp_path)]) == 1
    output = capsys.readouterr().out

    assert output.count("\n@@ ") == 1
####


def test_discovery_prunes_generated_directories_recursively(tmp_path: Path) -> None:
    source = tmp_path / "src" / "module.py"
    source.parent.mkdir()
    source.write_text("pass\n", encoding="utf-8")
    ignored = tmp_path / "build" / "module.py"
    ignored.parent.mkdir()
    ignored.write_text("pass\n", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([tmp_path])

    assert files == [source]
    assert errors == []
####


def test_discovery_skips_an_explicit_symlinked_directory_root(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "module.py").write_text("pass\n", encoding="utf-8")
    link = tmp_path / "linked-root"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is not permitted")
    ####

    files, errors = scope_markers.discover_python_files([link])

    assert files == []
    assert errors == []
####


def test_discovery_skips_a_generated_directory_when_it_is_the_root(tmp_path: Path) -> None:
    generated = tmp_path / "build"
    generated.mkdir()
    source = generated / "module.py"
    source.write_text("pass\n", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([generated])

    assert files == []
    assert errors == []
####


def test_discovery_treats_generated_directory_names_case_insensitively(
    tmp_path: Path,
) -> None:
    generated = tmp_path / "BUILD"
    generated.mkdir()
    (generated / "module.py").write_text("pass\n", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([tmp_path])

    assert files == []
    assert errors == []
####


def test_discovery_skips_a_root_inside_a_generated_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    generated = tmp_path / ".venv"
    nested = generated / "package"
    nested.mkdir(parents=True)
    (nested / "module.py").write_text("pass\n", encoding="utf-8")
    monkeypatch.chdir(nested)

    files, errors = scope_markers.discover_python_files([Path(".")])

    assert files == []
    assert errors == []
####


def test_discovery_can_disable_default_directory_exclusions(tmp_path: Path) -> None:
    generated = tmp_path / ".venv"
    generated.mkdir()
    source = generated / "module.py"
    source.write_text("pass\n", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([generated], use_default_excludes=False)

    assert files == [source]
    assert errors == []
####


def test_discovery_skips_egg_info_directories_by_default(tmp_path: Path) -> None:
    metadata = tmp_path / "scope_markers.egg-info"
    metadata.mkdir()
    source = metadata / "generated.py"
    source.write_text("pass\n", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([tmp_path])

    assert files == []
    assert errors == []
####


def test_discovery_supports_multiple_roots_and_exclude_patterns(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    ignored = second / "generated"
    first.mkdir()
    ignored.mkdir(parents=True)
    first_source = first / "first.py"
    second_source = second / "second.py"
    ignored_source = ignored / "ignored.py"
    for path in (first_source, second_source, ignored_source):
        path.write_text("pass\n", encoding="utf-8")
    ####

    files, errors = scope_markers.discover_python_files([first, second], exclude_patterns=("generated",))

    assert files == [first_source, second_source]
    assert errors == []
####


def test_discovery_matches_absolute_include_and_exclude_patterns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vendor = tmp_path / "vendor"
    other = tmp_path / "other"
    vendor.mkdir()
    other.mkdir()
    (vendor / "ignored.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "kept.py").write_text("pass\n", encoding="utf-8")
    (other / "included.bzl").write_text("def rule():\n    pass\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    discovered, errors = api.discover_python_files(
        [Path(".")],
        include_patterns=((other / "*.bzl").absolute().as_posix(),),
        exclude_patterns=((vendor / "*.py").absolute().as_posix(),),
    )

    assert sorted(path.as_posix() for path in discovered) == [
        "kept.py",
        "other/included.bzl",
    ]
    assert errors == []
####


def test_recursive_discovery_skips_non_regular_supported_entries(tmp_path: Path) -> None:
    mkfifo = cast(Callable[[str], None] | None, getattr(os, "mkfifo", None))
    if mkfifo is None:
        pytest.skip("FIFO creation is unavailable")
    ####

    fifo = tmp_path / "pipe.py"
    try:
        mkfifo(os.fspath(fifo))
    except (OSError, NotImplementedError):
        pytest.skip("FIFO creation is not permitted")
    ####

    files, errors = api.discover_python_files([tmp_path])

    assert files == []
    assert errors == []
####


def test_discovery_include_patterns_allow_python_compatible_extensions(tmp_path: Path) -> None:
    starlark = tmp_path / "BUILD.bzl"
    starlark.write_text("def rule():\n    pass\n", encoding="utf-8")

    files, errors = scope_markers.discover_python_files([tmp_path])
    assert files == []
    assert errors == []

    files, errors = scope_markers.discover_python_files([tmp_path], include_patterns=("*.bzl",))

    assert files == [starlark]
    assert errors == []
    assert cli.main(["--include", "*.bzl", "--fix", "--quiet", str(tmp_path)]) == 0
    assert starlark.read_text(encoding="utf-8").endswith("####\n")
####


def test_stub_discovery_and_formatting_require_mark_stubs_opt_in(tmp_path: Path) -> None:
    stub = tmp_path / "interfaces.pyi"
    stub.write_text("def connect() -> None: ...\n", encoding="utf-8")

    files, errors = api.discover_python_files([tmp_path])
    assert files == []
    assert errors == []

    files, errors = api.discover_python_files([stub])
    assert files == []
    assert errors == [f"{stub}: expected a supported source file or directory"]

    files, errors = api.discover_python_files([tmp_path], include_stubs=True)
    assert files == [stub]
    assert errors == []
    assert api.python_files([stub], include_stubs=True) == [stub]

    assert cli.main(["--fix", "--quiet", str(tmp_path)]) == 0
    assert stub.read_text(encoding="utf-8") == "def connect() -> None: ...\n"

    assert cli.main(["--mark-stubs", "--fix", "--quiet", str(tmp_path)]) == 0
    assert stub.read_text(encoding="utf-8") == "def connect() -> None: ...\n####\n"
####


def test_cli_mark_stubs_option_is_forwarded(tmp_path: Path) -> None:
    path = tmp_path / "stub.py"
    path.write_text("def example() -> None: ...\n", encoding="utf-8")

    assert cli.main(["--mark-stubs", str(path)]) == 1
    assert cli.main(["--mark-stubs", "--fix", "--quiet", str(path)]) == 0
    assert path.read_text(encoding="utf-8").endswith("####\n")
####


def test_cli_indent_width_reindents_and_marks_in_one_fix(tmp_path: Path) -> None:
    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main(["--indent-width", "2", "--fix", "--quiet", str(path)]) == 0
    assert path.read_text(encoding="utf-8") == "def example():\n  pass\n####\n"
####


def test_cli_accepts_multiple_roots_and_exclude_patterns(tmp_path: Path) -> None:
    first = tmp_path / "first.py"
    second_root = tmp_path / "second"
    second_root.mkdir()
    second = second_root / "second.py"
    ignored_root = second_root / "generated"
    ignored_root.mkdir()
    ignored = ignored_root / "ignored.py"
    for path in (first, second, ignored):
        path.write_text("def example():\n    pass\n", encoding="utf-8")
    ####

    assert cli.main(["--exclude", "generated", str(first), str(second_root)]) == 1
    assert cli.main(["--exclude", "generated", "--fix", "--quiet", str(first), str(second_root)]) == 0
    assert first.read_text(encoding="utf-8").endswith("####\n")
    assert second.read_text(encoding="utf-8").endswith("####\n")
    assert not ignored.read_text(encoding="utf-8").endswith("####\n")
####


def test_cli_default_excludes_can_be_disabled(tmp_path: Path) -> None:
    generated = tmp_path / ".uv-cache"
    generated.mkdir()
    source = generated / "module.py"
    source.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main(["--fix", "--quiet", str(tmp_path)]) == 0
    assert not source.read_text(encoding="utf-8").endswith("####\n")

    assert cli.main(["--no-default-excludes", "--fix", "--quiet", str(tmp_path)]) == 0
    assert source.read_text(encoding="utf-8").endswith("####\n")
####


def test_cli_supports_repeated_exclude_patterns(tmp_path: Path) -> None:
    first = tmp_path / "first.py"
    second = tmp_path / "second.generated.py"
    first.write_text("def example():\n    pass\n", encoding="utf-8")
    second.write_text("def example():\n    pass\n", encoding="utf-8")

    assert cli.main(["--exclude", "*.generated.py", "--exclude", "unused", str(tmp_path)]) == 1
    assert not first.read_text(encoding="utf-8").endswith("####\n")
    assert not second.read_text(encoding="utf-8").endswith("####\n")
####


def test_token_error_reports_line_and_column(tmp_path: Path) -> None:
    path = tmp_path / "unfinished.py"
    path.write_text('value = "unterminated\n', encoding="utf-8")

    changed, error = scope_markers.process_file(path, fix=False)

    assert changed is False
    assert error is not None
    assert f"{path}:" in error
####


def test_process_file_reports_missing_input_file(tmp_path: Path) -> None:
    path = tmp_path / "missing.py"

    changed, error = scope_markers.process_file(path, fix=False)

    assert changed is False
    assert error is not None
    assert str(path) in error
####


def test_version_is_loaded_from_installed_metadata() -> None:
    assert scope_markers.__version__ == installed_version("scope-markers")
####


def test_package_init_does_not_reexport_implementation_api() -> None:
    assert not hasattr(package, "format_source")
    assert not hasattr(package, "process_file")
    assert not hasattr(package, "main")
####


def test_programmatic_api_exposes_stable_formatter_functions() -> None:
    assert api.format_source("def example():\n    pass\n").endswith("####\n")
    assert api.process_file is scope_markers.process_file
    assert api.strip_markers is scope_markers.strip_markers
    assert api.strip_file is scope_markers.strip_file
    assert api.discover_python_files is scope_markers.discover_python_files
    assert issubclass(api.ScopeMarkersError, ValueError)
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_strip_markers_removes_only_standalone_recognized_comments(newline: str) -> None:
    source = (
        "if enabled:\n    value = '####'\n####\n##\n#### trailing explanation\n    # ####\nnot valid Python\n"
    ).replace("\n", newline)

    assert api.strip_markers(source) == (
        "if enabled:\n    value = '####'\n#### trailing explanation\n    # ####\nnot valid Python\n"
    ).replace("\n", newline)
####


def test_strip_markers_preserves_markers_inside_multiline_strings_and_mixed_endings() -> None:
    source = 'description = """A marker-looking line follows:\r\n####\r\n"""\r\n####\r\nvalue = 1\n##\n'

    assert api.strip_markers(source) == (
        'description = """A marker-looking line follows:\r\n####\r\n"""\r\nvalue = 1\n'
    )
####


def test_strip_file_preserves_source_encoding_and_reports_missing_files(tmp_path: Path) -> None:
    path = tmp_path / "cp1252.py"
    source = b"# coding: cp1252\r\nlabel = '\xe9'\r\n####\r\n"
    path.write_bytes(source)

    assert api.strip_file(path, fix=False) == (True, None)
    assert api.strip_file(path, fix=True) == (True, None)
    assert path.read_bytes() == b"# coding: cp1252\r\nlabel = '\xe9'\r\n"

    changed, error = api.strip_file(tmp_path / "missing.py", fix=True)
    assert changed is False
    assert error is not None
    assert "missing.py" in error
####


def test_strip_file_returns_diagnostic_for_invalid_encoding_declaration(
    tmp_path: Path,
) -> None:
    path = tmp_path / "invalid-encoding.py"
    path.write_bytes(b"# coding: not-a-real-encoding\n####\n")

    changed, error = api.strip_file(path, fix=True)

    assert changed is False
    assert error is not None
    assert "invalid-encoding.py" in error
    assert "unknown encoding" in error
    assert path.read_bytes().endswith(b"####\n")
####


def test_strip_file_recovers_from_invalid_unindent_before_marker(
    tmp_path: Path,
) -> None:
    path = tmp_path / "invalid-unindent.py"
    path.write_text("if ready:\n    pass\n  ####\n", encoding="utf-8")

    assert api.strip_file(path, fix=True) == (True, None)
    assert path.read_text(encoding="utf-8") == "if ready:\n    pass\n"
####


def test_programmatic_api_surface_is_complete_and_usable(tmp_path: Path) -> None:
    assert api.__all__ == (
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
    assert api.__version__ == installed_version("scope-markers")

    path = tmp_path / "example.py"
    path.write_text("def example():\n    pass\n", encoding="utf-8")
    inspection = api.inspect_file(path)

    assert isinstance(inspection, api.FileInspection)
    assert inspection.path == path
    assert inspection.changed is True
    assert api.format_source(inspection.source) == inspection.formatted
    assert api.process_file(path, fix=False) == (True, None)
    assert api.process_file(path, fix=True) == (True, None)
    assert api.process_file(path, fix=False) == (False, None)

    assert api.process_file(path, fix=True) == (False, None)
    assert api.strip_file(path, fix=False) == (True, None)
    assert api.inspect_stripped_file(path).formatted == inspection.source
    assert api.strip_file(path, fix=True) == (True, None)
    assert api.strip_file(path, fix=False) == (False, None)

    starlark = tmp_path / "BUILD.bzl"
    starlark.write_text("def rule():\n    pass\n", encoding="utf-8")
    discovered, errors = api.discover_python_files(
        [tmp_path], include_patterns=("*.bzl",), exclude_patterns=("example.py",)
    )

    assert discovered == [starlark]
    assert errors == []
    assert api.python_files([starlark], include_patterns=("*.bzl",)) == [starlark]

    boundary = api.ScopeBoundary(0, "", 0, 1)
    assert boundary.line_number == 1
####


def test_discovery_result_preserves_tuple_contract_with_partial_errors(tmp_path: Path) -> None:
    source = tmp_path / "example.py"
    source.touch()
    missing = tmp_path / "missing.py"
    result = api.discover_python_files([source, missing])
    files, errors = result

    assert type(result) is api.DiscoveryResult
    assert result.files is files is result[0]
    assert result.errors is errors is result[1]
    assert result == ([source], [f"{missing}: path does not exist"])
####


@pytest.mark.parametrize(
    ("operation", "name", "contents"),
    [
        (api.process_file, "example.py", "if ok: run()\n"),
        (api.strip_file, "marked.py", "if ok: run()\n####\n"),
        (api.process_markdown_file, "example.md", "```python\nif ok: run()\n```\n"),
    ],
)
def test_processing_result_preserves_tuple_contract(
    tmp_path: Path, operation: Callable[..., api.ProcessingResult], name: str, contents: str
) -> None:
    path = tmp_path / name
    failure = operation(path, fix=True)
    assert type(failure) is api.ProcessingResult
    assert failure.error is not None and name in failure.error
    assert failure == (False, failure.error)

    path.write_text(contents, encoding="utf-8")
    result = operation(path, fix=False)
    changed, error = result
    assert type(result) is api.ProcessingResult
    assert result.changed is changed is result[0] is True
    assert result.error is error is result[1] is None
    assert result == (True, None)
    assert operation(path, fix=True) == result
    clean = operation(path, fix=False)
    assert type(clean) is api.ProcessingResult
    assert clean == (False, None)
####
