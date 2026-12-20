# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/cognitive_trace.py (features/cognitive_trace.feature).

Stdlib only: this module must never import acezero.agents.*, acezero.playbook.* or
acezero.audit.*. Every failing case is COMPLETE_TRACE or COMPLETE_REPLY with one
edit, so each test fails for exactly the reason it names.
"""

import pytest

from acezero.utils.cognitive_trace import (
    CODE_MARKERS,
    TRACE_TAG,
    check_reply,
    parse_trace,
    split_reply,
    validate_trace,
)

REQUIREMENT = "    <requirement>served is capped at max_chars</requirement>\n"
ASSERTION = "    <assertion>a 40-char budget serves a and overflows b and c</assertion>\n"
GAP = "    <gap>max_chars defaults to 4000</gap>\n"
RULE = '    <rule id="ctx-02672">do not move existing helpers</rule>\n'
INPUT = '    <input name="bullets">list of bullet dicts</input>\n'
RETURNS = "    <returns>{served, overflow}</returns>\n"
EDGE_CASE = "    <edge_case>an empty list</edge_case>\n"

SPEC_SECTION = f"  <spec_requirements>\n{REQUIREMENT}  </spec_requirements>\n"
TESTS_SECTION = f"  <test_assertions>\n{ASSERTION}  </test_assertions>\n"
GAPS_SECTION = f"  <gaps>\n{GAP}  </gaps>\n"
RULES_SECTION = f"  <playbook_rules>\n{RULE}  </playbook_rules>\n"
SHAPES_SECTION = f"  <shapes>\n{INPUT}{RETURNS}{EDGE_CASE}  </shapes>\n"
CALLERS = (
    "  <callers>\n"
    '    <caller module="acezero/cli/factory.py">calls neighbourhood(graph, target); '
    "its signature is unchanged</caller>\n"
    "  </callers>\n"
)

COMPLETE_TRACE = (
    "<cognitive_trace>\n"
    + SPEC_SECTION
    + TESTS_SECTION
    + GAPS_SECTION
    + RULES_SECTION
    + SHAPES_SECTION
    + "</cognitive_trace>"
)
CODE_FENCE = '```python\nprint("ok")\n```\n'
COMPLETE_REPLY = f"Plan:\n{COMPLETE_TRACE}\n{CODE_FENCE}"
CURATED = ["ctx-02672"]

COMPLETE_PARSE = {
    "spec_requirements": ["served is capped at max_chars"],
    "test_assertions": ["a 40-char budget serves a and overflows b and c"],
    "gaps": ["max_chars defaults to 4000"],
    "playbook_rules": {"ctx-02672": "do not move existing helpers"},
    "inputs": {"bullets": "list of bullet dicts"},
    "returns": "{served, overflow}",
    "edge_cases": ["an empty list"],
    "callers": {},
    "requirement_rules": [],
    "errors": [],
}


def edited(old, new, text=COMPLETE_TRACE):
    """text with its one occurrence of old replaced by new."""
    assert text.count(old) == 1, f"{old!r} must occur exactly once"
    return text.replace(old, new)


def validated(trace, curated_ids=CURATED):
    return validate_trace(parse_trace(trace), curated_ids=curated_ids)


# --- Scenarios ---


def test_complete_trace_is_accepted_and_code_is_passed_on():
    result = check_reply(COMPLETE_REPLY, curated_ids=CURATED)

    assert result["ok"] is True
    assert result["errors"] == []
    assert result["code_reply"] == f"Plan:\n\n{CODE_FENCE}"
    assert result["trace"] == COMPLETE_PARSE


def test_trace_precedence():
    search_block = 'Plan:\n<<<<<<< SEARCH\nprint("old")\n=======\nprint("new")\n>>>>>>> REPLACE\n'
    replies_and_errors = [
        (f"Plan:\n{CODE_FENCE}{COMPLETE_TRACE}", ["code appears before <cognitive_trace>"]),
        (search_block + COMPLETE_TRACE, ["code appears before <cognitive_trace>"]),
        (CODE_FENCE, ["missing <cognitive_trace> block"]),
        (
            edited("</cognitive_trace>", "", COMPLETE_REPLY),
            ["unclosed <cognitive_trace> block"],
        ),
    ]

    for reply, expected in replies_and_errors:
        result = check_reply(reply, curated_ids=CURATED)
        assert result == {
            "ok": False, "errors": expected, "warnings": [], "trace": None, "code_reply": reply,
        }


def test_gap_analysis():
    assert validated(edited(GAP, "")) == ["no gaps stated"]
    assert validated(edited(GAPS_SECTION, "")) == ["missing <gaps>", "no gaps stated"]
    assert validated(edited(ASSERTION, "")) == ["no test assertions"]
    none_gap = "    <gap>none: the test asserts every requirement</gap>\n"
    assert validated(edited(GAP, none_gap)) == []


def test_playbook_acknowledgment():
    assert validated(COMPLETE_TRACE, ["ctx-02672", "ctx-02673"]) == [
        "curated rule ctx-02673 not acknowledged"
    ]
    assert validated(COMPLETE_TRACE, []) == ["unknown rule ctx-02672"]
    blank_rule = edited(RULE, '    <rule id="ctx-02672">   </rule>\n')
    assert validated(blank_rule) == ["empty <rule>"]
    assert validated(edited(RULE, ""), []) == []


def test_shape_mapping():
    second_input = '    <input name="bullets">another input</input>\n'
    assert validated(edited(RETURNS, "")) == ["no return shape"]
    assert validated(edited(EDGE_CASE, "")) == ["no edge cases"]
    assert validated(edited(INPUT, INPUT + second_input)) == ["duplicate input name bullets"]
    unnamed = edited(INPUT, "    <input>list of bullet dicts</input>\n")
    assert validated(unnamed) == ["<input> without name"]


def test_module_names_its_tag_and_code_markers():
    assert TRACE_TAG == "cognitive_trace"
    assert CODE_MARKERS == ("```", "<<<<<<< SEARCH")


def test_split_reply_separates_the_trace_from_the_code():
    assert split_reply(COMPLETE_REPLY) == {
        "trace": COMPLETE_TRACE,
        "code_reply": f"Plan:\n\n{CODE_FENCE}",
        "errors": [],
    }


def test_a_second_trace_block_is_refused():
    reply = COMPLETE_REPLY + COMPLETE_TRACE

    assert split_reply(reply) == {
        "trace": None,
        "code_reply": reply,
        "errors": ["more than one <cognitive_trace> block"],
    }


def test_parsing_a_complete_trace_returns_every_field():
    assert parse_trace(COMPLETE_TRACE) == COMPLETE_PARSE


def test_markup_declarations_are_refused_before_parsing():
    trace = edited("<cognitive_trace>\n", "<cognitive_trace>\n<!DOCTYPE t [<!ENTITY x 'boom'>]>\n")
    refused = {
        "spec_requirements": [],
        "test_assertions": [],
        "gaps": [],
        "playbook_rules": {},
        "inputs": {},
        "returns": None,
        "edge_cases": [],
        "callers": {},
        "requirement_rules": [],
        "errors": ["trace must not contain '<!'"],
    }

    assert parse_trace(trace) == refused
    result = check_reply(edited(COMPLETE_TRACE, trace, COMPLETE_REPLY), curated_ids=CURATED)
    assert result["ok"] is False
    assert result["errors"] == ["trace must not contain '<!'"]


def test_malformed_xml_is_reported_not_raised():
    trace = edited("  </gaps>\n", "")

    parsed = parse_trace(trace)
    checked = check_reply(edited(COMPLETE_TRACE, trace, COMPLETE_REPLY), curated_ids=CURATED)

    assert len(parsed["errors"]) == 1
    assert parsed["errors"][0].startswith("malformed trace: ")
    assert checked["ok"] is False
    assert checked["errors"] == parsed["errors"]


def test_structural_errors_are_reported_in_document_order():
    trace = edited(
        GAPS_SECTION,
        GAPS_SECTION + "  <notes>additional note</notes>\n" + GAPS_SECTION,
    )
    trace = edited(RULES_SECTION + SHAPES_SECTION, SHAPES_SECTION + RULES_SECTION, trace)

    assert parse_trace(trace)["errors"] == [
        "unexpected element <notes>",
        "duplicate <gaps>",
        "<playbook_rules> out of order",
    ]


def test_missing_sections_are_reported_after_the_documents_errors():
    trace = edited(SPEC_SECTION, "")
    trace = edited(SHAPES_SECTION, "", trace)
    trace = edited(GAPS_SECTION, GAPS_SECTION + "  <notes>additional note</notes>\n", trace)

    assert parse_trace(trace)["errors"] == [
        "unexpected element <notes>",
        "missing <spec_requirements>",
        "missing <shapes>",
    ]


def test_empty_items_and_broken_rules_are_errors_and_are_not_kept():
    trace = edited(REQUIREMENT, REQUIREMENT + "    <requirement>   </requirement>\n")
    trace = edited(
        RULE,
        RULE + '    <rule>another rule</rule>\n    <rule id="ctx-02672">duplicate rule</rule>\n',
        trace,
    )

    parsed = parse_trace(trace)

    assert parsed["errors"] == [
        "empty <requirement>",
        "<rule> without id",
        "duplicate rule id ctx-02672",
    ]
    assert parsed["spec_requirements"] == ["served is capped at max_chars"]
    assert parsed["playbook_rules"] == {"ctx-02672": "do not move existing helpers"}


def test_check_reply_rejects_an_incomplete_trace():
    trace = edited(EDGE_CASE, "", edited(REQUIREMENT, ""))

    result = check_reply(edited(COMPLETE_TRACE, trace, COMPLETE_REPLY), curated_ids=CURATED)

    assert result["ok"] is False
    assert result["errors"] == ["no spec requirements", "no edge cases"]
    assert result["trace"] == parse_trace(trace)


def test_validation_errors_follow_the_documented_order():
    trace = (
        "<cognitive_trace>\n"
        "  <spec_requirements></spec_requirements>\n"
        "  <test_assertions></test_assertions>\n"
        "  <gaps></gaps>\n"
        '  <playbook_rules><rule id="ctx-9">about tests</rule></playbook_rules>\n'
        "  <shapes></shapes>\n"
        "</cognitive_trace>"
    )

    assert validated(trace, ["ctx-1"]) == [
        "no spec requirements",
        "no test assertions",
        "no gaps stated",
        "curated rule ctx-1 not acknowledged",
        "unknown rule ctx-9",
        "no return shape",
        "no edge cases",
    ]


def test_the_curated_ids_must_always_be_given():
    parsed = parse_trace(COMPLETE_TRACE)

    with pytest.raises(TypeError):
        validate_trace(parsed)
    with pytest.raises(TypeError):
        check_reply(COMPLETE_REPLY)
    with pytest.raises(TypeError):
        validate_trace(parsed, CURATED)
    with pytest.raises(TypeError):
        check_reply(COMPLETE_REPLY, CURATED)


# --- Hand-written: the generic rules the scenarios give one example of ---


@pytest.mark.parametrize(
    "section", [SPEC_SECTION, TESTS_SECTION, GAPS_SECTION, RULES_SECTION, SHAPES_SECTION]
)
def test_every_section_is_checked_for_duplicates(section):
    tag = section.split(">")[0].strip(" <")

    assert parse_trace(edited(section, section + section))["errors"] == [f"duplicate <{tag}>"]


@pytest.mark.parametrize(
    "section", [SPEC_SECTION, TESTS_SECTION, GAPS_SECTION, RULES_SECTION, SHAPES_SECTION]
)
def test_every_section_is_checked_for_absence(section):
    tag = section.split(">")[0].strip(" <")

    assert parse_trace(edited(section, ""))["errors"] == [f"missing <{tag}>"]


def test_out_of_order_compares_against_the_latest_section_seen():
    trace = edited(SPEC_SECTION, "")
    trace = edited(SHAPES_SECTION, SHAPES_SECTION + SPEC_SECTION, trace)
    trace = edited(TESTS_SECTION + GAPS_SECTION, GAPS_SECTION + TESTS_SECTION, trace)

    assert parse_trace(trace)["errors"] == [
        "<test_assertions> out of order",
        "<spec_requirements> out of order",
    ]


@pytest.mark.parametrize(
    "item",
    [
        "    <assertion> </assertion>\n",
        "    <gap> </gap>\n",
        "    <edge_case> </edge_case>\n",
        '    <input name="limit"> </input>\n',
    ],
)
def test_every_blank_item_is_an_error(item):
    anchor = {"assertion": ASSERTION, "gap": GAP, "edge_case": EDGE_CASE, "input": INPUT}
    tag = item.split()[0].strip("<>")

    parsed = parse_trace(edited(anchor[tag], anchor[tag] + item))

    assert parsed["errors"] == [f"empty <{tag}>"]
    assert parsed["test_assertions"] == COMPLETE_PARSE["test_assertions"]
    assert parsed["gaps"] == COMPLETE_PARSE["gaps"]
    assert parsed["edge_cases"] == COMPLETE_PARSE["edge_cases"]


def test_a_blank_returns_is_an_error_and_no_return_shape():
    trace = edited(RETURNS, "    <returns> </returns>\n")

    assert validated(trace) == ["empty <returns>", "no return shape"]


def test_a_second_returns_is_a_duplicate_and_the_first_is_kept():
    trace = edited(RETURNS, RETURNS + "    <returns>a list</returns>\n")

    parsed = parse_trace(trace)

    assert parsed["errors"] == ["duplicate <returns>"]
    assert parsed["returns"] == "{served, overflow}"


def test_the_first_of_a_duplicate_input_is_kept():
    trace = edited(INPUT, INPUT + '    <input name="bullets">another input</input>\n')

    assert parse_trace(trace)["inputs"] == {"bullets": "list of bullet dicts"}


def test_a_blank_id_or_name_counts_as_missing():
    trace = edited(RULE, RULE + '    <rule id=" ">a rule</rule>\n')
    trace = edited(INPUT, INPUT + '    <input name="">a value</input>\n', trace)

    parsed = parse_trace(trace)

    assert parsed["errors"] == ["<rule> without id", "<input> without name"]
    assert parsed["playbook_rules"] == COMPLETE_PARSE["playbook_rules"]
    assert parsed["inputs"] == COMPLETE_PARSE["inputs"]


def test_an_element_out_of_place_inside_a_section_is_unexpected():
    trace = edited(GAP, GAP + "    <assertion>misplaced</assertion>\n")
    trace = edited(EDGE_CASE, "    <edge_case>an <b>empty</b> list</edge_case>\n", trace)

    parsed = parse_trace(trace)

    assert parsed["errors"] == ["unexpected element <assertion>", "unexpected element <b>"]
    assert parsed["test_assertions"] == COMPLETE_PARSE["test_assertions"]


def test_split_errors_follow_the_documented_order():
    # Code before an unclosed trace: "unclosed" is listed first, so it wins.
    reply = edited("</cognitive_trace>", "", f"{CODE_FENCE}{COMPLETE_TRACE}")
    assert split_reply(reply)["errors"] == ["unclosed <cognitive_trace> block"]

    # Code before two traces: "more than one" is listed first.
    reply = f"{CODE_FENCE}{COMPLETE_TRACE}{COMPLETE_TRACE}"
    assert split_reply(reply)["errors"] == ["more than one <cognitive_trace> block"]


def test_check_reply_refuses_two_trace_blocks():
    reply = COMPLETE_REPLY + COMPLETE_TRACE

    assert check_reply(reply, curated_ids=CURATED) == {
        "ok": False,
        "errors": ["more than one <cognitive_trace> block"],
        "warnings": [],
        "trace": None,
        "code_reply": reply,
    }


def test_check_reply_reports_parse_and_completeness_errors_together():
    trace = edited(REQUIREMENT, "", edited(GAPS_SECTION, GAPS_SECTION + GAPS_SECTION))

    result = check_reply(edited(COMPLETE_TRACE, trace, COMPLETE_REPLY), curated_ids=CURATED)

    assert result["errors"] == ["duplicate <gaps>", "no spec requirements"]


def test_validate_trace_reports_only_the_error_of_an_unparsed_trace():
    parsed = parse_trace(edited("  </gaps>\n", ""))

    assert validate_trace(parsed, curated_ids=CURATED) == parsed["errors"]


@pytest.mark.parametrize("reply", ["", "<cognitive_trace>", "<cognitive_trace></cognitive_trace>"])
def test_check_reply_never_raises_on_a_str(reply):
    result = check_reply(reply, curated_ids=CURATED)

    assert result["ok"] is False
    assert result["errors"]


def test_parse_trace_reads_callers_after_shapes_and_allows_callers_to_be_absent():
    trace_with_callers = COMPLETE_TRACE.replace("</cognitive_trace>", CALLERS + "</cognitive_trace>")

    parsed_with_callers = parse_trace(trace_with_callers)
    parsed_without_callers = parse_trace(COMPLETE_TRACE)

    assert parsed_with_callers["callers"] == {
        "acezero/cli/factory.py": "calls neighbourhood(graph, target); its signature is unchanged"
    }
    assert parsed_with_callers["errors"] == []
    assert parsed_without_callers["callers"] == {}
    assert parsed_without_callers["errors"] == []


def test_callers_before_shapes_reports_shapes_out_of_order():
    trace = COMPLETE_TRACE.replace(SHAPES_SECTION, CALLERS + SHAPES_SECTION)

    assert parse_trace(trace)["errors"] == ["<shapes> out of order"]


def test_parse_callers_reports_broken_items_and_keeps_first_module_value():
    callers = (
        "  <callers>\n"
        "    <caller>no module</caller>\n"
        '    <caller module="src/a.py">x</caller>\n'
        '    <caller module="src/a.py">y</caller>\n'
        '    <caller module="src/b.py"></caller>\n'
        "  </callers>\n"
    )
    trace = COMPLETE_TRACE.replace("</cognitive_trace>", callers + "</cognitive_trace>")

    parsed = parse_trace(trace)

    assert parsed["errors"] == [
        "<caller> without module",
        "duplicate caller module src/a.py",
        "empty <caller>",
    ]
    assert parsed["callers"] == {"src/a.py": "x", "src/b.py": ""}


def test_validate_trace_checks_acknowledged_callers():
    parsed = parse_trace(COMPLETE_TRACE.replace("</cognitive_trace>", CALLERS + "</cognitive_trace>"))

    assert validate_trace(
        parsed,
        curated_ids=["ctx-02672"],
        callers=["src/api.py", "acezero/cli/factory.py", "src/jobs.py"],
    ) == ["caller src/api.py not acknowledged", "caller src/jobs.py not acknowledged"]
    assert validate_trace(parsed, curated_ids=["ctx-02672"], callers=[]) == [
        "unknown caller acezero/cli/factory.py"
    ]


def test_caller_validation_errors_follow_all_other_errors():
    trace = (
        "<cognitive_trace>\n"
        "  <spec_requirements></spec_requirements>\n"
        "  <test_assertions></test_assertions>\n"
        "  <gaps></gaps>\n"
        "  <playbook_rules></playbook_rules>\n"
        "  <shapes></shapes>\n"
        "  <callers><caller module=\"src/x.py\">kept</caller></callers>\n"
        "</cognitive_trace>"
    )

    assert validate_trace(
        parse_trace(trace),
        curated_ids=["ctx-1"],
        callers=["src/y.py"],
    ) == [
        "no spec requirements",
        "no test assertions",
        "no gaps stated",
        "curated rule ctx-1 not acknowledged",
        "no return shape",
        "no edge cases",
        "caller src/y.py not acknowledged",
        "unknown caller src/x.py",
    ]


def test_check_reply_validates_callers_when_supplied():
    reply_with_callers = COMPLETE_REPLY.replace(
        "</cognitive_trace>", CALLERS + "</cognitive_trace>"
    )

    missing = check_reply(
        COMPLETE_REPLY,
        curated_ids=["ctx-02672"],
        callers=["acezero/cli/factory.py"],
    )
    assert missing["ok"] is False
    assert missing["errors"] == ["caller acezero/cli/factory.py not acknowledged"]

    acknowledged = check_reply(
        reply_with_callers,
        curated_ids=["ctx-02672"],
        callers=["acezero/cli/factory.py"],
    )
    assert acknowledged["ok"] is True
    assert acknowledged["errors"] == []
    assert acknowledged["trace"]["callers"] == {
        "acezero/cli/factory.py": "calls neighbourhood(graph, target); its signature is unchanged"
    }

    unchecked = check_reply(COMPLETE_REPLY, curated_ids=["ctx-02672"])
    assert unchecked["ok"] is True
    assert unchecked["errors"] == []


def test_curated_ids_none_does_not_skip_the_acknowledgment_check():
    with pytest.raises(TypeError):
        validate_trace(parse_trace(COMPLETE_TRACE), curated_ids=None)


def test_parse_gap_with_comparisons_and_ampersands_as_text():
    trace = edited(
        GAP,
        "    <gap>a < b && c <= 5, x<3, &lt; stays one character</gap>\n",
    )

    parsed = parse_trace(trace)

    assert parsed["errors"] == []
    assert parsed["gaps"] == ["a < b && c <= 5, x<3, < stays one character"]


def test_parse_edge_cases_with_unpaired_and_paired_unknown_tags():
    unpaired = parse_trace(edited(EDGE_CASE, "    <edge_case>returns List<int> for a<b</edge_case>\n"))
    paired = parse_trace(edited(EDGE_CASE, "    <edge_case>an <b>empty</b> list</edge_case>\n"))

    assert unpaired["errors"] == []
    assert unpaired["edge_cases"] == ["returns List<int> for a<b"]
    assert paired["errors"] == ["unexpected element <b>"]


def test_parse_trace_rejects_two_malformed_gap_closings():
    traces = [
        edited("  </gaps>\n", ""),
        edited("</gap>", "<gap>"),
    ]

    for trace in traces:
        errors = parse_trace(trace)["errors"]
        assert len(errors) == 1
        assert errors[0].startswith("malformed trace: ")


def test_missing_trace_code_fence_returns_empty_warnings():
    result = check_reply('```python\nprint("ok")\n```\n', curated_ids=["ctx-02672"])

    assert result["ok"] is False
    assert result["errors"] == ["missing <cognitive_trace> block"]
    assert result["warnings"] == []


def test_unacknowledged_curated_rules_are_warnings_and_the_reply_is_accepted():
    result = check_reply(COMPLETE_REPLY, curated_ids=["ctx-02672", "ctx-02673", "ctx-02674"])

    assert result["ok"] is True
    assert result["errors"] == []
    assert result["warnings"] == [
        "curated rule ctx-02673 not acknowledged",
        "curated rule ctx-02674 not acknowledged",
    ]
    assert check_reply(COMPLETE_REPLY, curated_ids=["ctx-02672"])["warnings"] == []


def test_an_unknown_rule_and_a_missing_section_still_reject_beside_the_warnings():
    reply = COMPLETE_REPLY.replace(EDGE_CASE, "")

    result = check_reply(reply, curated_ids=["ctx-02673"])

    assert result["ok"] is False
    assert result["errors"] == ["unknown rule ctx-02672", "no edge cases"]
    assert result["warnings"] == ["curated rule ctx-02673 not acknowledged"]

