# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.utils.rule_coverage import coverage_refusal, parse_rules, rule_coverage, scenario_rules


def test_parse_rules_guard_header_rules_with_continuations_and_order():
    GUARD = (
        '# Built via: ace tdd\n'
        '# [R1] Names start with "test_".\n'
        '# [R2] Errors list dropped\n'
        '#      before changed.\n'
        '#   [R3] Order is kept.\n'
        '# [X1] is not a rule, nor is [R4]without a space.\n'
        '#\n'
        '# [R5] Last.\n'
        'Feature: Guard\n'
        '  # [R6] Not read: after Feature.\n'
        '\n'
        '  @rule-R1\n'
        '  Scenario: Prefix\n'
        '    When f is called\n'
        '    Then 1\n'
    )

    assert parse_rules(feature_text=GUARD) == [
        {"id": "R1", "text": 'Names start with "test_".'},
        {"id": "R2", "text": "Errors list dropped before changed."},
        {"id": "R3", "text": "Order is kept."},
        {"id": "R5", "text": "Last."},
    ]


def test_parse_rules_stop_continuations_at_less_indented_and_blank_comments():
    feature_text = (
        "#   [R1] First\n"
        "#     line two\n"
        "#   line three is not part of it\n"
        "# [R2] Second\n"
        "#\n"
        "#      not part of it either\n"
        "Feature: X\n"
    )

    assert parse_rules(feature_text=feature_text) == [
        {"id": "R1", "text": "First line two"},
        {"id": "R2", "text": "Second"},
    ]


def test_parse_rules_ignores_prose_without_rule_markers():
    assert parse_rules(
        feature_text="# Just prose.\nFeature: X\n  Scenario: a\n    Then 1\n"
    ) == []


def test_parse_rules_rejects_duplicate_rule_ids_with_exact_message():
    with pytest.raises(ValueError) as exc_info:
        parse_rules(feature_text="# [R1] a\n# [R1] b\nFeature: X\n")

    assert str(exc_info.value) == "rule R1 is stated twice"


def test_scenario_rules_tag_order_comments_and_scenario_variants():
    TAGGED = (
        "@depends_on(auth)\n"
        "Feature: X\n"
        "\n"
        "  @rule-R1\n"
        "  Scenario: Prefix\n"
        "    Then 1\n"
        "\n"
        "  Scenario: Plain\n"
        "    Then 2\n"
        "\n"
        "  @smoke @rule-R2 @rule-R1\n"
        "  # a comment between tag lines\n"
        "\n"
        "  @rule-R2\n"
        "  Scenario Outline: Order <n>\n"
        "    Then <n>\n"
        "\n"
        "    Examples:\n"
        "      | n |\n"
        "      | 1 |\n"
        "\n"
        "  @rule-R9\n"
        "  Rule: tags before anything but a scenario are dropped\n"
        "\n"
        "  scenario template: Lower case\n"
        "    Then 3"
    )

    assert scenario_rules(feature_text=TAGGED) == [
        {"scenario": "Prefix", "rules": ["R1"]},
        {"scenario": "Plain", "rules": []},
        {"scenario": "Order <n>", "rules": ["R2", "R1"]},
        {"scenario": "Lower case", "rules": []},
    ]


def test_scenario_rules_skip_doc_strings_and_drop_tags_before_them():
    DOCS = (
        "Feature: X\n"
        "\n"
        "  @rule-R1\n"
        "  Scenario: Outer\n"
        "    Given the text:\n"
        "      \"\"\"\n"
        "      @rule-R9\n"
        "      Scenario: Inner\n"
        "      \"\"\"\n"
        "    Then ok\n"
        "\n"
        "  @rule-R2\n"
        "    \"\"\"\n"
        "    a doc string, not a scenario\n"
        "    \"\"\"\n"
        "  Scenario: After\n"
        "    Then ok\n"
    )

    assert scenario_rules(feature_text=DOCS) == [
        {"scenario": "Outer", "rules": ["R1"]},
        {"scenario": "After", "rules": []},
    ]


def test_rule_coverage_reports_uncovered_rules_and_unknown_scenario_tags():
    feature_text = (
        "# [R1] One.\n"
        "# [R2] Two.\n"
        "# [R3] Three.\n"
        "Feature: X\n"
        "\n"
        "  @rule-R2 @rule-R7\n"
        "  Scenario: Only two\n"
        "    Then 2\n"
        "\n"
        "  @rule-R8\n"
        "  Scenario: Eight\n"
        "    Then 8\n"
    )

    assert rule_coverage(feature_text=feature_text) == {
        "rules": 3,
        "uncovered": ["R1", "R3"],
        "unknown": [
            {"scenario": "Only two", "rule": "R7"},
            {"scenario": "Eight", "rule": "R8"},
        ],
    }


def test_rule_coverage_without_rules_or_tags_is_empty():
    assert rule_coverage(
        feature_text="Feature: X\n  Scenario: a\n    Then 1\n"
    ) == {"rules": 0, "uncovered": [], "unknown": []}


def test_coverage_refusal_combines_uncovered_rules_and_unknown_tags():
    assert coverage_refusal(
        coverage={
            "rules": 3,
            "uncovered": ["R1", "R3"],
            "unknown": [{"scenario": "Only two", "rule": "R7"}],
        },
        feature="features/guard.feature",
    ) == (
        "features/guard.feature: rules with no scenario: R1, R3. Give each a "
        "scenario tagged @rule-<id> with one concrete example of it.\n"
        "features/guard.feature: scenario 'Only two' is tagged @rule-R7, but "
        "no [R7] rule is stated.\n"
        "Build anyway with --allow-uncovered-rules."
    )


def test_coverage_refusal_reports_uncovered_rules_without_unknown_tags():
    assert coverage_refusal(
        coverage={"rules": 1, "uncovered": ["R1"], "unknown": []},
        feature="features/guard.feature",
    ) == (
        "features/guard.feature: rules with no scenario: R1. Give each a "
        "scenario tagged @rule-<id> with one concrete example of it.\n"
        "Build anyway with --allow-uncovered-rules."
    )


def test_coverage_refusal_reports_multiple_unknown_tags_without_uncovered_rules():
    assert coverage_refusal(
        coverage={
            "rules": 0,
            "uncovered": [],
            "unknown": [
                {"scenario": "a", "rule": "R1"},
                {"scenario": "b", "rule": "R2"},
            ],
        },
        feature="features/guard.feature",
    ) == (
        "features/guard.feature: scenario 'a' is tagged @rule-R1, but no [R1] rule is stated.\n"
        "features/guard.feature: scenario 'b' is tagged @rule-R2, but no [R2] rule is stated.\n"
        "Build anyway with --allow-uncovered-rules."
    )


def test_coverage_refusal_all_rules_covered_and_no_unknown_tags_returns_none():
    assert coverage_refusal(
        coverage={"rules": 2, "uncovered": [], "unknown": []},
        feature="features/guard.feature",
    ) is None


def test_parse_rules_stops_at_a_feature_line_in_any_case():
    assert parse_rules(feature_text="# [R1] a\nfeature: X\n# [R2] late\n") == [{"id": "R1", "text": "a"}]


def test_parse_rules_continues_with_a_deeper_line_that_starts_with_a_bracket():
    assert parse_rules(feature_text="# [R1] see\n#      [docs] for more\nFeature: X\n") == [
        {"id": "R1", "text": "see [docs] for more"}
    ]


def test_scenario_rules_ends_a_doc_string_only_at_a_line_that_is_the_delimiter():
    feature_text = (
        "Feature: X\n"
        "  Scenario: a\n"
        "    Given:\n"
        '      """\n'
        '      """not the end\n'
        "      @rule-R1\n"
        "      Scenario: Inside\n"
        '      """\n'
        "  Scenario: b\n"
    )
    assert scenario_rules(feature_text=feature_text) == [
        {"scenario": "a", "rules": []},
        {"scenario": "b", "rules": []},
    ]


def test_parse_rules_accepts_a_tab_after_the_marker():
    assert parse_rules(feature_text="# [R1]\ttab\nFeature: X\n") == [{"id": "R1", "text": "tab"}]


def test_parse_rules_accepts_a_comment_line_with_leading_spaces():
    assert parse_rules(feature_text="  # [R1] a\nFeature: X\n") == [{"id": "R1", "text": "a"}]
