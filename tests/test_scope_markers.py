from __future__ import annotations

from pathlib import Path

import pytest

from scope_markers import api, cli

# Literal ``####`` values intentionally verify the formatter's defining output.
scope_markers = api


def test_nested_scopes_are_closed_inside_out() -> None:
    source = (
        "class Example:\n"
        "    def method(self, value: int) -> int:\n"
        "        if value > 0:\n"
        "            return value\n"
        "        else:\n"
        "            return -value\n"
    )

    formatted = scope_markers.format_source(source)

    assert formatted == (
        "class Example:\n"
        "    def method(self, value: int) -> int:\n"
        "        if value > 0:\n"
        "            return value\n"
        "        else:\n"
        "            return -value\n"
        "        ####\n"
        "    ####\n"
        "####\n"
    )
    assert scope_markers.format_source(formatted) == formatted
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_indent_width_normalizes_blocks_and_regenerates_markers(newline: str) -> None:
    source = ("if outer:\n    # The nested scope follows.\n    if inner:\n        pass\n    ####\n####\n").replace(
        "\n", newline
    )

    assert scope_markers.format_source(source, indent_width=2) == (
        "if outer:\n  # The nested scope follows.\n  if inner:\n    pass\n  ####\n####\n"
    ).replace("\n", newline)
####


@pytest.mark.parametrize(("existing_marker", "expected_marker"), (("", "####"), ("##\n", "##")))
def test_indent_width_does_not_mark_parenthesized_continuations(existing_marker: str, expected_marker: str) -> None:
    source = f"if ready:\n    values = (\n        first\n        + second\n    )\n{existing_marker}"

    formatted = scope_markers.format_source(source, indent_width=2)

    assert formatted == (f"if ready:\n  values = (\n        first\n        + second\n    )\n{expected_marker}\n")
    assert formatted.count(expected_marker) == 1
    assert scope_markers.format_source(formatted, indent_width=2) == formatted
####


def test_indent_width_preserves_continuation_alignment_and_converts_block_tabs() -> None:
    source = "if ready:\n\tvalue = (\n        first\n        + second\n    )\n"

    assert scope_markers.format_source(source, indent_width=2) == (
        "if ready:\n  value = (\n        first\n        + second\n    )\n####\n"
    )
####


def test_indent_width_preserves_if_elif_chain_boundaries() -> None:
    source = "if first:\n    pass\nelif second:\n    pass\n"

    assert scope_markers.format_source(source, indent_width=2) == ("if first:\n  pass\nelif second:\n  pass\n####\n")
####


@pytest.mark.parametrize(("source_width", "target_width"), ((2, 4), (4, 2)))
def test_indent_width_converts_between_two_and_four_spaces(source_width: int, target_width: int) -> None:
    source_indent = " " * source_width
    target_indent = " " * target_width
    source = f"class Example:\n{source_indent}def method() -> None:\n{source_indent * 2}pass\n"

    formatted = scope_markers.format_source(source, indent_width=target_width)

    assert formatted == (
        f"class Example:\n{target_indent}def method() -> None:\n{target_indent * 2}pass\n{target_indent}####\n####\n"
    )
    assert scope_markers.format_source(formatted, indent_width=target_width) == formatted
####


@pytest.mark.parametrize("target_width", (2, 4))
def test_indent_width_normalizes_an_adversarial_valid_mixed_indentation_file(
    target_width: int,
) -> None:
    source = (
        "if outer:\n"
        "\t# The chain intentionally mixes tab, two-space, and four-space levels.\n"
        "\tif first:\n"
        "\t  pass\n"
        "\telif second:\n"
        "\t    pass\n"
        "\telse:\n"
        "\t\tpass\n"
    )
    indent = " " * target_width

    formatted = scope_markers.format_source(source, indent_width=target_width)

    assert formatted == (
        "if outer:\n"
        f"{indent}# The chain intentionally mixes tab, two-space, and four-space levels.\n"
        f"{indent}if first:\n"
        f"{indent * 2}pass\n"
        f"{indent}elif second:\n"
        f"{indent * 2}pass\n"
        f"{indent}else:\n"
        f"{indent * 2}pass\n"
        f"{indent}####\n"
        "####\n"
    )
    assert "\t" not in formatted
    assert scope_markers.format_source(formatted, indent_width=target_width) == formatted
####


def test_indent_width_handles_mixed_indentation_with_continuations_and_match_cases() -> None:
    source = (
        "def outer(\n"
        "        value: int,\n"
        ") -> int:\n"
        "\t# The physical widths below are deliberately irregular but valid.\n"
        "\ttry:\n"
        "\t  match value:\n"
        "\t    case 1:\n"
        "\t      return value\n"
        "\t    case _:\n"
        "\t        return 0\n"
        "\texcept ValueError:\n"
        "\t\treturn -1\n"
    )

    assert scope_markers.format_source(source, indent_width=2) == (
        "def outer(\n"
        "        value: int,\n"
        ") -> int:\n"
        "  # The physical widths below are deliberately irregular but valid.\n"
        "  try:\n"
        "    match value:\n"
        "      case 1:\n"
        "        return value\n"
        "      case _:\n"
        "        return 0\n"
        "      ####\n"
        "    ####\n"
        "  except ValueError:\n"
        "    return -1\n"
        "  ####\n"
        "####\n"
    )
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_indent_width_normalizes_comments_after_one_line_suites(newline: str) -> None:
    source = ("if enabled: pass\n    # Attached to the one-line suite.\nnext_value = 1\n").replace("\n", newline)

    assert scope_markers.format_source(source, indent_width=2) == (
        "if enabled: pass\n  # Attached to the one-line suite.\n####\nnext_value = 1\n"
    ).replace("\n", newline)
####


def test_inline_comment_depth_overrides_a_matching_nested_prefix() -> None:
    source = (
        "if inline: pass\n"
        "    # Attached to the inline suite, not the later nested block.\n"
        "if outer:\n"
        "  if inner:\n"
        "    pass\n"
    )

    formatted = scope_markers.format_source(source, indent_width=2)

    assert formatted.startswith(
        "if inline: pass\n  # Attached to the inline suite, not the later nested block.\n####\n"
    )
    assert scope_markers.format_source(formatted, indent_width=2) == formatted
####


def test_indent_width_normalizes_comments_after_inline_clause_headers() -> None:
    source = "try: pass\nexcept ValueError: pass\n    # Attached to the except suite.\nnext_value = 1\n"

    assert scope_markers.format_source(source, indent_width=2) == (
        "try: pass\nexcept ValueError: pass\n  # Attached to the except suite.\n####\nnext_value = 1\n"
    )
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_indent_width_normalizes_comments_after_multiline_inline_headers(
    newline: str,
) -> None:
    source = ("if (\n    condition\n): pass\n    # Attached to the multiline inline suite.\nnext_value = 1\n").replace(
        "\n", newline
    )

    assert scope_markers.format_source(source, indent_width=2) == (
        "if (\n    condition\n): pass\n  # Attached to the multiline inline suite.\n####\nnext_value = 1\n"
    ).replace("\n", newline)
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_indent_width_preserves_nested_multiline_docstring_content(
    newline: str,
) -> None:
    source = (
        "class Example:\n"
        '    """Class docs.\n'
        "\n"
        "    # Literal comment text.\n"
        "    ####\n"
        "    \\tPreserve this tab.\n"
        '    """\n'
        "    def method(self):\n"
        '        r"""Method docs.\n'
        "\n"
        "        # Not a source comment.\n"
        '        """\n'
        "        if ready:\n"
        "            pass\n"
    ).replace("\n", newline)

    formatted = scope_markers.format_source(source, indent_width=2)

    assert formatted == (
        "class Example:\n"
        '  """Class docs.\n'
        "\n"
        "    # Literal comment text.\n"
        "    ####\n"
        "    \\tPreserve this tab.\n"
        '    """\n'
        "  def method(self):\n"
        '    r"""Method docs.\n'
        "\n"
        "        # Not a source comment.\n"
        '        """\n'
        "    if ready:\n"
        "      pass\n"
        "    ####\n"
        "  ####\n"
        "####\n"
    ).replace("\n", newline)
    assert scope_markers.format_source(formatted, indent_width=2) == formatted
####


def test_indent_width_normalizes_comments_after_inline_match_cases() -> None:
    source = "match value:\n  case 1: pass\n    # Attached to the case suite.\n  case _: pass\n"

    assert scope_markers.format_source(source, indent_width=2) == (
        "match value:\n  case 1: pass\n    # Attached to the case suite.\n  case _: pass\n  ####\n####\n"
    )
####


def test_cli_indent_width_refuses_ambiguous_mixed_indentation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "ambiguous.py"
    source = "if outer:\n\tpass\n        pass\n"
    path.write_text(source, encoding="utf-8")

    assert cli.main(["--indent-width", "2", "--fix", "--quiet", str(path)]) == 2
    assert path.read_text(encoding="utf-8") == source
    assert "indent" in capsys.readouterr().err.casefold()
####


def test_indent_width_requires_a_positive_value() -> None:
    with pytest.raises(scope_markers.ScopeMarkersError, match="indent_width must be"):
        scope_markers.format_source("pass\n", indent_width=0)
    ####
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_all_compound_statement_families_are_supported(newline: str) -> None:
    source = (
        "async def worker(items: object) -> None:\n"
        "    async for item in items:\n"
        "        async with item:\n"
        "            while item:\n"
        "                break\n"
        "    for item in []:\n"
        "        pass\n"
        "    with open('x') as stream:\n"
        "        pass\n"
        "    try:\n"
        "        match item:\n"
        "            case 1:\n"
        "                pass\n"
        "            case _:\n"
        "                pass\n"
        "    except* OSError:\n"
        "        pass\n"
        "class Example:\n"
        "    pass\n"
        "if ready:\n"
        "    pass\n"
    ).replace("\n", newline)

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 11
    assert scope_markers.format_source(formatted) == formatted
####


def test_elif_else_loop_else_and_try_clauses_get_one_marker_each() -> None:
    source = (
        "if value > 0:\n"
        "    pass\n"
        "elif value < 0:\n"
        "    pass\n"
        "else:\n"
        "    pass\n"
        "for item in items:\n"
        "    pass\n"
        "else:\n"
        "    pass\n"
        "while ready:\n"
        "    break\n"
        "else:\n"
        "    pass\n"
        "try:\n"
        "    pass\n"
        "except OSError:\n"
        "    pass\n"
        "else:\n"
        "    pass\n"
        "finally:\n"
        "    pass\n"
    )

    assert scope_markers.format_source(source).count("####") == 4
####


def test_match_cases_and_match_statement_are_closed_separately() -> None:
    source = "match value:\n    case 1:\n        pass\n    case 2 if ready:\n        pass\n    case _:\n        pass\n"

    formatted = scope_markers.format_source(source)

    assert formatted == (
        "match value:\n"
        "    case 1:\n"
        "        pass\n"
        "    case 2 if ready:\n"
        "        pass\n"
        "    case _:\n"
        "        pass\n"
        "    ####\n"
        "####\n"
    )
    assert scope_markers.format_source(formatted) == formatted
####


def test_multiline_match_case_marker_uses_case_header_indentation() -> None:
    source = "match value:\n    case (\n        1\n    ):\n        pass\n"

    assert scope_markers.format_source(source) == (
        "match value:\n    case (\n        1\n    ):\n        pass\n    ####\n####\n"
    )
####


def test_multiline_match_case_capture_named_case_uses_header_indentation() -> None:
    source = "match value:\n    case (\n        case\n    ):\n        pass\n"

    assert scope_markers.format_source(source) == (
        "match value:\n    case (\n        case\n    ):\n        pass\n    ####\n####\n"
    )
####


def test_explicit_match_case_continuation_uses_header_indentation() -> None:
    source = "match value:\n    case \\\n        case:\n        pass\n"

    assert scope_markers.format_source(source) == (
        "match value:\n    case \\\n        case:\n        pass\n    ####\n####\n"
    )
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_match_case_header_after_comment_is_detected(newline: str) -> None:
    source = (
        newline.join(
            (
                "match value:",
                "    # Cases follow this explanation.",
                "    case 1:",
                "        pass",
            )
        )
        + newline
    )

    assert scope_markers.format_source(source).endswith(
        f"    case 1:{newline}        pass{newline}    ####{newline}####{newline}"
    )
####


def test_cli_fix_accepts_bare_cr_match_statements(tmp_path: Path) -> None:
    path = tmp_path / "bare-cr-match.py"
    path.write_bytes(b"match value:\r    case 1:\r        pass\r")

    assert cli.main(["--fix", "--quiet", str(path)]) == 0
    assert path.read_bytes() == (b"match value:\r    case 1:\r        pass\r    ####\r####\r")
####


def test_cli_fix_detects_a_bare_cr_encoding_cookie(tmp_path: Path) -> None:
    path = tmp_path / "bare-cr-cp1252.py"
    path.write_bytes(b"# coding: cp1252\rmatch value:\r    case 1:\r        label = '\xe9'\r")

    assert cli.main(["--fix", "--quiet", str(path)]) == 0
    assert path.read_bytes() == (
        b"# coding: cp1252\rmatch value:\r    case 1:\r        label = '\xe9'\r    ####\r####\r"
    )
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_standalone_markers_are_recognized_with_all_newline_conventions(
    newline: str,
) -> None:
    source = f"def example() -> None:{newline}    pass{newline}####{newline}"

    assert scope_markers.format_source(source) == source
####


@pytest.mark.parametrize(
    "source",
    (
        "if first:\n    pass\n\felif second:\n    pass\n",
        "\fif first:\n    pass\nelif second:\n    pass\n",
    ),
)
def test_elif_chain_uses_effective_form_feed_indentation(source: str) -> None:
    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 1
    assert scope_markers.format_source(formatted) == formatted
####


def test_nested_match_case_header_after_comment_uses_inner_indentation() -> None:
    source = (
        "match outer:\n"
        "    case 1:\n"
        "        match inner:\n"
        "            # Inner cases follow this explanation.\n"
        "            case 2:\n"
        "                pass\n"
    )

    assert scope_markers.format_source(source).endswith(
        "            case 2:\n                pass\n            ####\n        ####\n    ####\n####\n"
    )
####


def test_large_match_table_uses_stable_case_header_lookup() -> None:
    source = "match value:\n" + "".join(f"    case {index}:\n        pass\n" for index in range(1000))

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 2
    assert scope_markers.format_source(formatted) == formatted
####


def test_long_elif_chain_has_one_boundary_and_is_idempotent() -> None:
    source = (
        "if value == 0:\n    pass\n"
        + "".join(f"elif value == {index}:\n    pass\n" for index in range(1, 1000))
        + "else:\n    pass\n"
    )

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 1
    assert scope_markers.format_source(formatted) == formatted
####


def test_many_independent_compound_statements_are_stable() -> None:
    source = "".join(f"def function_{index}() -> int:\n    return {index}\n" for index in range(1000))

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 1000
    assert scope_markers.format_source(formatted) == formatted
####


def test_deeply_nested_if_scopes_are_stable() -> None:
    # CPython rejects indentation nesting beyond 100 levels.
    depth = 90
    source = "".join(f"{'    ' * level}if value:\n" for level in range(depth))
    source += f"{'    ' * depth}pass\n"

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == depth
    assert scope_markers.format_source(formatted) == formatted
####


def test_deeply_nested_classes_and_functions_are_stable() -> None:
    # Alternate class and function suites while staying below CPython's
    # indentation-depth limit.
    pairs = 40
    source = "".join(
        f"{'    ' * (2 * level)}class Level{level}:\n{'    ' * (2 * level + 1)}def function_{level}():\n"
        for level in range(pairs)
    )
    source += f"{'    ' * (2 * pairs)}pass\n"

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == pairs * 2
    assert scope_markers.format_source(formatted) == formatted
####


@pytest.mark.parametrize(
    "case_header",
    ("case[1]:", 'case{"key": value}:', "case-1:"),
    ids=("sequence-pattern", "mapping-pattern", "negative-pattern"),
)
def test_punctuation_after_case_soft_keyword_is_supported(case_header: str) -> None:
    source = f"match value:\n    {case_header}\n        pass\n"

    formatted = scope_markers.format_source(source)

    assert formatted.endswith("        pass\n    ####\n####\n")
####


def test_one_line_suites_and_semicolon_lists_are_supported() -> None:
    source = (
        "def outer():\n"
        "    if ready: first(); second()\n"
        "    for item in items: consume(item); record(item)\n"
        "    while ready: break\n"
    )

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 4
    assert scope_markers.format_source(formatted) == formatted
####


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("def one(): return 1\n", "def one(): return 1\n####\n"),
        ("class One: pass\n", "class One: pass\n####\n"),
        ("if ready: pass\n", "if ready: pass\n####\n"),
        ("for item in items: consume(item)\n", "for item in items: consume(item)\n####\n"),
        ("while ready: break\n", "while ready: break\n####\n"),
        ("with resource: close(resource)\n", "with resource: close(resource)\n####\n"),
        (
            "try: pass\nexcept Exception: recover()\n",
            "try: pass\nexcept Exception: recover()\n####\n",
        ),
        (
            "async def worker(): return 1\n",
            "async def worker(): return 1\n####\n",
        ),
    ],
)
def test_each_one_line_compound_statement_gets_a_boundary(source: str, expected: str) -> None:
    assert scope_markers.format_source(source) == expected
####


def test_semicolon_suite_boundary_follows_the_complete_physical_line() -> None:
    source = "if ready: first(); second(); third()  # trailing\nvalue = 1\n"

    assert scope_markers.format_source(source) == (
        "if ready: first(); second(); third()  # trailing\n####\nvalue = 1\n"
    )
####


def test_one_line_clauses_share_one_boundary() -> None:
    source = "if ready: first()\nelif retry: second()\nelse: third()\nafter()\n"

    assert scope_markers.format_source(source) == (
        "if ready: first()\nelif retry: second()\nelse: third()\n####\nafter()\n"
    )
####


def test_one_line_nested_suite_boundaries_are_depth_ordered() -> None:
    source = "def outer():\n    if ready: first(); second()\n    after()\n"

    assert scope_markers.format_source(source) == (
        "def outer():\n    if ready: first(); second()\n    ####\n    after()\n####\n"
    )
####


def test_async_one_line_suites_are_marked_inside_the_function() -> None:
    source = (
        "async def worker(items, resource):\n"
        "    async for item in items: consume(item)\n"
        "    async with resource: consume(resource)\n"
    )

    assert scope_markers.format_source(source) == (
        "async def worker(items, resource):\n"
        "    async for item in items: consume(item)\n"
        "    ####\n"
        "    async with resource: consume(resource)\n"
        "    ####\n"
        "####\n"
    )
####


def test_one_line_suite_keeps_a_following_indented_comment_inside_the_scope() -> None:
    source = "def one(): return 1\n    # attached comment\nnext()\n"

    assert scope_markers.format_source(source) == ("def one(): return 1\n    # attached comment\n####\nnext()\n")
####


def test_extra_blank_lines_do_not_push_markers_to_the_end() -> None:
    source = "class Example:\n    def method(self):\n        pass\n\n\n    value = 1\n\n\n"

    assert scope_markers.format_source(source) == (
        "class Example:\n    def method(self):\n        pass\n    ####\n\n\n    value = 1\n####\n\n\n"
    )
####
