# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import pytest

from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge, ScenarioSpec


def test_scenario_outline_expands_one_scenario_per_examples_row(tmp_path: Path) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Adding\n"
        "    When add(<a>, <b>) is called\n"
        "    Then the result is <sum>\n"
        "\n"
        "    Examples:\n"
        "      | a | b | sum |\n"
        "      | 1 | 2 | 3   |\n"
        "      | 0 | 0 | 0   |\n"
    )
    feature_path = tmp_path / "outline_adding.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [
        ScenarioSpec(
            "Adding [example 1]",
            ["When add(1, 2) is called", "Then the result is 3"],
        ),
        ScenarioSpec(
            "Adding [example 2]",
            ["When add(0, 0) is called", "Then the result is 0"],
        ),
    ]


def test_outline_rows_numbered_across_multiple_examples_tables_with_tag_between(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Adding\n"
        "    When add(<a>, <b>) is called\n"
        "\n"
        "    Examples:\n"
        "      |a|b|\n"
        "      |1|2|\n"
        "      |3|4|\n"
        "\n"
        "    @edge\n"
        "    Examples:\n"
        "      |a|b|\n"
        "      |5|6|\n"
    )
    feature_path = tmp_path / "outline_two_tables.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert len(result.scenarios) == 3
    assert [s.name for s in result.scenarios] == [
        "Adding [example 1]",
        "Adding [example 2]",
        "Adding [example 3]",
    ]
    assert result.scenarios == [
        ScenarioSpec("Adding [example 1]", ["When add(1, 2) is called"]),
        ScenarioSpec("Adding [example 2]", ["When add(3, 4) is called"]),
        ScenarioSpec("Adding [example 3]", ["When add(5, 6) is called"]),
    ]


def test_scenario_template_with_scenarios_keyword_expands_per_row(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Template: T\n"
        "    When add(<a>, <b>) is called\n"
        "\n"
        "    Scenarios:\n"
        "|a|b|\n"
        "|1|2|\n"
        "|3|4|\n"
    )
    feature_path = tmp_path / "scenario_template.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert [s.name for s in result.scenarios] == ["T [example 1]", "T [example 2]"]
    assert result.scenarios == [
        ScenarioSpec("T [example 1]", ["When add(1, 2) is called"]),
        ScenarioSpec("T [example 2]", ["When add(3, 4) is called"]),
    ]


def test_outline_cells_keep_backslash_n_literally_and_unescape_only_pipe(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Check\n"
        '    When f.check("<code>") is called\n'
        "\n"
        "    Examples:\n"
        "      | code |\n"
        r"      | import os\nos.system('x') |" "\n"
        r"      | a \| b |" "\n"
    )
    feature_path = tmp_path / "outline_escapes.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [
        ScenarioSpec(
            "Check [example 1]",
            ['When f.check("import os\\nos.system(\'x\')") is called'],
        ),
        ScenarioSpec(
            "Check [example 2]",
            ['When f.check("a | b") is called'],
        ),
    ]
    first_step = result.scenarios[0].steps[0]
    assert "\\n" in first_step
    assert "\n" not in first_step


def test_outline_empty_examples_cell_becomes_empty_string_in_step(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Env\n"
        '    Given AUDIT_DATABASE_URL is set to "<value>"\n'
        "\n"
        "    Examples:\n"
        "      |value|\n"
        "      ||\n"
    )
    feature_path = tmp_path / "outline_empty_cell.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [
        ScenarioSpec("Env [example 1]", ['Given AUDIT_DATABASE_URL is set to ""']),
    ]
    assert len(result.scenarios) == 1
    assert len(result.scenarios[0].steps) == 1
    assert "<value>" not in result.scenarios[0].steps[0]


def test_outline_placeholder_without_matching_column_is_left_verbatim(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Missing\n"
        "    Then <outcome> happens for <a>\n"
        "\n"
        "    Examples:\n"
        "|a|\n"
        "|1|\n"
    )
    feature_path = tmp_path / "outline_missing_column.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [
        ScenarioSpec("Missing [example 1]", ["Then <outcome> happens for 1"]),
    ]
    assert len(result.scenarios) == 1
    assert len(result.scenarios[0].steps) == 1
    step = result.scenarios[0].steps[0]
    assert "<outcome>" in step
    assert "<a>" not in step


def test_outline_row_with_wrong_cell_count_raises_value_error_naming_outline_and_line(
    tmp_path: Path,
) -> None:
    lines = [
        "Feature: F",                        # line 1
        "  Scenario Outline: Bad",           # line 2
        "    When add(<a>, <b>) is called",  # line 3
        "",                                  # line 4
        "    Examples:",                     # line 5
        "|a|b|",                             # line 6
        "|1|2|",                             # line 7
        "|3|4|",                             # line 8
        "|5|6|7|",                           # line 9
    ]
    feature_path = tmp_path / "outline_bad_row.feature"
    feature_path.write_text("\n".join(lines) + "\n")

    with pytest.raises(ValueError) as excinfo:
        GherkinFeatureBridge.parse(feature_path)

    assert "Bad" in str(excinfo.value)
    assert "line 9" in str(excinfo.value)


def test_outline_without_examples_table_stays_single_unexpanded_scenario(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Lonely\n"
        "    When <x> is used\n"
    )
    feature_path = tmp_path / "outline_lonely.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [ScenarioSpec("Lonely", ["When <x> is used"])]
    assert len(result.scenarios) == 1
    assert result.scenarios[0].name == "Lonely"
    assert "[example" not in result.scenarios[0].name
    assert result.scenarios[0].steps == ["When <x> is used"]
    assert "<x>" in result.scenarios[0].steps[0]


def test_plain_scenario_step_data_table_rows_are_not_treated_as_examples(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario: Plain\n"
        "    Given users\n"
        "|name|\n"
        "|ann|\n"
    )
    feature_path = tmp_path / "plain_with_data_table.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [ScenarioSpec("Plain", ["Given users"])]
    assert len(result.scenarios) == 1
    assert result.scenarios[0].name == "Plain"
    assert "[example" not in result.scenarios[0].name
    assert len(result.scenarios[0].steps) == 1
    for step in result.scenarios[0].steps:
        assert "|name|" not in step
        assert "|ann|" not in step


def test_expanded_outline_rows_keep_outline_position_between_plain_scenarios(
    tmp_path: Path,
) -> None:
    lines = [
        "Feature: F",                    # line 1
        "  Scenario: First",             # line 2
        "    Given one",                 # line 3
        "",                              # line 4
        "  Scenario Outline: Middle",    # line 5
        "    When <x> is used",          # line 6
        "",                              # line 7
        "    Examples:",                 # line 8
        "      |x|",                     # line 9
        "      |a|",                     # line 10
        "      |b|",                     # line 11
        "",                              # line 12
        "  Scenario: Last",              # line 13
        "    Then done",                 # line 14
    ]
    feature_path = tmp_path / "outline_in_file_order.feature"
    feature_path.write_text("\n".join(lines) + "\n")

    result = GherkinFeatureBridge.parse(feature_path)

    assert len(result.scenarios) == 4
    assert [s.name for s in result.scenarios] == [
        "First",
        "Middle [example 1]",
        "Middle [example 2]",
        "Last",
    ]
    assert result.scenarios == [
        ScenarioSpec("First", ["Given one"]),
        ScenarioSpec("Middle [example 1]", ["When a is used"]),
        ScenarioSpec("Middle [example 2]", ["When b is used"]),
        ScenarioSpec("Last", ["Then done"]),
    ]


def test_doc_string_lines_are_attached_to_preceding_step_with_indent_removed(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario: S\n"
        "    Given the code\n"
        '      """\n'
        "      x = 1\n"
        "      y = 2\n"
        '      """\n'
        "    Then it runs\n"
    )
    feature_path = tmp_path / "doc_string_attached.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert len(result.scenarios) == 1
    assert result.scenarios[0].name == "S"
    assert len(result.scenarios[0].steps) == 2
    assert result.scenarios[0].steps[0] == "Given the code\nx = 1\ny = 2"
    assert result.scenarios[0].steps[1] == "Then it runs"
    assert result.scenarios == [
        ScenarioSpec("S", ["Given the code\nx = 1\ny = 2", "Then it runs"]),
    ]


def test_gherkin_keywords_inside_doc_string_are_not_parsed_as_feature_or_scenario(
    tmp_path: Path,
) -> None:
    lines = [
        "Feature: Real",              # line 1
        "  Scenario: S",              # line 2
        "    Given the text",         # line 3
        '      """',                  # line 4
        "      Feature: Fake",        # line 5
        "      Scenario: Fake one",   # line 6
        "      Given a fake step",    # line 7
        '      """',                  # line 8
    ]
    feature_path = tmp_path / "doc_string_keywords.feature"
    feature_path.write_text("\n".join(lines) + "\n")

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.title == "Real"
    assert len(result.scenarios) == 1
    assert [s.name for s in result.scenarios] == ["S"]
    assert "Fake one" not in [s.name for s in result.scenarios]
    assert len(result.scenarios[0].steps) == 1
    for step in result.scenarios[0].steps:
        assert '"""' not in step
    assert result.scenarios == [
        ScenarioSpec(
            "S",
            ["Given the text\nFeature: Fake\nScenario: Fake one\nGiven a fake step"],
        ),
    ]


def test_doc_string_strips_only_up_to_opening_delimiter_indent_and_less_indented_line_loses_own_spaces(
    tmp_path: Path,
) -> None:
    lines = [
        "Feature: F",                # line 1
        "  Scenario: S",             # line 2
        "    Given the code",        # line 3
        '      """',                 # line 4: delimiter indented 6
        "          return 1",        # line 5: indented 10 -> keeps 4
        "  end",                     # line 6: indented 2 -> loses only its 2
        '      """',                 # line 7: closing delimiter indented 6
    ]
    feature_path = tmp_path / "doc_string_indent.feature"
    feature_path.write_text("\n".join(lines) + "\n")

    result = GherkinFeatureBridge.parse(feature_path)

    assert len(result.scenarios) == 1
    assert result.scenarios[0].name == "S"
    assert len(result.scenarios[0].steps) == 1
    step = result.scenarios[0].steps[0]
    assert step.startswith("Given the code\n")
    content = step[len("Given the code\n"):]
    assert content == "    return 1\nend"
    assert content.split("\n") == ["    return 1", "end"]
    assert '"""' not in step
    assert result.scenarios == [
        ScenarioSpec("S", ["Given the code\n    return 1\nend"]),
    ]


def test_backtick_doc_string_with_content_type_unescapes_escaped_triple_quotes(
    tmp_path: Path,
) -> None:
    lines = [
        "Feature: F",                       # line 1
        "  Scenario: S",                    # line 2
        "    Given the code",               # line 3
        "      ```python",                  # line 4: backtick delimiter + content type
        r'      s = \"\"\"doc\"\"\"',       # line 5: escaped triple double quotes
        "      ```",                        # line 6: closing delimiter
    ]
    feature_path = tmp_path / "doc_string_backticks_escaped.feature"
    feature_path.write_text("\n".join(lines) + "\n")

    # Sanity: the fixture really holds backslash-escaped quotes on disk.
    assert '\\"\\"\\"doc\\"\\"\\"' in feature_path.read_text()

    result = GherkinFeatureBridge.parse(feature_path)

    expected_step = "Given the code\ns = " + '"""' + "doc" + '"""'
    assert len(result.scenarios) == 1
    assert result.scenarios[0].name == "S"
    assert len(result.scenarios[0].steps) == 1
    step = result.scenarios[0].steps[0]
    assert "\\" not in step
    assert "```" not in step
    assert "python" not in step
    assert step == expected_step
    assert result.scenarios == [ScenarioSpec("S", [expected_step])]


def test_outline_placeholder_inside_doc_string_is_filled_per_examples_row(
    tmp_path: Path,
) -> None:
    feature_text = (
        "Feature: F\n"
        "  Scenario Outline: Code\n"
        "    Given the code\n"
        '      """\n'
        "      x = <value>\n"
        '      """\n'
        "\n"
        "    Examples:\n"
        "|value|\n"
        "|1|\n"
        "|2|\n"
    )
    feature_path = tmp_path / "outline_doc_string_placeholder.feature"
    feature_path.write_text(feature_text)

    result = GherkinFeatureBridge.parse(feature_path)

    assert len(result.scenarios) == 2
    assert [s.name for s in result.scenarios] == [
        "Code [example 1]",
        "Code [example 2]",
    ]
    assert len(result.scenarios[0].steps) == 1
    assert len(result.scenarios[1].steps) == 1
    assert result.scenarios[0].steps[0] == "Given the code\nx = 1"
    assert result.scenarios[1].steps[0] == "Given the code\nx = 2"
    for scenario in result.scenarios:
        for step in scenario.steps:
            assert "<value>" not in step
            assert '"""' not in step
    assert result.scenarios == [
        ScenarioSpec("Code [example 1]", ["Given the code\nx = 1"]),
        ScenarioSpec("Code [example 2]", ["Given the code\nx = 2"]),
    ]


def test_unclosed_doc_string_raises_value_error_naming_opening_delimiter_line(
    tmp_path: Path,
) -> None:
    lines = [
        "Feature: F",            # line 1
        "  Scenario: S",         # line 2
        "    Given the code",    # line 3
        "    And more code",     # line 4
        '      """',             # line 5: opening delimiter, never closed
        "      x = 1",           # line 6
        "      y = 2",           # line 7
    ]
    feature_path = tmp_path / "doc_string_unclosed.feature"
    feature_path.write_text("\n".join(lines) + "\n")

    # Sanity: exactly one delimiter line exists, on line 5.
    physical = feature_path.read_text().splitlines()
    assert [i for i, ln in enumerate(physical, 1) if ln.strip() == '"""'] == [5]

    with pytest.raises(ValueError) as excinfo:
        GherkinFeatureBridge.parse(feature_path)

    assert "line 5" in str(excinfo.value)

def test_doc_string_keeps_trailing_whitespace_and_blank_lines(tmp_path: Path) -> None:
    feature_path = tmp_path / "f.feature"
    feature_path.write_text(
        "Feature: F\n"
        "  Scenario: S\n"
        "    Given the text\n"
        '      """\n'
        "      a  \n"
        "\n"
        "      b\n"
        '      """\n'
    )

    result = GherkinFeatureBridge.parse(feature_path)

    assert result.scenarios == [ScenarioSpec("S", ["Given the text\na  \n\nb"])]
