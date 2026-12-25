from __future__ import annotations

import re
from pathlib import Path

import pytest

from scope_markers import api, cli


def test_marker_policy_can_select_existing_boundary_kinds_and_filter_shapes() -> None:
    source = (
        "def outer():\n"
        "    if ready:\n"
        "        work()\n"
        "match value:\n"
        "    case 1:\n"
        "        handle()\n"
        "    case _:\n"
        "        fallback()\n"
    )
    definitions = api.MarkerPolicy(selected=api.expand_selectors(("definitions",)))
    complete_statements = api.MarkerPolicy(selected=api.expand_selectors(("complete-statements",)))
    cases = api.MarkerPolicy(selected=api.expand_selectors(("clause.match.case",)))
    statements = api.statements_policy()
    all_boundaries = api.MarkerPolicy(selected=api.expand_selectors(("all",)))
    nested = api.MarkerPolicy(selected=api.expand_selectors(("complete-statements",)), min_depth=1)

    assert api.format_source(source) == api.format_source(source, policy=statements)
    assert api.format_source(source, policy=definitions).count("####") == 1
    assert api.format_source(source, policy=complete_statements).count("####") == 3
    assert api.format_source(source, policy=statements).count("####") == 4
    assert api.format_source(source, policy=cases).count("####") == 2
    assert api.format_source(source, policy=all_boundaries).count("####") == 5
    assert api.format_source(source, policy=nested).count("####") == 1
####


def test_marker_policy_filters_inline_and_short_suites() -> None:
    source = "if ready: work()\nif (\n    later\n): work()\nif tomorrow:\n    work()\n"
    policy = api.MarkerPolicy(
        selected=api.expand_selectors(("statement.if",)),
        skip_inline_suites=True,
        min_body_lines=2,
    )

    assert api.format_source(source, policy=policy) == source
####


def test_clause_selectors_mark_each_if_branch_without_duplicate_final_marker() -> None:
    source = "if first:\n    handle_first()\nelif second:\n    handle_second()\nelse:\n    handle_default()\n"
    all_boundaries = api.MarkerPolicy(selected=api.expand_selectors(("all",)))
    final_else = api.MarkerPolicy(selected=api.expand_selectors(("clause.if.else",)))

    assert api.expand_selectors(("clause.if",)) == frozenset(
        {
            api.BoundaryKind.CLAUSE_IF_BODY,
            api.BoundaryKind.CLAUSE_IF_ELIF,
            api.BoundaryKind.CLAUSE_IF_ELSE,
        }
    )
    assert api.format_source(source, policy=all_boundaries) == (
        "if first:\n"
        "    handle_first()\n"
        "####\n"
        "elif second:\n"
        "    handle_second()\n"
        "####\n"
        "else:\n"
        "    handle_default()\n"
        "####\n"
    )
    assert api.format_source(source, policy=final_else).endswith("else:\n    handle_default()\n####\n")
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_loop_and_try_clause_selectors_mark_owned_suites(newline: str) -> None:
    source = (
        "for item in items:\n"
        "    handle(item)\n"
        "else:\n"
        "    finish()\n"
        "while ready:\n"
        "    wait()\n"
        "else:\n"
        "    recover()\n"
        "try:\n"
        "    work()\n"
        "except OSError:\n"
        "    repair()\n"
        "else:\n"
        "    commit()\n"
        "finally:\n"
        "    close()\n"
    )
    policy = api.MarkerPolicy(selected=api.expand_selectors(("loops", "exceptions")))

    formatted = api.format_source(source.replace("\n", newline), policy=policy)

    assert formatted.count("####") == 8
    assert f"    handle(item){newline}####{newline}else:" in formatted
    assert f"    repair(){newline}####{newline}else:" in formatted
    assert f"    close(){newline}####{newline}" in formatted
    assert api.format_source(formatted, policy=policy) == formatted
####


def test_inline_clause_suites_respect_policy_filters() -> None:
    source = "try: work()\nexcept OSError: repair()\nfinally: close()\n"
    policy = api.MarkerPolicy(
        selected=api.expand_selectors(("clause.try",)),
        skip_inline_suites=True,
    )

    assert api.format_source(source, policy=policy) == source
####


@pytest.mark.parametrize("newline", ("\n", "\r\n", "\r"))
def test_except_star_clause_selector_uses_the_handler_header(newline: str) -> None:
    source = (
        "try:\n    work()\n# A comment must not hide the following clause header.\nexcept* OSError:\n    repair()\n"
    ).replace("\n", newline)
    policy = api.MarkerPolicy(selected=api.expand_selectors(("clause.try.except",)))

    assert api.format_source(source, policy=policy) == (
        "try:"
        f"{newline}"
        "    work()"
        f"{newline}"
        "# A comment must not hide the following clause header."
        f"{newline}"
        "except* OSError:"
        f"{newline}"
        "    repair()"
        f"{newline}"
        "####"
        f"{newline}"
    )
####


def test_policy_toml_is_strict_and_can_change_cli_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "example.py"
    source.write_text("if ready:\n    work()\n", encoding="utf-8")
    config = tmp_path / "scope-markers.toml"
    config.write_text('preset = "definitions"\n', encoding="utf-8")

    policy = api.load_policy(config)
    assert api.format_source(source.read_text(encoding="utf-8"), policy=policy) == ("if ready:\n    work()\n")
    assert cli.main(["--config", str(config), "--quiet", str(source)]) == 0
    assert cli.main(["--config", str(config), "--show-settings", str(source)]) == 0
    assert "select = [statement.class, statement.function, statement.method]" in capsys.readouterr().out

    config.write_text('select = ["statement.iff"]\n', encoding="utf-8")
    with pytest.raises(api.PolicyError, match="unknown selector"):
        api.load_policy(config)
    ####
####


def test_readme_complete_policy_example_is_accepted(tmp_path: Path) -> None:
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    match = re.search(
        r"The complete accepted configuration shape.*?```toml\n(.*?)```",
        readme,
        re.DOTALL,
    )
    assert match is not None

    config = tmp_path / "pyproject.toml"
    config.write_text(match.group(1), encoding="utf-8")

    policy = api.load_policy(config)

    assert api.BoundaryKind.STATEMENT_FUNCTION in policy.selected
    assert api.BoundaryKind.CLAUSE_IF_BODY in policy.selected
####


def test_per_file_policy_overrides_apply_in_declaration_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "scope-markers.toml"
    source = tmp_path / "src" / "module.py"
    test_source = tmp_path / "tests" / "unit" / "module.py"
    source.parent.mkdir()
    test_source.parent.mkdir(parents=True)
    source.write_text("if ready:\n    work()\n", encoding="utf-8")
    test_source.write_text("if ready:\n    work()\n", encoding="utf-8")
    config.write_text(
        'preset = "definitions"\n'
        "\n"
        "[[per-file]]\n"
        'patterns = ["tests/**"]\n'
        'preset = "statements"\n'
        'extend-select = ["clause.if"]\n'
        "\n"
        "[[per-file]]\n"
        'patterns = ["tests/unit/**"]\n'
        'ignore = ["clause.if.body"]\n',
        encoding="utf-8",
    )

    source_policy = api.resolve_policy(config, source)
    test_policy = api.resolve_policy(config, test_source)

    assert source_policy.selected == api.expand_selectors(("definitions",))
    assert api.BoundaryKind.CLAUSE_IF_ELIF in test_policy.selected
    assert api.BoundaryKind.CLAUSE_IF_ELSE in test_policy.selected
    assert api.BoundaryKind.CLAUSE_IF_BODY not in test_policy.selected
    assert cli.main(["--config", str(config), "--quiet", str(source)]) == 0
    assert cli.main(["--config", str(config), "--quiet", str(test_source)]) == 1
    assert cli.main(["--config", str(config), "--show-settings", str(test_source)]) == 0
    assert "clause.if.else" in capsys.readouterr().out
####


def test_symlink_policy_uses_lexical_path_and_config_location(tmp_path: Path) -> None:
    source = tmp_path / "external" / "module.py"
    link = tmp_path / "src" / "link.py"
    config = tmp_path / "scope-markers.toml"
    source.parent.mkdir()
    link.parent.mkdir()
    source.write_text("def example():\n    pass\n", encoding="utf-8")
    config.write_text(
        'preset = "none"\n\n[[per-file]]\npatterns = ["src/**"]\nextend-select = ["statement.function"]\n',
        encoding="utf-8",
    )
    try:
        link.symlink_to(source)
    except OSError:
        pytest.skip("symlink creation is not permitted")
    ####

    assert api.find_config(link) == config
    policy = api.resolve_policy(config, link)
    assert api.BoundaryKind.STATEMENT_FUNCTION in policy.selected
    assert cli.main(["--fix", "--quiet", str(link)]) == 0
    assert source.read_text(encoding="utf-8").endswith("####\n")
####


def test_per_file_policy_overrides_are_strict(tmp_path: Path) -> None:
    config = tmp_path / "scope-markers.toml"
    config.write_text(
        '[[per-file]]\npatterns = ["src/**"]\nunknown-option = true\n',
        encoding="utf-8",
    )

    with pytest.raises(api.PolicyError, match="per-file override 1"):
        api.load_policy(config)
    ####

    config.write_text('[[per-file]]\npreset = "none"\n', encoding="utf-8")
    with pytest.raises(api.PolicyError, match="requires at least one pattern"):
        api.load_policy(config)
    ####

    config.write_text('[[per-file]]\npatterns = [""]\n', encoding="utf-8")
    with pytest.raises(api.PolicyError, match="patterns must not be empty"):
        api.load_policy(config)
    ####
####


def test_explain_source_reports_filter_and_duplicate_decisions() -> None:
    source = "if ready:\n    work()\nelse:\n    recover()\n"
    all_policy = api.MarkerPolicy(selected=api.expand_selectors(("all",)))
    inline_policy = api.MarkerPolicy(
        selected=api.expand_selectors(("statement.if",)),
        skip_inline_suites=True,
    )

    explanations = api.explain_source(source, policy=all_policy)
    inline_explanation = api.explain_source("if ready: work()\n", policy=inline_policy)

    assert any(
        explanation.kind is api.BoundaryKind.STATEMENT_IF and explanation.will_mark and explanation.reason == "selected"
        for explanation in explanations
    )
    assert any(
        explanation.kind is api.BoundaryKind.CLAUSE_IF_ELSE
        and not explanation.will_mark
        and explanation.reason == "duplicates selected statement.if boundary"
        for explanation in explanations
    )
    assert inline_explanation[0].reason == "inline suite is skipped"
####


def test_match_case_rules_inherit_owning_match_facts(tmp_path: Path) -> None:
    config = tmp_path / "scope-markers.toml"
    config.write_text(
        'select = ["clause.match.case"]\n\n[rules."clause.match.case"]\nrequire = ["function-level", "nested"]\n',
        encoding="utf-8",
    )
    source = "def outer(value: object) -> None:\n    match value:\n        case 1:\n            pass\n"

    policy = api.load_policy(config)

    assert api.format_source(source, policy=policy).endswith("            pass\n        ####\n")
####


def test_cli_explain_reports_resolved_policy_decisions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "inline.py"
    source.write_text("if ready: work()\n", encoding="utf-8")

    assert cli.main(["--select", "statement.if", "--skip-inline-suites", "--explain", str(source)]) == 0

    output = capsys.readouterr().out
    assert f"{source}:1: skip statement.if: inline suite is skipped" in output
####


def test_cli_rejects_explain_with_an_incompatible_operation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "example.py"
    source.write_text("pass\n", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        cli.main(["--fix", "--explain", str(source)])
    ####

    assert error.value.code == 2
    assert "--explain cannot be used with --fix or --diff" in capsys.readouterr().err
####


def test_policy_rule_predicates_and_nearest_config_apply_per_file(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    source = nested / "example.py"
    source.write_text("if ready:\n    work()\n", encoding="utf-8")
    (tmp_path / "scope-markers.toml").write_text('preset = "definitions"\n', encoding="utf-8")
    (nested / "scope-markers.toml").write_text(
        'select = ["statement.if"]\n[rules."statement.if"]\nrequire = ["has-else"]\n',
        encoding="utf-8",
    )

    assert cli.main(["--fix", "--quiet", str(source)]) == 0
    assert source.read_text(encoding="utf-8") == "if ready:\n    work()\n"

    assert api.load_policy(nested / "scope-markers.toml").selected == frozenset({api.BoundaryKind.STATEMENT_IF})
####


def test_cli_policy_options_are_listed_and_rejected_while_stripping(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--list-selectors"]) == 0
    assert "statement.function" in capsys.readouterr().out

    with pytest.raises(SystemExit) as error:
        cli.main(["--strip", "--preset", "definitions"])
    ####

    assert error.value.code == 2
    assert "marker-policy options cannot be used with --strip" in capsys.readouterr().err
####


@pytest.mark.parametrize(
    ("selector", "required", "accepted", "rejected"),
    [
        (
            "statement.if",
            ("has-elif", "has-else"),
            "if a: run()\nelif b: wait()\nelse: stop()\n",
            "if a: run()\nelif b: wait()\n",
        ),
        (
            "statement.try",
            ("multiple-handlers", "has-finally"),
            "try: work()\nexcept ValueError: retry()\nexcept OSError: stop()\nfinally: close()\n",
            "try: work()\nexcept ValueError: retry()\nfinally: close()\n",
        ),
        (
            "statement.try",
            ("multiple-handlers", "has-finally"),
            "try: work()\nexcept* ValueError: retry()\nexcept* OSError: stop()\nfinally: close()\n",
            "try: work()\nexcept* ValueError: retry()\nexcept* OSError: stop()\n",
        ),
        (
            "statement.match",
            ("multiple-cases",),
            "match x:\n    case 1: run()\n    case _: stop()\n",
            "match x:\n    case _: stop()\n",
        ),
    ],
)
def test_statement_predicates_require_all_matching_facts(
    tmp_path: Path, selector: str, required: tuple[str, ...], accepted: str, rejected: str
) -> None:
    config = tmp_path / "scope-markers.toml"
    config.write_text(
        f'select = ["{selector}"]\n[rules."{selector}"]\nrequire = {list(required)!r}\n',
        encoding="utf-8",
    )
    policy = api.load_policy(config)
    assert api.format_source(accepted, policy=policy) == accepted + "####\n"
    assert api.format_source(rejected, policy=policy) == rejected
####
