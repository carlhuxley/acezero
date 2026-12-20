# Built via:
#   ace tdd --feature features/cognitive_trace.feature \
#           --impl acezero/utils/cognitive_trace.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Make GREEN state what it must satisfy before it writes code: a
# <cognitive_trace> block, checked by a parser, ahead of any code.
#
# Today (checked 2026-10-30): the three builds reviewed on 2026-10-30
# (cycle_routing, commit_delta, curated_rules) all passed every scenario
# while breaking rules their spec stated and their tests did not check:
# hard-coded or unlimited defaults in place of documented parameters, a
# missing section that silently dropped data, keys emitted only on some
# paths, fallbacks the spec ruled out, and code weakened to keep an outdated
# test passing. GREEN is asked to make the failing test pass, and it does
# exactly that. Nothing makes it compare the spec with the test first.
#
# Design: GREEN's reply must open with a <cognitive_trace> block that
#   - lists the spec's requirements for this scenario, what the failing
#     test actually asserts, and the gaps between the two (requirements the
#     test does not check, which the code must still meet);
#   - acknowledges, by id, every curated playbook rule GREEN was given, and
#     says how each one restricts this change;
#   - maps the inputs and the return shape, with edge cases.
# A reply that is missing the block, puts code before it, or has a malformed
# or incomplete block is rejected before its code is applied, and the
# errors go back to the model as the attempt's failure output. The parser
# checks structure and completeness only. Whether a stated gap is real is
# for review and the external judge, not this module.
#
# Trace format (element names are exact; whitespace between elements is
# ignored; text is trimmed):
#   <cognitive_trace>
#     <spec_requirements>
#       <requirement>...</requirement>        one or more
#     </spec_requirements>
#     <test_assertions>
#       <assertion>...</assertion>            one or more
#     </test_assertions>
#     <gaps>
#       <gap>...</gap>                        one or more; a gap reading
#     </gaps>                                 "none: <reason>" states there is none
#     <playbook_rules>
#       <rule id="ctx-02672">how it restricts this change</rule>
#     </playbook_rules>                       one <rule> per curated id given;
#                                             empty only when none were given
#     <shapes>
#       <input name="bullets">...</input>     zero or more
#       <returns>...</returns>                exactly one
#       <edge_case>...</edge_case>            one or more
#     </shapes>
#   </cognitive_trace>
# The five sections appear exactly once each, in this order. Any other
# element is an error.
#
# 1. Pure functions (acezero/utils/cognitive_trace.py, stdlib only)
#    TRACE_TAG = "cognitive_trace"
#    CODE_MARKERS = ("```", "<<<<<<< SEARCH")
#      The starts of a code fence and of a diff-editing SEARCH/REPLACE block
#      (acezero/utils/patcher.py): the two ways GREEN replies carry code.
#    split_reply(reply) -> dict
#      {"trace": str or None, "code_reply": str, "errors": [str, ...]}.
#      "trace" is the text from <cognitive_trace> through
#      </cognitive_trace> inclusive; "code_reply" is reply with that span
#      removed, otherwise unchanged, so today's fence and SEARCH/REPLACE
#      parsing reads it as before. Errors, each with "trace" None:
#        "missing <cognitive_trace> block"         no opening tag
#        "unclosed <cognitive_trace> block"        opening tag, no closing tag
#        "more than one <cognitive_trace> block"   a second opening tag
#        "code appears before <cognitive_trace>"   a CODE_MARKERS entry
#                                                  starts before the opening tag
#      Only the first applicable error is reported, in the order listed. The
#      reply may have prose before the trace; only code before it is an
#      error.
#    parse_trace(trace) -> dict
#      {"spec_requirements": [str], "test_assertions": [str], "gaps": [str],
#       "playbook_rules": {id: str}, "inputs": {name: str},
#       "returns": str or None, "edge_cases": [str], "errors": [str]}
#      Every key is always present; lists and dicts are empty and returns is
#      None when the block lacks them. A trace containing "<!" (a DTD,
#      entity declaration, comment or CDATA) is refused before parsing:
#      errors is ["trace must not contain '<!'"]. Otherwise it is parsed with
#      xml.etree.ElementTree, and a parse error gives one error starting
#      "malformed trace: " followed by the parser's message (the model must
#      write &lt; for a literal "<"). Structural errors, in document order:
#      "unexpected element <x>", "duplicate <section>",
#      "<section> out of order", "duplicate <returns>", "empty <requirement>"
#      (and likewise for every element whose text is blank), "<rule> without
#      id", "duplicate rule id <id>", "<input> without name",
#      "duplicate input name <name>"; then "missing <section>" for each
#      absent section, in the format's order. A section is out of order when
#      it follows a section that comes later in the format (walking the
#      document, compare against the latest section seen so far). A <rule>
#      without an id, a duplicate rule id and an <input> without a name are
#      left out of playbook_rules and inputs (the first of a duplicate is
#      kept).
#    validate_trace(parsed, *, curated_ids) -> list[str]
#      parsed's own errors, then the completeness rules, in this order:
#        "no spec requirements", "no test assertions", "no gaps stated",
#        "curated rule <id> not acknowledged" (one per missing id, in
#        curated_ids order), "unknown rule <id>" (one per acknowledged id not
#        in curated_ids, in document order), "no return shape",
#        "no edge cases".
#      [] means the trace is accepted. curated_ids is the list of curated
#      rule ids GREEN was given (acezero/utils/curated_rules.py), [] when none.
#      It is keyword-only and required, here and in check_reply: there is
#      no default that skips the acknowledgment check.
#    check_reply(reply, *, curated_ids) -> dict
#      {"ok": bool, "errors": [str], "trace": dict or None, "code_reply": str}
#      split_reply, then parse_trace and validate_trace when a trace was
#      found: errors is split_reply's errors, or else validate_trace's (which
#      begin with parse_trace's). ok is True exactly when errors is [].
#      "trace" is parse_trace's result, or None when split_reply found no
#      usable block; "code_reply" is split_reply's. It never re-implements
#      their checks, and never raises on any str reply.
#
# Hand-written after the build (glue). WorkerAgent and PythonLanguagePod
# import the audit store and podman runner, which ACE's sandbox lacks.
#   - WorkerAgent GREEN prompts (_impl_prompt, _patch_prompt,
#     _multi_file_patch_prompt): the trace format above, the curated ids
#     served this attempt, and the instruction to implement every gap.
#   - PythonLanguagePod.run_green: check_reply on the raw reply before fence
#     extraction or patch parsing, with curated_ids = the served ids that are
#     curated. When not ok, nothing is applied or pulsed; the attempt fails
#     with error "TRACE_INVALID: " + "; ".join(errors), and TDDCycleRunner
#     feeds that back like any other GREEN failure. A trace rejection counts
#     as an attempt.
#   - The accepted trace text goes on the IMPLEMENTATION_GENERATED payload
#     as "cognitive_trace", so the commit_delta package and the external judge can
#     compare what GREEN said it would do with what it did.
#   - .ace/config.yaml cognitive_trace: true turns this on; false (the
#     default) keeps today's prompts and parsing exactly.
#   - Tests for this glue: tests/test_cognitive_trace_wiring.py, by hand.
#
# 2. Rules shown with their ids (added 2026-11-02, hand-written)
#    Real failure: the trace asks GREEN to acknowledge curated rules by id,
#    but the GREEN prompts listed the playbook guidance as "- <content>"
#    with no ids, so GREEN could only guess which rule each id named. Over
#    525 acknowledgements (31 Oct - 2 Nov, all
#    openrouter/openai/gpt-6-luna-pro), at least one restated another
#    rule's text (ctx-02674's <rule> gave the old ctx-02672's "do not
#    relocate existing functions"), and builds kept breaking rules they had
#    acknowledged: parameters renamed despite ctx-02889 in two builds, and
#    locals renamed despite ctx-02874 in a third.
#    - WorkerAgent._get_bullets records last_bullet_ids, the ids of the
#      bullets it returns in the same order, on the CGR3 path and the dump
#      path alike.
#    - The three GREEN prompts (_impl_prompt, _patch_prompt,
#      _multi_file_patch_prompt) render guidance through _guidance: each
#      rule as "- [<id>] <content>" when the ids line up with the bullets,
#      else "- <content>" as before.
#    - check_reply is unchanged: a <rule> still says how the rule restricts
#      this change, so its wording is not compared with the rule's.
#    - Tests: tests/test_worker_agent_guidance_ids.py.
#
# 3. Callers (added 2026-11-03)
#    Today: since an earlier commit, TDDRunHandle.collaborator_context appends
#    "Modules that import <target> (their uses must keep working):", the
#    target's 1-degree callers from a live dependency_graph scan, to RED's
#    and GREEN's prompts (dependency_context). Nothing makes GREEN engage
#    with it: no trace section names the callers, so a signature change a
#    listed caller depends on is accepted. REFACTOR, the phase that reshapes
#    code, never gets the block. And PythonLanguagePod._guard_tests
#    guards only test files that import the target itself, never the
#    callers' tests: of the test files importing a 1-degree caller, it
#    leaves out 15 of 16 for acezero/utils/red_guard.py, 9 of 9 for
#    dependency_graph.py, 27 of 27 for lint_feedback.py, 21 of 22 for
#    cognitive_trace.py and 19 of 24 for worker_agent.py.
#
#    Trace format, amending part 1: an optional sixth section, last:
#      <callers>
#        <caller module="acezero/cli/factory.py">what it calls in the target,
#          and how this change keeps it working</caller>
#      </callers>                             one <caller> per caller given
#
#    [R1] parse_trace accepts <callers> as the section after <shapes>, each
#         <caller module="..."> item kept under its module, and its result
#         always has "callers": {module: text}, {} when the section is
#         absent or the trace is refused or malformed.
#    [R2] <callers> is optional: no "missing <callers>" error when it is
#         absent.
#    [R3] It is ordered like the other sections: a section after <callers>
#         is out of order ("<shapes> out of order").
#    [R4] Its items follow <rule>'s rules, with module for id: "<caller>
#         without module" (not kept), "duplicate caller module <module>"
#         (the first is kept), and "empty <caller>" (kept, with "").
#    [R5] validate_trace(parsed, *, curated_ids, callers=()) adds, after
#         every error it gives today, "caller <module> not acknowledged" for
#         each module in callers that the trace lacks, in callers' order.
#    [R6] It then adds "unknown caller <module>" for each module the trace
#         acknowledges that callers lacks, in document order.
#    [R7] check_reply(reply, *, curated_ids, callers=()) passes callers to
#         validate_trace.
#    [R8] callers defaults to (), so every call that does not give it
#         checks exactly as today.
#
#    Before the build, by hand with this spec: tests/test_cognitive_trace.py's
#    COMPLETE_PARSE and its refused dict gain "callers": {} (R1 changes
#    parse_trace's exact result; RED may not edit existing tests).
#
#    Hand-written after the build (glue):
#    - PodSpec.caller_modules (list[str], repo-relative paths, default []).
#      collaborator_context records the callers it actually rendered (the
#      block is cut first when the budget is full, and GREEN cannot
#      acknowledge a caller it was not shown); build_from_feature passes
#      them through runner.run to every cycle's PodSpec, beside
#      dependency_context.
#    - The GREEN prompts (_impl_prompt, _patch_prompt,
#      _multi_file_patch_prompt) add the <callers> section to the trace
#      format, listing spec.caller_modules, when there are any; run_green
#      calls check_reply(..., callers=spec.caller_modules).
#    - REFACTOR's prompts (_refactor_prompt, _refactor_patch_prompt) include
#      spec.dependency_context, as RED's and GREEN's do. REFACTOR still
#      writes no trace.
#    - _guard_candidates also takes the test files that import a 1-degree
#      caller of a target (neighbourhood(scan(src), target, max_depth=1),
#      every caller, not only the rendered ones); the baseline check still
#      drops any that cannot pass in the sandbox before the build.
#    - Tests: tests/test_caller_context_wiring.py, by hand.
#
# 4. A trace judged on what it says, not its XML (added 2026-12-20, #38)
#    Real failure: with cognitive_trace on, openrouter/mistralai/
#    ministral-8b-2512 failed every GREEN attempt on TRACE_INVALID, so none
#    reached the patch or the tests (#38: 9 of 9 attempts, rebuilding
#    patcher_scoped_reindent; ace interview's trace-format-1: 0 of 3 runs).
#    Six of its replies, captured 2026-12-20, failed for two reasons:
#    - Prose the parser takes for markup. "<edge_case>value < low: returns
#      low.</edge_case>" is not well-formed XML, so the whole trace was
#      "malformed trace: not well-formed (invalid token)", though every
#      section was there. GREEN's prompt asks for &lt;, and small models
#      don't write it. "List<int>" fails the same way, as a mismatched tag.
#    - Curated rules left unacknowledged. GREEN is served up to 17 curated
#      playbook rules and must acknowledge each by id; ministral
#      acknowledged most and dropped 3 to 13. Once the XML parsed, that was
#      every remaining error: each spec section was present.
#    With both relaxed, in a trial patched outside the repo, ministral's
#    trace was accepted and its tests passed in 3 of 3 runs, with 7 to 9
#    rules still unacknowledged. A list of curated rule ids is a memory test
#    for a small model, nothing checks the code against it, and rejecting
#    working code for a short list costs a GREEN attempt. The spec side of
#    the trace (requirements, the scenario's [Rn] rules, assertions, gaps,
#    shapes, callers) stays as strict as before.
#
#    [R9]  parse_trace, after its "<!" refusal and before parsing, escapes
#          as text every "&" that does not begin an entity reference
#          ("&name;", "&#digits;" or "&#xhex;"), and every "<" not followed
#          by a letter, "_" or "/". So "value < low", "x<=5" and "a && b"
#          parse as the text they are, and "&lt;" still reads as "<".
#    [R10] It also escapes "<name" when name is not one of the trace's own
#          element names (cognitive_trace, the sections and their items)
#          and the trace has no "</name"; and "</name" for such a name when
#          the trace has no "<name". So "List<int>" is text, while an
#          unknown element with both tags ("<notes>...</notes>",
#          "an <b>empty</b> list") is still "unexpected element <x>". The
#          trace's own element names are never escaped: a missing or
#          mismatched tag of the format is still "malformed trace: ".
#    [R11] check_reply's result gains "warnings": validate_trace's "curated
#          rule <id> not acknowledged" entries, in their order, taken out
#          of errors. ok is True exactly when errors is [], so a trace whose
#          only problem is unacknowledged curated rules is accepted.
#          "unknown rule <id>" (an id GREEN was not given), the spec-rule
#          errors and the caller errors stay errors. warnings is [] when
#          split_reply finds no usable block. validate_trace is unchanged:
#          it still reports every problem.
#
#    Before the build, by hand with this spec: tests/test_cognitive_trace.py's
#    two exact check_reply results (two trace blocks, and the split errors)
#    gain "warnings": [] (R11 changes check_reply's exact result; RED may
#    not edit existing tests).
#
#    Hand-written after the build (glue):
#    - PythonLanguagePod._check_trace records an accepted trace's warnings
#      as the trace gate's detail ("; ".join(warnings)), so a build's gates
#      show which rules went unacknowledged.
#    - GREEN's prompt still asks for every curated rule, unchanged.
#    - ace interview's trace_format scores change: INTERVIEW_VERSION goes
#      to 3 (acezero/interview/runner.py), and the models routed with are
#      re-interviewed.
#    - Tests: tests/test_cognitive_trace_wiring.py, by hand; its test that a
#      missing acknowledgement fails the attempt becomes a test that it
#      passes with the warning as the gate's detail.
#
# Not here:
# - RED and REFACTOR replies. RED writes the test the trace is checked
#   against; REFACTOR must not change behaviour.
# - Judging whether the trace is true: a gap the model invents or misses
#   passes this parser. Its value is that the stated gaps are on record
#   next to the code.
# - Retrying only the trace. A rejected reply is a whole failed attempt.
# - Checking curated rules against the code. Part 4 stops requiring their
#   acknowledgement; whether the code obeys them is for review and LEARN.
#
# Testing strategy:
# - tests/test_cognitive_trace.py holds every scenario here and imports only
#   acezero.utils.cognitive_trace (stdlib). It must never import acezero.agents.*,
#   acezero.playbook.* or acezero.audit.*.
# - Replies are literal strings in the test. Build one complete valid trace
#   as a module-level constant and derive each failing case from it by one
#   edit, so each test fails for exactly the reason it names.
# - Assert exact error lists, not substrings or "any error".
# - Part 3: CALLERS is the module-level <callers> section holding
#   <caller module="acezero/cli/factory.py">calls neighbourhood(graph, target);
#   its signature is unchanged</caller>; "the complete trace with callers"
#   is COMPLETE_TRACE with CALLERS added after <shapes>.
#
# Import as:
#   from acezero.utils.cognitive_trace import (
#       CODE_MARKERS, TRACE_TAG, check_reply, parse_trace, split_reply,
#       validate_trace)

Feature: GREEN states its constraints before it writes code
  As ACE
  I want every GREEN reply to open with a checked cognitive trace
  So that the code is written against the spec's requirements, the test's gaps and the curated rules, not just the failing test

  Scenario: A complete trace is accepted and the code is passed on
    Given a reply of the prose "Plan:", then a trace with requirement "served is capped at max_chars", assertion "a 40-char budget serves a and overflows b and c", gap "max_chars defaults to 4000", rule ctx-02672 "do not move existing helpers", input bullets "list of bullet dicts", returns "{served, overflow}" and edge case "an empty list", then a python code fence
    When check_reply(reply, curated_ids=["ctx-02672"]) is called
    Then ok is True and errors is []
    And code_reply is the reply with the trace removed, still holding the prose and the code fence
    And trace has gaps ["max_chars defaults to 4000"], playbook_rules {"ctx-02672": "do not move existing helpers"}, inputs {"bullets": "list of bullet dicts"} and returns "{served, overflow}"

  Scenario: Trace precedence
    Given the complete reply above with its code fence moved before the trace
    And the complete reply above with a "<<<<<<< SEARCH" block before the trace
    And a reply holding only a code fence
    And the complete reply above with its closing </cognitive_trace> removed
    When check_reply is called on each with curated_ids ["ctx-02672"]
    Then ok is False for all four
    And their errors are ["code appears before <cognitive_trace>"], ["code appears before <cognitive_trace>"], ["missing <cognitive_trace> block"] and ["unclosed <cognitive_trace> block"]
    And trace is None for all four

  Scenario: Gap analysis
    Given the complete trace with its <gaps> section emptied
    And the complete trace with its <gaps> section removed
    And the complete trace with its <test_assertions> section emptied
    And the complete trace with its only gap replaced by "none: the test asserts every requirement"
    When validate_trace(parse_trace(trace), curated_ids=["ctx-02672"]) is called on each
    Then the first gives ["no gaps stated"]
    And the second gives ["missing <gaps>", "no gaps stated"]
    And the third gives ["no test assertions"]
    And the fourth gives []

  Scenario: Playbook acknowledgment
    Given the complete trace, which acknowledges only ctx-02672
    When validate_trace is called with curated_ids ["ctx-02672", "ctx-02673"]
    Then the result is ["curated rule ctx-02673 not acknowledged"]
    And with curated_ids [] the result is ["unknown rule ctx-02672"]
    And a trace whose <rule id="ctx-02672"> text is blank gives ["empty <rule>"] with curated_ids ["ctx-02672"]
    And a trace with an empty <playbook_rules> section gives [] with curated_ids []

  Scenario: Shape mapping
    Given the complete trace with its <returns> removed
    And the complete trace with its <edge_case> removed
    And the complete trace with a second <input name="bullets">
    And the complete trace whose <input> has no name
    When validate_trace(parse_trace(trace), curated_ids=["ctx-02672"]) is called on each
    Then the results are ["no return shape"], ["no edge cases"], ["duplicate input name bullets"] and ["<input> without name"]

  Scenario: The module names its tag and code markers
    Then TRACE_TAG is "cognitive_trace" and CODE_MARKERS is ("```", "<<<<<<< SEARCH")

  Scenario: Splitting a reply separates the trace from the code
    When split_reply is called on the complete reply
    Then trace is the exact text from <cognitive_trace> through </cognitive_trace>
    And code_reply is the reply with that text removed
    And errors is []

  Scenario: A second trace block is refused
    When split_reply is called on the complete reply with a second copy of its trace appended
    Then errors is ["more than one <cognitive_trace> block"] and trace is None

  Scenario: Parsing a complete trace returns every field
    When parse_trace is called on the complete trace
    Then the result is exactly {"spec_requirements": ["served is capped at max_chars"], "test_assertions": ["a 40-char budget serves a and overflows b and c"], "gaps": ["max_chars defaults to 4000"], "playbook_rules": {"ctx-02672": "do not move existing helpers"}, "inputs": {"bullets": "list of bullet dicts"}, "returns": "{served, overflow}", "edge_cases": ["an empty list"], "callers": {}, "errors": []}

  Scenario: Markup declarations are refused before parsing
    Given the complete trace with "<!DOCTYPE t [<!ENTITY x 'boom'>]>" inserted after its opening tag
    When parse_trace is called on it
    Then errors is ["trace must not contain '<!'"]
    And every other field is empty, with returns None
    And check_reply on the complete reply with that trace gives ok False and the same errors

  Scenario: Malformed XML is reported, not raised
    Given the complete trace with its </gaps> closing tag removed
    When parse_trace and check_reply(reply, curated_ids=["ctx-02672"]) are called on it
    Then neither raises
    And each reports exactly one error, starting "malformed trace: "

  Scenario: Structural errors are reported in document order
    Given the complete trace with a <notes> element after <gaps>, a second <gaps> section, and its <shapes> section moved before <playbook_rules>
    When parse_trace is called on it
    Then errors is ["unexpected element <notes>", "duplicate <gaps>", "<playbook_rules> out of order"]

  Scenario: Missing sections are reported after the document's errors
    Given the complete trace with its <spec_requirements> and <shapes> sections removed and a <notes> element added
    When parse_trace is called on it
    Then errors is ["unexpected element <notes>", "missing <spec_requirements>", "missing <shapes>"]

  Scenario: Empty items and broken rules are errors and are not kept
    Given the complete trace with an empty <requirement> added, a <rule> with no id, and a second <rule id="ctx-02672">
    When parse_trace is called on it
    Then errors is ["empty <requirement>", "<rule> without id", "duplicate rule id ctx-02672"]
    And playbook_rules is {"ctx-02672": "do not move existing helpers"}

  Scenario: check_reply rejects an incomplete trace
    Given the complete reply with its <requirement> and its <edge_case> removed
    When check_reply(reply, curated_ids=["ctx-02672"]) is called
    Then ok is False and errors is ["no spec requirements", "no edge cases"]
    And trace is parse_trace's result for that trace, not None

  Scenario: Validation errors follow the documented order
    Given a trace with every section present but empty except <playbook_rules>, which holds only <rule id="ctx-9">about tests</rule>
    When validate_trace(parse_trace(trace), curated_ids=["ctx-1"]) is called
    Then the result is ["no spec requirements", "no test assertions", "no gaps stated", "curated rule ctx-1 not acknowledged", "unknown rule ctx-9", "no return shape", "no edge cases"]

  Scenario: The curated ids must always be given
    When validate_trace is called with no curated_ids, and check_reply is called with no curated_ids
    Then each raises TypeError

  @rule-R1 @rule-R2
  Scenario: A callers section is parsed, and its absence is not an error
    When parse_trace is called on the complete trace with callers
    Then callers is {"acezero/cli/factory.py": "calls neighbourhood(graph, target); its signature is unchanged"} and errors is []
    And parse_trace on the complete trace gives callers {} and errors []

  @rule-R3
  Scenario: The callers section comes last
    Given the complete trace with CALLERS placed before <shapes> instead of after it
    When parse_trace is called on it
    Then errors is ["<shapes> out of order"]

  @rule-R4
  Scenario: Broken caller items are errors
    Given the complete trace with a <callers> section after <shapes> holding <caller>no module</caller>, <caller module="src/a.py">x</caller>, <caller module="src/a.py">y</caller> and <caller module="src/b.py"></caller>, in that order
    When parse_trace is called on it
    Then errors is ["<caller> without module", "duplicate caller module src/a.py", "empty <caller>"]
    And callers is {"src/a.py": "x", "src/b.py": ""}

  @rule-R5 @rule-R6
  Scenario: Every caller given must be acknowledged, and only those
    Given parsed is parse_trace of the complete trace with callers
    When validate_trace(parsed, curated_ids=["ctx-02672"], callers=["src/api.py", "acezero/cli/factory.py", "src/jobs.py"]) is called
    Then the result is ["caller src/api.py not acknowledged", "caller src/jobs.py not acknowledged"]
    And with callers=[] the result is ["unknown caller acezero/cli/factory.py"]

  @rule-R5 @rule-R6
  Scenario: Caller errors come after every other error
    Given a trace with every section present but empty except <callers>, which holds only <caller module="src/x.py">kept</caller>
    When validate_trace(parse_trace(trace), curated_ids=["ctx-1"], callers=["src/y.py"]) is called
    Then the result is ["no spec requirements", "no test assertions", "no gaps stated", "curated rule ctx-1 not acknowledged", "no return shape", "no edge cases", "caller src/y.py not acknowledged", "unknown caller src/x.py"]

  @rule-R7 @rule-R8
  Scenario: check_reply checks the callers it is given
    When check_reply(COMPLETE_REPLY, curated_ids=["ctx-02672"], callers=["acezero/cli/factory.py"]) is called
    Then ok is False and errors is ["caller acezero/cli/factory.py not acknowledged"]
    And the complete reply with CALLERS added after <shapes> gives ok True, errors [] and trace callers {"acezero/cli/factory.py": "calls neighbourhood(graph, target); its signature is unchanged"}
    And check_reply(COMPLETE_REPLY, curated_ids=["ctx-02672"]) with no callers gives ok True and errors []

  @rule-R9
  Scenario: Comparisons and ampersands in prose are text, not markup
    Given the complete trace with its gap replaced by "a < b && c <= 5, x<3, &lt; stays one character"
    When parse_trace is called on it
    Then errors is []
    And gaps is ["a < b && c <= 5, x<3, < stays one character"]

  @rule-R10
  Scenario: An unpaired unknown tag is text, a paired one is still an unexpected element
    Given the complete trace with its edge case replaced by "returns List<int> for a<b"
    And the complete trace with its edge case replaced by "an <b>empty</b> list"
    When parse_trace is called on each
    Then the first has errors [] and edge_cases ["returns List<int> for a<b"]
    And the second has errors ["unexpected element <b>"]

  @rule-R10
  Scenario: The trace's own tags are never escaped
    Given the complete trace with its </gaps> closing tag removed
    And the complete trace with "<gap>" written in place of its "</gap>"
    When parse_trace is called on each
    Then each reports exactly one error, starting "malformed trace: "

  @rule-R11
  Scenario: Unacknowledged curated rules are warnings, and the reply is accepted
    When check_reply is called on the complete reply with curated_ids ["ctx-02672", "ctx-02673", "ctx-02674"]
    Then ok is True and errors is []
    And warnings is ["curated rule ctx-02673 not acknowledged", "curated rule ctx-02674 not acknowledged"]
    And with curated_ids ["ctx-02672"] warnings is []

  @rule-R11
  Scenario: An unknown rule and a missing section still reject, beside the warnings
    Given the complete reply with its <edge_case> removed
    When check_reply(reply, curated_ids=["ctx-02673"]) is called
    Then ok is False
    And errors is ["unknown rule ctx-02672", "no edge cases"]
    And warnings is ["curated rule ctx-02673 not acknowledged"]

  @rule-R11
  Scenario: A reply without a usable trace has no warnings
    When check_reply is called on a reply that is only a python code fence, with curated_ids ["ctx-02672"]
    Then ok is False and errors is ["missing <cognitive_trace> block"]
    And warnings is []
