from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scope_markers import api

# Literal ``####`` values intentionally verify the formatter's defining output.
scope_markers = api


def test_nested_scopes_ending_on_the_same_line_are_ordered_by_depth() -> None:
    source = "def outer():\n    def inner(): pass\n"

    assert scope_markers.format_source(source) == ("def outer():\n    def inner(): pass\n    ####\n####\n")
####


@pytest.mark.skipif(sys.version_info < (3, 12), reason="generic definitions require Python 3.12")
def test_decorated_and_generic_definitions_are_supported_by_the_runtime_parser() -> None:
    source = "@decorator\nclass Box[T]:\n    @decorator\n    def get[U](self, value: U) -> U:\n        return value\n"

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 2
####


@pytest.mark.skipif(sys.version_info < (3, 13), reason="type-parameter defaults require Python 3.13")
def test_type_parameter_defaults_are_supported() -> None:
    source = "class Box[T = int]:\n    def get[U = T](self, value: U) -> U:\n        return value\n"

    assert scope_markers.format_source(source).count("####") == 2
####


@pytest.mark.skipif(sys.version_info < (3, 14), reason="PEP 758 syntax requires Python 3.14")
def test_unparenthesized_multiple_except_types_are_supported() -> None:
    source = "try:\n    connect()\nexcept TimeoutError, ConnectionRefusedError:\n    recover()\n"

    assert scope_markers.format_source(source).count("####") == 1
####


@pytest.mark.skipif(sys.version_info < (3, 14), reason="template strings require Python 3.14")
def test_template_string_marker_text_is_preserved() -> None:
    source = 'TEXT = t"""\n####\n"""\ndef example() -> None:\n    pass\n'

    formatted = scope_markers.format_source(source)

    assert 'TEXT = t"""\n####\n"""' in formatted
    assert formatted.count("####") == 2
####


def test_stub_functions_are_skipped_by_default_and_optionally_marked() -> None:
    source = 'def documented() -> None:\n    """Documentation only."""\ndef ellipsis() -> None: ...\n'

    assert "####" not in scope_markers.format_source(source)
    assert scope_markers.format_source(source, mark_stubs=True).count("####") == 2
####


def test_pass_and_not_implemented_stubs_are_marked() -> None:
    source = "def pass_stub() -> None:\n    pass\ndef raising_stub() -> None:\n    raise NotImplementedError\n"

    assert scope_markers.format_source(source).count("####") == 2
####


def test_existing_misplaced_and_duplicate_markers_are_canonicalized() -> None:
    source = "####\ndef example() -> None:\n    pass\n    ####\n####\n\n"

    assert scope_markers.format_source(source) == ("def example() -> None:\n    pass\n####\n\n")
####


def test_marker_like_comments_are_not_owned_by_the_formatter() -> None:
    source = "##### heading\n#### explanation\nvalue = 1  # ####\ndef example() -> None:\n    pass\n"

    formatted = scope_markers.format_source(source)

    assert "##### heading\n" in formatted
    assert "#### explanation\n" in formatted
    assert "value = 1  # ####\n" in formatted
    assert formatted.count("\n####\n") == 1
####


def test_file_scope_marker_opt_out_preserves_source() -> None:
    source = "# scope-markers: off\ndef example():\n    pass\n"

    assert scope_markers.format_source(source, indent_width=2) == source
    assert scope_markers.format_source(source) == source
    assert scope_markers.explain_source(source) == ()
####


def test_file_scope_marker_opt_out_preserves_unterminated_source() -> None:
    source = "# scope-markers: off\nvalue = (\n"

    assert scope_markers.format_source(source) == source
    assert scope_markers.explain_source(source) == ()
####


def test_ignore_next_skips_one_boundary_but_not_nested_scopes() -> None:
    source = "# scope-markers: ignore-next\ndef outer():\n    def inner():\n        pass\n    pass\n"
    expected = "# scope-markers: ignore-next\ndef outer():\n    def inner():\n        pass\n    ####\n    pass\n"

    assert scope_markers.format_source(source) == expected
    assert scope_markers.format_source(expected) == expected
####


def test_ignore_next_block_skips_a_boundary_and_all_nested_scopes() -> None:
    source = (
        "# scope-markers: ignore-next-block\n"
        "@legacy\n"
        "class LegacyContainer:\n"
        "    def old_method(self) -> None:\n"
        "        if ready:\n"
        "            pass\n"
        "    def another_method(self) -> None:\n"
        "        pass\n"
        "def current() -> None:\n"
        "    pass\n"
    )

    formatted = scope_markers.format_source(source)

    assert formatted == (
        "# scope-markers: ignore-next-block\n"
        "@legacy\n"
        "class LegacyContainer:\n"
        "    def old_method(self) -> None:\n"
        "        if ready:\n"
        "            pass\n"
        "    def another_method(self) -> None:\n"
        "        pass\n"
        "def current() -> None:\n"
        "    pass\n"
        "####\n"
    )
    assert scope_markers.format_source(formatted) == formatted
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_recursive_directives_coexist_with_other_tool_directives(
    newline: str,
) -> None:
    source = (
        "# scope-markers: ignore-next-block\n"
        "# noqa: E501\n"
        "# pyright: ignore[reportUnusedClass] \n"
        "# noinspection PyUnusedLocal\n"
        "@legacy\n"
        "class LegacyContainer:\n"
        "    # noqa: D102\n"
        "    def old_method(self) -> None:\n"
        "        # pyright: ignore[reportUnreachable]\n"
        "        if ready:\n"
        "            pass\n"
        "    # noinspection PyMethodMayBeStatic\n"
        "    def another_method(self) -> None:\n"
        "        pass\n"
        "def current() -> None:\n"
        "    pass\n"
    ).replace("\n", newline)

    formatted = scope_markers.format_source(source)

    assert formatted == source + f"####{newline}"
    assert scope_markers.format_source(formatted) == formatted
####


@pytest.mark.parametrize(
    ("prefix", "header", "suite"),
    (
        (
            "if ready:\n    pass\n",
            "else:",
            "    def fallback() -> None:\n        pass\n",
        ),
        (
            "try:\n    pass\n",
            "except ValueError:",
            "    def recover() -> None:\n        pass\n",
        ),
        (
            "try:\n    pass\n",
            "finally:",
            "    def close() -> None:\n        pass\n",
        ),
    ),
)
def test_ignore_next_block_before_clause_keeps_enclosing_boundary(prefix: str, header: str, suite: str) -> None:
    source = prefix + (f"# scope-markers: ignore-next-block\n{header}\n{suite}")
    policy = api.MarkerPolicy(selected=api.expand_selectors(("all",)))

    formatted = scope_markers.format_source(source, policy=policy)

    assert "# scope-markers: ignore-next-block\n" in formatted
    assert formatted.count("####") == 2
####


@pytest.mark.parametrize(
    "source",
    (
        ("# scope-markers: ignore-next-block\nif ready: work()\n"),
        ("# scope-markers: ignore-next-block\nfor item in items: consume(item)\n"),
        ("# scope-markers: ignore-next-block\nwhile ready: work()\n"),
        ("# scope-markers: ignore-next-block\ntry: work()\nexcept OSError: recover()\n"),
    ),
)
def test_ignore_next_block_prefers_complete_statement_on_shared_header(
    source: str,
) -> None:
    policy = api.MarkerPolicy(selected=api.expand_selectors(("all",)))

    assert scope_markers.format_source(source, policy=policy) == source
####


def test_ignore_next_targets_complete_statement_on_shared_header() -> None:
    source = "# scope-markers: ignore-next\nif ready: work()\n"
    policy = api.MarkerPolicy(selected=api.expand_selectors(("all",)))

    explanations = scope_markers.explain_source(source, policy=policy)

    assert explanations[0].kind is api.BoundaryKind.STATEMENT_IF
    assert explanations[0].reason == "ignored by source directive"
    assert explanations[1].kind is api.BoundaryKind.CLAUSE_IF_BODY
    assert explanations[1].will_mark is True
####


def test_ignore_next_clause_targets_logical_candidate_not_shared_marker() -> None:
    source = "if ready:\n    work()\n# scope-markers: ignore-next\nelse:\n    recover()\n"
    policy = api.MarkerPolicy(selected=api.expand_selectors(("all",)))

    explanations = api.explain_source(source, policy=policy)

    assert any(
        explanation.kind is api.BoundaryKind.STATEMENT_IF and explanation.will_mark for explanation in explanations
    )
    assert any(
        explanation.kind is api.BoundaryKind.CLAUSE_IF_ELSE
        and not explanation.will_mark
        and explanation.reason == "ignored by source directive"
        for explanation in explanations
    )
####


def test_ignore_next_block_case_preserves_match_boundary() -> None:
    source = (
        "match value:\n"
        "    # scope-markers: ignore-next-block\n"
        "    case 1:\n"
        "        if ready:\n"
        "            pass\n"
        "    case 2:\n"
        "        pass\n"
    )
    policy = api.MarkerPolicy(selected=api.expand_selectors(("all",)))

    formatted = scope_markers.format_source(source, policy=policy)

    assert formatted.count("####") == 2
    assert formatted.endswith("    ####\n####\n")
####


def test_directive_like_comments_are_not_treated_as_scope_directives() -> None:
    source = (
        "# noqa: scope-markers: ignore-next-block\n"
        "# pyright: ignore[scope-markers]\n"
        "# noinspection scope-markers: ignore-next\n"
        "def example() -> None:\n"
        "    pass\n"
    )

    assert scope_markers.format_source(source).endswith("    pass\n####\n")
####


@pytest.mark.parametrize("marker", ("##", "###", "#####"))
@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_local_hash_marker_style_is_detected_and_preserved(marker: str, newline: str) -> None:
    source = f"def example() -> None:\n    pass\n{marker}\n".replace("\n", newline)

    assert scope_markers.format_source(source) == source
####


@pytest.mark.parametrize("marker", ("###", "#####"))
def test_strip_markers_removes_local_hash_marker_style(marker: str) -> None:
    source = f"def example() -> None:\n    pass\n{marker}\nvalue = 1\n"

    assert scope_markers.strip_markers(source) == ("def example() -> None:\n    pass\nvalue = 1\n")
####


def test_hash_comment_with_text_is_not_a_marker_style() -> None:
    source = "def example() -> None:\n    pass\n### section\n"

    formatted = scope_markers.format_source(source)

    assert formatted.endswith("####\n### section\n")
####


def test_tabbed_scope_uses_local_indentation_with_detected_marker_style() -> None:
    source = "if outer:\n\tdef example() -> None:\n\t\tpass\n\t##\n##\n"

    assert scope_markers.format_source(source) == ("if outer:\n\tdef example() -> None:\n\t\tpass\n\t##\n##\n")
####


def test_conflicting_marker_styles_are_reported() -> None:
    source = "def first() -> None:\n    pass\n##\ndef second() -> None:\n    pass\n####\n"

    with pytest.raises(
        scope_markers.ScopeMarkersError,
        match="conflicting standalone marker styles: ##, ####; keep one marker style",
    ):
        scope_markers.format_source(source)
    ####
####


def test_marker_text_inside_multiline_string_is_preserved() -> None:
    source = 'TEXT = """\n####\n"""\ndef example() -> None:\n    pass\n'

    formatted = scope_markers.format_source(source)

    assert 'TEXT = """\n####\n"""' in formatted
    assert formatted.count("####") == 2
####


def test_unicode_line_separator_inside_string_does_not_corrupt_token_rows() -> None:
    source = "TEXT = 'left\u2028right'\ndef example() -> None:\n    pass\n"

    formatted = scope_markers.format_source(source)

    assert "left\u2028right" in formatted
    assert formatted.endswith("####\n")
####


def test_trailing_indented_comment_stays_inside_scope() -> None:
    source = "def example() -> None:\n    pass\n    # Still visually belongs to example.\n\n"

    assert scope_markers.format_source(source) == (
        "def example() -> None:\n    pass\n    # Still visually belongs to example.\n####\n\n"
    )
####


def test_tab_indentation_and_visually_equal_space_comment_are_distinguished() -> None:
    source = (
        "if outer:\n"
        "\tdef example() -> None:\n"
        "\t\tpass\n"
        "        # Same visual indentation as the tabbed def, not inside it.\n"
    )

    assert scope_markers.format_source(source) == (
        "if outer:\n"
        "\tdef example() -> None:\n"
        "\t\tpass\n"
        "\t####\n"
        "        # Same visual indentation as the tabbed def, not inside it.\n"
        "####\n"
    )
####


def test_mixed_valid_space_widths_keep_each_scope_indent() -> None:
    source = (
        "class Example:\n"
        "  def first(self):\n"
        "      if ready:\n"
        "          pass\n"
        "      ##\n"
        "  def second(self):\n"
        "      pass\n"
        "##\n"
    )

    assert scope_markers.format_source(source) == (
        "class Example:\n"
        "  def first(self):\n"
        "      if ready:\n"
        "          pass\n"
        "      ##\n"
        "  ##\n"
        "  def second(self):\n"
        "      pass\n"
        "  ##\n"
        "##\n"
    )
####


def test_tabbed_nesting_uses_local_indentation_and_detected_marker_style() -> None:
    source = "class Example:\n\tdef first(self):\n\t\tif ready:\n\t\t\tpass\n\t\t##\n\t##\n##\n"

    assert scope_markers.format_source(source) == (
        "class Example:\n\tdef first(self):\n\t\tif ready:\n\t\t\tpass\n\t\t##\n\t##\n##\n"
    )
####


def test_top_level_function_marker_returns_to_column_zero_after_tabbed_body() -> None:
    source = "def example():\n\tpass\n####\n"

    assert scope_markers.format_source(source) == "def example():\n\tpass\n####\n"
####


def test_inconsistent_tab_and_space_indentation_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "inconsistent.py"
    path.write_bytes(b"if outer:\n\tpass\n    pass\n")

    changed, error = scope_markers.process_file(path, fix=False)

    assert changed is False
    assert error is not None
    assert "indent" in error
####


def test_form_feed_indentation_is_preserved() -> None:
    source = "if ready:\n\f    pass\n"

    assert scope_markers.format_source(source) == "if ready:\n\f    pass\n####\n"
####


def test_missing_final_newline_is_repaired_before_marker() -> None:
    source = "def example() -> None:\n    pass"

    assert scope_markers.format_source(source) == "def example() -> None:\n    pass\n####\n"
####


def test_unterminated_final_scope_uses_nearest_newline() -> None:
    source = "def first():\r\n    pass\r\ndef final():\n    pass"

    assert scope_markers.format_source(source) == ("def first():\r\n    pass\r\n####\r\ndef final():\n    pass\n####\n")
####


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_newline_convention_is_preserved(newline: str) -> None:
    source = newline.join(("def example() -> None:", "    pass", ""))

    assert scope_markers.format_source(source) == newline.join(("def example() -> None:", "    pass", "####", ""))
####


def test_mixed_newlines_use_the_local_preceding_line_ending() -> None:
    source = "def first():\r\n    pass\r\n\r\ndef second():\n    pass\n"

    assert scope_markers.format_source(source) == (
        "def first():\r\n    pass\r\n####\r\n\r\ndef second():\n    pass\n####\n"
    )
####


def test_large_source_with_many_compound_statements_is_stable() -> None:
    source = "".join(f"def function_{index}():\n    pass\n" for index in range(1_000))

    formatted = scope_markers.format_source(source)

    assert formatted.count("####") == 1_000
    assert scope_markers.format_source(formatted) == formatted
####


def test_extremely_long_physical_line_is_preserved() -> None:
    value = "x" * 100_000
    source = f"value = '{value}'\ndef example():\n    pass\n"

    formatted = scope_markers.format_source(source)

    assert f"value = '{value}'\n" in formatted
    assert formatted.endswith("    pass\n####\n")
####
