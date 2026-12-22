# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from textwrap import dedent

from acezero.utils.rule_probes import (
    example_inputs,
    parse_probes,
    probe_outcomes,
    probe_prompt,
    probe_report,
)


def test_example_inputs_collects_quoted_values_and_outline_cells_in_order():
    feature_text = dedent(
        """\
        # [R1] Titles name a kind: "birth" also matches "births".

        Feature: Kinds

          Scenario: A birth title
            Given a source titled "Birth Index"
            When kind("Birth Index") is called
            Then the result is "birth"

          Scenario Outline: Other titles
            When kind("<title>") is called
            Then the result is "<kind>"

            Examples:
              | title          | kind   |
              | 1939 Register  | census |
              |                | other  |
        """
    )

    assert example_inputs(feature_text) == [
        "Birth Index",
        "birth",
        "1939 Register",
        "census",
        "other",
    ]


def test_probe_prompt_omits_empty_examples_section_and_preserves_module_fence():
    prompt = probe_prompt(
        [{"id": "R1", "text": "x"}],
        "m.py",
        "X = 1\n",
        [],
        "import m\n",
    )

    assert "Inputs the spec's examples already use" not in prompt
    assert "```python\nX = 1\n```\n\nImport the module exactly as the existing tests do:" in prompt


def test_r3_unparseable_probe_source_returns_empty_result():
    reply = "```python\ndef test_r1_x(:\n```"

    assert parse_probes(reply, ["R1"]) == {"source": "", "tests": {}}


def test_r4_outcomes_sort_rules_and_extract_failure_reasons():
    output = (
        "test_ace_rule_probes.py::test_r6_plural_title FAILED [ 33%]\n"
        "test_ace_rule_probes.py::test_r1_cents PASSED [ 66%]\n"
        "test_ace_rule_probes.py::test_r2_order ERROR [100%]\n"
        "=== short test summary info ===\n"
        "FAILED test_ace_rule_probes.py::test_r6_plural_title - "
        "AssertionError: assert 'other' == 'birth'\n"
        "ERROR test_ace_rule_probes.py::test_r2_order - "
        "NameError: name 'x' is not defined\n"
    )
    tests = {
        "test_r6_plural_title": "R6",
        "test_r1_cents": "R1",
        "test_r2_order": "R2",
        "test_r10_first": "R10",
    }

    assert probe_outcomes(output, tests) == [
        {
            "rule": "R1",
            "test": "test_r1_cents",
            "outcome": "passed",
            "reason": "",
        },
        {
            "rule": "R2",
            "test": "test_r2_order",
            "outcome": "error",
            "reason": "NameError: name 'x' is not defined",
        },
        {
            "rule": "R6",
            "test": "test_r6_plural_title",
            "outcome": "failed",
            "reason": "AssertionError: assert 'other' == 'birth'",
        },
        {
            "rule": "R10",
            "test": "test_r10_first",
            "outcome": "not run",
            "reason": "",
        },
    ]


def test_r5_reports_error_failure_and_not_run_probes_with_reasons():
    assert probe_report(
        [
            {
                "rule": "R1",
                "test": "test_r1_cents",
                "outcome": "passed",
                "reason": "",
            },
            {
                "rule": "R2",
                "test": "test_r2_order",
                "outcome": "error",
                "reason": "NameError: name 'x' is not defined",
            },
            {
                "rule": "R6",
                "test": "test_r6_plural_title",
                "outcome": "failed",
                "reason": "AssertionError: assert 'other' == 'birth'",
            },
            {
                "rule": "R10",
                "test": "test_r10_first",
                "outcome": "not run",
                "reason": "",
            },
        ]
    ) == [
        "rule R2 may not hold: test_r2_order error: NameError: name 'x' is not defined",
        "rule R6 may not hold: test_r6_plural_title failed: AssertionError: assert 'other' == 'birth'",
        "rule R10 may not hold: test_r10_first not run",
    ]


def test_r5_all_passed_probes_report_no_advice():
    assert probe_report(
        [{"rule": "R1", "test": "test_r1_cents", "outcome": "passed", "reason": ""}]
    ) == []


def test_probe_prompt_lists_rules_module_examples_imports_and_naming_instruction():
    prompt = probe_prompt(
        [
            {"id": "R1", "text": "Totals are rounded to cents."},
            {"id": "R6", "text": "Names match in the plural."},
        ],
        "src/kinds.py",
        "def kind(t):\n    return 'birth'\n",
        ["Birth Index", "births"],
        "from src.kinds import kind\n",
    )

    assert prompt.startswith(
        "Write one pytest test for each rule below. The module has passed tests "
        "built from examples of these rules; your tests check the rules with "
        "other inputs, to find where the module meets an example but not its rule.\n\n"
        "Rules:\n"
        "[R1] Totals are rounded to cents.\n"
        "[R6] Names match in the plural.\n\n"
        "Module (src/kinds.py):\n"
        "```python\n"
        "def kind(t):\n"
        "    return 'birth'\n"
        "```\n\n"
        "Inputs the spec's examples already use (use none of these):\n"
        "'Birth Index'\n"
        "'births'\n\n"
        "Import the module exactly as the existing tests do:\n"
        "```python\n"
        "from src.kinds import kind\n"
        "```\n\n"
    )
    assert prompt.endswith(
        "Reply with one ```python fence holding the whole test file, and nothing else."
    )
    assert (
        "Name each test test_<id in lower case>_<what it checks>, such as "
        "test_r6_plural_title."
    ) in prompt


def test_r3_tests_are_mapped_to_their_rules_and_unknown_rules_are_dropped():
    fence = "`" * 3
    reply = (
        f"Here you are:\n{fence}python\nfrom src.kinds import kind\n\n"
        "def test_r6_plural_title():\n    assert kind('Births 1837') == 'birth'\n\n"
        "def test_r9_unknown():\n    assert True\n\n"
        "def helper():\n    pass\n\n"
        f"def test_r1_cents():\n    assert True\n{fence}\n"
    )

    probes = parse_probes(reply, ["R1", "R6"])

    assert list(probes["tests"].items()) == [("test_r6_plural_title", "R6"), ("test_r1_cents", "R1")]
    assert probes["source"].startswith("from src.kinds import kind")


def test_r4_parametrized_failure_uses_case_specific_error_line():
    output = (
        "t.py::test_r11_line_ends[lf] PASSED [ 25%]\n"
        "t.py::test_r11_line_ends[vt] FAILED [ 50%]\n"
        "t.py::test_r6_kind FAILED [ 75%]\n"
        "t.py::test_r6_kind_other PASSED [100%]\n"
        "=== FAILURES ===\n"
        "____ test_r11_line_ends[vt] ____\n"
        "\n"
        "    def test_r11_line_ends(end):\n"
        "E   AssertionError: assert 'other' == 'death'\n"
        "E     \n"
        "E     At index 0 diff\n"
        "____ test_r6_kind ____\n"
        "E   AssertionError: assert ('Births at Leeds', 'other') == ('Births at Leeds', 'birth')\n"
        "=== short test summary info ===\n"
        "FAILED t.py::test_r11_line_ends[vt]\n"
        "FAILED t.py::test_r6_kind\n"
    )
    tests = {
        "test_r11_line_ends": "R11",
        "test_r6_kind": "R6",
        "test_r6_kind_other": "R6",
    }

    assert probe_outcomes(output, tests) == [
        {
            "rule": "R6",
            "test": "test_r6_kind",
            "outcome": "failed",
            "reason": "AssertionError: assert ('Births at Leeds', 'other') == ('Births at Leeds', 'birth')",
        },
        {
            "rule": "R6",
            "test": "test_r6_kind_other",
            "outcome": "passed",
            "reason": "",
        },
        {
            "rule": "R11",
            "test": "test_r11_line_ends",
            "outcome": "failed",
            "reason": "[vt] AssertionError: assert 'other' == 'death'",
        },
    ]
