# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import importlib.util
import inspect
import sysconfig
from pathlib import Path
from textwrap import dedent

from acezero.utils.scenario_view import scenario_view

FEATURE = dedent("""\
# Rules:
#   [R1] add(a, b) returns the sum.

Feature: Sums
  As a clerk

  Background:
    Given a calculator

  @rule-R1
  Scenario: Two numbers
    When add(1, 2) is called
    Then the result is 3

  # Zero is a number too.
  @rule-R1
  Scenario: Zero
    When add(0, 2) is called
    Then the result is 2
""")


def test_scenario_view_issue_65_two_numbers_exact_text():
    assert scenario_view(FEATURE, "Two numbers") == (
        "# Rules:\n"
        "#   [R1] add(a, b) returns the sum.\n"
        "\n"
        "Feature: Sums\n"
        "  As a clerk\n"
        "\n"
        "  Background:\n"
        "    Given a calculator\n"
        "\n"
        "  @rule-R1\n"
        "  Scenario: Two numbers\n"
        "    When add(1, 2) is called\n"
        "    Then the result is 3\n"
    )


def test_scenario_view_issue_65_zero_exact_text():
    assert scenario_view(FEATURE, "Zero") == (
        "# Rules:\n"
        "#   [R1] add(a, b) returns the sum.\n"
        "\n"
        "Feature: Sums\n"
        "  As a clerk\n"
        "\n"
        "  Background:\n"
        "    Given a calculator\n"
        "\n"
        "  # Zero is a number too.\n"
        "  @rule-R1\n"
        "  Scenario: Zero\n"
        "    When add(0, 2) is called\n"
        "    Then the result is 2\n"
    )


OUTLINE = dedent("""\
Feature: Sums

  Scenario Outline: Many
    Given a table
      | a |
    When add(<a>, <b>) is called
    Then the result is <c>

    Examples:
      | a | b | c |
      | 1 | 2 | 3 |
      | 4 | 5 | 9 |

    Examples:
      | a | b | c |
      | 7 | 1 | 8 |

  Scenario: Last
    Then stop
""")


def test_scenario_view_issue_65_many_example_2_exact_text():
    assert scenario_view(OUTLINE, "Many [example 2]") == dedent("""\
        Feature: Sums

          Scenario Outline: Many
            Given a table
              | a |
            When add(<a>, <b>) is called
            Then the result is <c>

            Examples:
              | a | b | c |
              | 4 | 5 | 9 |
    """)


def test_scenario_view_issue_65_many_example_3_keeps_only_later_table_row():
    result = scenario_view(OUTLINE, "Many [example 3]")

    assert "\x7c 7 \x7c 1 \x7c 8 \x7c" in result
    assert "      \x7c a \x7c" in result.splitlines()
    assert result.count("Examples:") == 1
    assert result.count("\x7c a \x7c b \x7c c \x7c") == 1
    assert all(
        fragment not in result
        for fragment in (
            "\x7c 1 \x7c 2 \x7c 3 \x7c",
            "\x7c 4 \x7c 5 \x7c 9 \x7c",
            "Last",
        )
    )


def test_scenario_view_issue_65_alternate_keywords_keep_later_example_row():
    other = OUTLINE.replace(
        "Scenario Outline:", "scenario template:"
    ).replace("Examples:", "Scenarios:")
    result = scenario_view(other, "Many [example 3]")

    assert "scenario template: Many" in result
    assert result.count("Scenarios:") == 1
    assert "| 7 | 1 | 8 |" in result
    assert "| 1 | 2 | 3 |" not in result
    assert "Last" not in result


def test_scenario_view_issue_65_none_name_returns_outline_unchanged():
    assert scenario_view(OUTLINE, None) == OUTLINE


def test_scenario_view_issue_65_empty_name_returns_outline_unchanged():
    assert scenario_view(OUTLINE, "") == OUTLINE


def test_scenario_view_issue_65_missing_name_returns_outline_unchanged():
    assert scenario_view(OUTLINE, "Missing") == OUTLINE


def test_scenario_view_issue_65_out_of_range_example_returns_outline_unchanged():
    assert scenario_view(OUTLINE, "Many [example 4]") == OUTLINE


def test_scenario_view_issue_65_zero_example_number_returns_outline_unchanged():
    assert scenario_view(OUTLINE, "Many [example 0]") == OUTLINE


def test_scenario_view_issue_65_non_outline_example_name_returns_outline_unchanged():
    assert scenario_view(OUTLINE, "Last [example 1]") == OUTLINE


def test_scenario_view_issue_65_duplicate_scenario_name_returns_twice_unchanged():
    TWICE = FEATURE.replace("Scenario: Zero", "Scenario: Two numbers")
    assert scenario_view(TWICE, "Two numbers") == TWICE


def test_scenario_view_issue_65_imports_are_standard_library_or_acezero_utils():
    source = inspect.getsource(
        __import__("acezero.utils.scenario_view", fromlist=["scenario_view"])
    )
    tree = ast.parse(source)
    module_names = [
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    ]
    module_names.extend(
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    )

    stdlib_root = Path(sysconfig.get_path("stdlib")).resolve()
    for module_name in module_names:
        if module_name.startswith("acezero.utils"):
            continue

        spec = importlib.util.find_spec(module_name.split(".", 1)[0])
        assert spec is not None, f"{module_name} is not a standard-library module"
        if spec.origin in {"built-in", "frozen"}:
            continue
        assert spec.origin is not None, f"{module_name} is not a standard-library module"
        origin = Path(spec.origin).resolve()
        assert (
            (origin == stdlib_root or stdlib_root in origin.parents)
            and not {"site-packages", "dist-packages"}.intersection(origin.parts)
        ), f"{module_name} is not a standard-library module"


def test_scenario_view_issue_65_docstring_with_other_delimiter_stays_in_outer():
    QUOTED = "\n".join(
        [
            "Feature: F",
            "",
            "  Scenario: Outer",
            "    Given text",
            "      " + '"' * 3,
            "      ```",
            "      Scenario: Inner",
            "      Examples:",
            "      " + '"' * 3,
            "    Then done",
            "",
            "  Scenario: Next",
            "    Then stop",
            "",
        ]
    )

    outer = scenario_view(QUOTED, "Outer")
    assert "Scenario: Inner" in outer
    assert "Examples:" in outer
    assert "Then done" in outer
    assert "Scenario: Next" not in outer
    assert scenario_view(QUOTED, "Inner") == QUOTED


def test_scenario_view_returns_a_file_without_scenarios_unchanged():
    assert scenario_view("Feature: Empty\n", "Zero") == "Feature: Empty\n"
