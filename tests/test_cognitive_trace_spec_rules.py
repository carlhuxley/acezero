# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_parse_trace_collects_stripped_requirement_rule_ids_in_document_order():
    from acezero.utils.cognitive_trace import parse_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement rule="R4">a</requirement>
    <requirement>b</requirement>
    <requirement rule=" R2 ">c</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirements are recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    parsed = parse_trace(trace)

    assert parsed["requirement_rules"] == ["R4", "R2"]
    assert parsed["spec_requirements"] == ["a", "b", "c"]
    assert parsed["errors"] == []


def test_parse_trace_deduplicates_repeated_requirement_rule_ids():
    from acezero.utils.cognitive_trace import parse_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement rule="R4">a</requirement>
    <requirement rule="R4">b</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>Both requirements are recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    parsed = parse_trace(trace)

    assert parsed["requirement_rules"] == ["R4"]
    assert parsed["spec_requirements"] == ["a", "b"]


def test_parse_trace_without_requirement_rules_in_valid_and_malformed_traces():
    from acezero.utils.cognitive_trace import parse_trace

    valid_trace = """<cognitive_trace>
  <spec_requirements>
    <requirement>a</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirement is recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    parsed = parse_trace(valid_trace)
    assert parsed["requirement_rules"] == []

    malformed = parse_trace("not xml <")
    assert malformed["requirement_rules"] == []
    assert len(malformed["errors"]) == 1
    assert malformed["errors"][0].startswith("malformed trace: ")


def test_parse_trace_reports_blank_requirement_rule_and_keeps_its_text():
    from acezero.utils.cognitive_trace import parse_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement rule="  ">a</requirement>
    <requirement rule="R1">b</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirements are recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    parsed = parse_trace(trace)

    assert parsed["errors"] == ["<requirement> with empty rule"]
    assert parsed["requirement_rules"] == ["R1"]
    assert parsed["spec_requirements"] == ["a", "b"]


def test_validate_trace_requires_each_tagged_spec_rule():
    from acezero.utils.cognitive_trace import parse_trace, validate_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement rule="R4">The stated requirement.</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirement is recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    assert validate_trace(
        parse_trace(trace), curated_ids=[], spec_rule_ids=["R2", "R4", "R5"]
    ) == ["spec rule R2 not stated", "spec rule R5 not stated"]


def test_validate_trace_reports_unknown_spec_rules_in_requirement_order():
    from acezero.utils.cognitive_trace import parse_trace, validate_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement rule="R9">First requirement.</requirement>
    <requirement rule="R1">Second requirement.</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirements are recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    assert validate_trace(
        parse_trace(trace), curated_ids=[], spec_rule_ids=["R4"]
    ) == [
        "spec rule R4 not stated",
        "unknown spec rule R9",
        "unknown spec rule R1",
    ]


def test_validate_trace_orders_curated_spec_rule_and_missing_return_errors():
    from acezero.utils.cognitive_trace import parse_trace, validate_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement>The requirement is recorded.</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirement is tested.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    assert validate_trace(
        parse_trace(trace), curated_ids=["ctx-1"], spec_rule_ids=["R1"]
    ) == [
        "curated rule ctx-1 not acknowledged",
        "spec rule R1 not stated",
        "no return shape",
    ]


def test_validate_trace_accepts_valid_unruled_trace_without_spec_rule_ids():
    from acezero.utils.cognitive_trace import parse_trace, validate_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement>a</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirement is recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    errors = validate_trace(parse_trace(trace), curated_ids=[])

    assert isinstance(errors, list)
    assert errors == []


def test_validate_trace_rejects_named_spec_rule_when_no_rules_are_tagged():
    from acezero.utils.cognitive_trace import parse_trace, validate_trace

    trace = """<cognitive_trace>
  <spec_requirements>
    <requirement rule="R3">a</requirement>
  </spec_requirements>
  <test_assertions>
    <assertion>The requirement is recorded.</assertion>
  </test_assertions>
  <gaps>
    <gap>None.</gap>
  </gaps>
  <playbook_rules/>
  <shapes>
    <returns>success</returns>
      <edge_case>Ordinary input.</edge_case>
  </shapes>
</cognitive_trace>"""

    assert validate_trace(parse_trace(trace), curated_ids=[]) == ["unknown spec rule R3"]


def test_check_reply_passes_the_tagged_rules_through():
    """Hand-written (MANUAL_CODE_CHANGE): the scenario ACE's build failed
    at RED. A trace whose requirements name no rule fails for a tagged rule
    and passes with none."""
    from acezero.utils.cognitive_trace import check_reply

    trace = """<cognitive_trace>
  <spec_requirements><requirement>a</requirement></spec_requirements>
  <test_assertions><assertion>b</assertion></test_assertions>
  <gaps><gap>none: c</gap></gaps>
  <playbook_rules/>
  <shapes><returns>d</returns><edge_case>e</edge_case></shapes>
</cognitive_trace>"""
    reply = trace + "\n```python\nx = 1\n```\n"

    tagged = check_reply(reply, curated_ids=[], spec_rule_ids=["R3"])
    assert tagged["ok"] is False
    assert tagged["errors"] == ["spec rule R3 not stated"]
    assert check_reply(reply, curated_ids=[], spec_rule_ids=[])["ok"] is True
