# Built 2026-11-12: 9 of 9 (5, then 4 added after review caught what they
# missed; see the note under [R4]). The last rebuild ran (after part 2 of
# features/patcher_ambiguous_locations.feature, which gives this its
# outline() and "### IN:", and after features/call_trace.feature, which
# gives [R3] its mark_ran()):
#   ace tdd --feature features/worker_agent.feature \
#     --impl acezero/agents/worker_agent.py \
#     --scenario "Marking the outline keeps the rest of the prompt" \
#     --scenario "Each new rule is a line of its own" \
#     --scenario "Only the names that ran are marked" \
#     --scenario "A class whose own name ran is not marked" \
#     --model openrouter/openai/gpt-6-luna-pro
#
# A multi-file GREEN sees each Python file's outline and can name the def
# or class a SEARCH/REPLACE block edits.
#
# Today (checked 2026-11-11): WorkerAgent._multi_file_patch_prompt gives
# GREEN each --edit file's full text and nothing else
# (acezero/agents/worker_agent.py, "Existing file (<name>):"). For
# pre_build_check that was acezero/cli/main.py (1539 lines), the runner and
# the pod, with nothing saying what each part is. Its only advice on
# repeated code is "just enough surrounding context to make the match
# unambiguous", and both pre_build_check builds lost GREEN attempts to an
# ambiguous anchor in iterative_tdd_runner.py. The AST outline in
# acezero/utils/context_map.py reaches GREEN only on the single-file path
# (worker_agent.py, _context_map.nodes_relevant_to), and only when the
# failing tests are known.
#
# acezero/agents/worker_agent.py, WorkerAgent._multi_file_patch_prompt:
#   [R1] Right before each "Existing file (<name>):" block whose <name>
#        ends with ".py" and whose outline is not empty, the prompt has
#        "Outline of <name> (each def and class, with its lines):\n"
#        followed by outline(content) (acezero/utils/patcher.py). A file
#        with an empty outline (not Python, no def or class) gets none.
#   [R2] The "Rules:" list gains this line, after the "Keep each block
#        minimal" rule:
#        "- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from that file's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it."
#   [R3] generate_multi_file_patch takes a keyword ran_by_file: dict[str,
#        set[str]] | None = None and passes it to the prompt builder. When
#        it is given, the outline shown for a file is
#        mark_ran(outline(content), ran_by_file.get(name, set()))
#        (acezero/utils/call_trace.py) instead of outline(content).
#   [R4] When any outline in the prompt has "[ran by the failing test]",
#        the "Rules:" list gains this line, right after [R2]'s:
#        "- An outline line marked [ran by the failing test] is a def the failing test called before it failed, or a class holding one."
#        Otherwise it does not.
#   Nothing else in the prompt changes; existing tests in
#   tests/test_worker_agent.py keep passing. In particular, marks never
#   remove or reorder anything else: the prompt still starts with its
#   "Modify the EXISTING files below" instructions. Each new rule is a line
#   of its own, ending with a real newline; the prompt has no backslash
#   followed by "n". The outline is marked with exactly the names in
#   ran_by_file for that file, as mark_ran is given them: a def is not
#   marked because a def nested in it ran. (Added 2026-11-12: the first
#   build reused the prompt's list variable while marking, so a marked
#   prompt lost everything before the outline; ended both rules with a
#   literal backslash-n; and marked every enclosing def of a ran name.)
#
# Pass 2d of #128 (added 2026-11-19), a prompt_context event for each model
# call, after features/prompt_sections.feature is built:
#   ace tdd --feature features/worker_agent.feature
#     --impl acezero/agents/worker_agent.py
#     --test tests/test_worker_prompt_context.py
#     --scenario "Each model call reports its prompt's sections"
#     --scenario "Without a sink, or with one that raises, the call is unchanged"
#     --model openrouter/openai/gpt-6-luna-pro
#   [R5] WorkerAgent has a public attribute event_sink, None after
#        __init__ (set by the pod while a phase runs). Each of the six
#        methods that call the model (generate_test,
#        generate_implementation, generate_refactor,
#        generate_refactor_patch, generate_patch,
#        generate_multi_file_patch), after building its prompt and right
#        before self.llm_client.generate, calls self.event_sink(
#        "prompt_context", data) once when event_sink is not None, with
#        data exactly {"method": that method's name, "chars": len(prompt),
#        "approx_tokens": (len(prompt) + 3) // 4, "sections":
#        prompt_sections(prompt), "bullet_ids":
#        list(self.last_retrieved_bullet_ids), "curated_ids":
#        list(self.last_curated_ids)}, using
#        "from acezero.agents.prompt_sections import prompt_sections".
#        An exception from event_sink is caught and logged with
#        logger.warning; the model call goes on. The prompt sent, the
#        reply returned and every other attribute are as without a sink.
#
# #139 (added 2026-11-20): single-file GREEN and REFACTOR prompts get the
# outline and the scoping rules too.
#   ace tdd --feature features/worker_agent.feature
#     --impl acezero/agents/worker_agent.py
#     --test tests/test_worker_single_file_scoping.py
#     --scenario "A single-file GREEN sees the module's outline first"
#     --scenario "A single-file REFACTOR sees the module's outline first"
#     --scenario "A module with no def or class gets no outline"
#     --scenario "Single-file GREEN's rules tell it how to scope a block"
#     --scenario "Single-file REFACTOR's instructions tell it how to scope a block"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-11-20 at an earlier commit): apply_patch
# (acezero/utils/patcher.py), which the pod uses for single-file GREEN and
# REFACTOR, already honours '### IN: <name>' and '### ALL' on a block
# (checked: a block scoped to P.b changed only P.b; '### ALL' changed both
# matches). But WorkerAgent._patch_prompt and _refactor_patch_prompt show
# no outline and never mention either marker, so the model learns of them
# only from an ambiguous-match error, after a failed attempt (#139:
# pod_phase_events lost a GREEN to this twice on 2026-11-19).
#   [R6] _patch_prompt and _refactor_patch_prompt: right before
#        "\nExisting module (<name>):" (<name> is
#        spec.implementation_file.name), the prompt has
#        "\nOutline of <name> (each def and class, with its lines):\n"
#        followed by outline(<the module's text>) (from
#        acezero/utils/patcher.py, as _multi_file_patch_prompt uses it),
#        as its own entry in the prompt's parts. When outline() returns ""
#        (no def or class, or text that does not parse), there is no
#        "Outline of" text at all. No "[ran by the failing test]" marks on
#        this path.
#   [R7] _patch_prompt's "Rules:" list gains these two lines, in this
#        order, right after the rule that starts "- Keep each block
#        minimal" and right before "- Output multiple SEARCH/REPLACE blocks
#        for multiple separate edits.":
#        "- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it."
#        "- If every match of the SEARCH text should change the same way, put '### ALL' on the line before '<<<<<<< SEARCH' instead."
#        Each ends with a real newline.
#   [R8] _refactor_patch_prompt's last part, today one paragraph, becomes
#        three pieces: "The SEARCH text must match the module EXACTLY
#        (same whitespace) and only once. Keep each block minimal.", a
#        newline, R7's two lines each followed by a newline, then "If the
#        code needs no refactoring, output exactly NO_CHANGES and nothing
#        else." (the value of NO_REFACTOR_CHANGES), which still ends the
#        prompt.
#   [R9] Unchanged: _multi_file_patch_prompt (R1-R4) is exactly as today;
#        each prompt still starts with the same first line as today
#        ("Modify the EXISTING module below" / "Refactor the EXISTING
#        module below"); no prompt has a backslash followed by "n".
#
# Not in scope: the TypeScript and Go workers; showing what each part is
# *for* (ADR 012's module pages); a size threshold for the outline; how
# many patch failures an ambiguous match costs (the runner's budget).
#
# Testing strategy for R6-R9: tests/test_worker_single_file_scoping.py
# builds WorkerAgent(llm_client) with a MagicMock llm_client whose
# generate() returns {"content": ""}, and a PodSpec as the Background
# says. It calls generate_patch(spec, existing_code=<module>,
# error_output="", test_code="") or generate_refactor_patch(spec,
# current_code=<module>) and reads the prompt from
# llm_client.generate.call_args[0][0]. Strings are compared with in,
# index, startswith and endswith only.
#
# Testing strategy: WorkerAgent with a MagicMock llm_client whose
# generate() returns {"content": ""}; call generate_multi_file_patch(spec,
# existing_by_file=...) and read the prompt from
# llm_client.generate.call_args[0][0], as tests/test_worker_agent.py's
# _captured_prompt does. No playbook (playbook_manager=None).
#
# Import as:
#   from acezero.agents.worker_agent import WorkerAgent
#   from acezero.agents.language_pod import PodSpec

Feature: A multi-file GREEN sees each file's outline and can scope its edits
  As the model writing a multi-file GREEN patch
  I want each Python file's defs and classes listed with their lines, and a way to name one
  So that I can edit the right function in a file with repeated code instead of guessing an anchor

  Background:
    Given a WorkerAgent with a MagicMock llm_client and no playbook
    And a PodSpec with feature_requirement "Add a flag", test_file tmp_path/"test_runner.py", implementation_file tmp_path/"runner.py" and cycle_number 1

  @rule-R1
  Scenario: Each Python file's outline comes before its text
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def run_a(self):\n        return 1\n", "notes.md": "# Notes\n"}
    Then the prompt contains "Outline of runner.py (each def and class, with its lines):\nclass Runner  (lines 1-3)\n  def run_a  (lines 2-3)\n"
    And that outline comes before "Existing file (runner.py):" in the prompt
    And the prompt does not contain "Outline of notes.md"

  @rule-R1
  Scenario: A Python file with no def or class gets no outline
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    pass\n", "settings.py": "X = 1\n"}
    Then the prompt contains "Outline of runner.py"
    And the prompt does not contain "Outline of settings.py"
    And the prompt contains "Existing file (settings.py):"

  @rule-R2
  Scenario: The rules tell GREEN how to scope a block
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    pass\n"}
    Then the prompt contains "- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from that file's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it."
    And that line comes after "- Keep each block minimal" in the prompt

  @rule-R3
  Scenario: The defs the failing test ran are marked in the outline
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def run_a(self):\n        return 1\n    def run_b(self):\n        return 2\n"} and ran_by_file {"runner.py": {"Runner.run_b"}}
    Then the prompt contains "class Runner  (lines 1-5)  [ran by the failing test]\n  def run_a  (lines 2-3)\n  def run_b  (lines 4-5)  [ran by the failing test]\n"

  @rule-R4
  Scenario: The rules explain the mark only when something is marked
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def run_a(self):\n        return 1\n"} and ran_by_file {"runner.py": {"Runner.run_a"}}
    Then the prompt contains "- An outline line marked [ran by the failing test] is a def the failing test called before it failed, or a class holding one."
    And that line comes after "- If the lines you SEARCH for could appear in more than one def or class" in the prompt
    When it is called again with the same existing_by_file and no ran_by_file
    Then the prompt does not contain "[ran by the failing test]"

  @rule-R3
  Scenario: Marking the outline keeps the rest of the prompt
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def run_a(self):\n        return 1\n    def run_b(self):\n        return 2\n"} and ran_by_file {"runner.py": {"Runner.run_b"}}
    Then the prompt starts with "Modify the EXISTING files below"
    And the prompt contains "Existing file (runner.py):"
    And "Outline of runner.py" comes before "Existing file (runner.py):" in the prompt

  @rule-R2 @rule-R4
  Scenario: Each new rule is a line of its own
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def run_a(self):\n        return 1\n"} and ran_by_file {"runner.py": {"Runner.run_a"}}
    Then the prompt contains "on the line before '<<<<<<< SEARCH', with <name> from that file's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n- An outline line marked [ran by the failing test] is a def the failing test called before it failed, or a class holding one.\n- "
    And the prompt does not contain a backslash followed by "n"

  @rule-R3
  Scenario: Only the names that ran are marked
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def _helper(self):\n        def inner():\n            return 1\n        return inner()\n"} and ran_by_file {"runner.py": {"Runner._helper.inner"}}
    Then the prompt contains "class Runner  (lines 1-5)  [ran by the failing test]\n  def _helper  (lines 2-5)\n    def inner  (lines 3-4)  [ran by the failing test]\n"

  @rule-R3 @rule-R4
  Scenario: A class whose own name ran is not marked
    # Added 2026-11-12: a rebuild added its own class-marking pass on top of
    # mark_ran, which marked a class whose body alone ran (at import).
    When generate_multi_file_patch is called with existing_by_file {"runner.py": "class Runner:\n    def run_a(self):\n        return 1\n"} and ran_by_file {"runner.py": {"Runner"}}
    Then the prompt contains "Outline of runner.py (each def and class, with its lines):\nclass Runner  (lines 1-3)\n  def run_a  (lines 2-3)\n"
    And the prompt does not contain "[ran by the failing test]"

  @rule-R5
  Scenario: Each model call reports its prompt's sections
    Given a WorkerAgent with a MagicMock llm_client whose generate() returns {"content": "x = 1"}, and event_sink set to a function that appends (kind, data) to a list
    When generate_patch(spec, existing_code="def add(a, b):\n    return 0\n", error_output="E assert 0 == 3", test_code="def test_add():\n    assert add(1, 2) == 3\n") is called
    Then the list has exactly one entry, ("prompt_context", data), where prompt = llm_client.generate.call_args[0][0] and data == {"method": "generate_patch", "chars": len(prompt), "approx_tokens": (len(prompt) + 3) // 4, "sections": prompt_sections(prompt), "bullet_ids": [], "curated_ids": []}
    And [s["name"] for s in data["sections"]] contains "Existing module", "Test file" and "Test failure output" in that order
    And calling generate_test, generate_implementation, generate_refactor, generate_refactor_patch (current_code="x = 1\n") and generate_multi_file_patch (existing_by_file={"add.py": "x = 1\n"}) adds one entry each, with "method" equal to the method's name and "chars" equal to the length of the prompt that call sent

  @rule-R5
  Scenario: Without a sink, or with one that raises, the call is unchanged
    Given two WorkerAgents built the same way with MagicMock llm_clients returning {"content": "x = 1"}
    Then a new WorkerAgent has event_sink None
    When the first has event_sink None and the second has an event_sink that raises RuntimeError("sink down"), and generate_patch is called on each with the same arguments
    Then both return the same value and both llm_clients got the same prompt

  @rule-R6
  Scenario: A single-file GREEN sees the module's outline first
    When generate_patch(spec, existing_code="class Runner:\n    def run_a(self):\n        return 1\n", error_output="", test_code="") is called
    Then the prompt contains "\nOutline of runner.py (each def and class, with its lines):\nclass Runner  (lines 1-3)\n  def run_a  (lines 2-3)\n"
    And that outline comes before "\nExisting module (runner.py):" in the prompt
    And the prompt starts with "Modify the EXISTING module below"
    And the prompt does not contain "[ran by the failing test]"

  @rule-R6
  Scenario: A single-file REFACTOR sees the module's outline first
    When generate_refactor_patch(spec, current_code="class Runner:\n    def run_a(self):\n        return 1\n") is called
    Then the prompt contains "\nOutline of runner.py (each def and class, with its lines):\nclass Runner  (lines 1-3)\n  def run_a  (lines 2-3)\n"
    And that outline comes before "\nExisting module (runner.py):" in the prompt
    And the prompt starts with "Refactor the EXISTING module below"

  @rule-R6 @rule-R9
  Scenario: A module with no def or class gets no outline
    When generate_patch(spec, existing_code="X = 1\n", error_output="", test_code="") is called
    Then the prompt does not contain "Outline of"
    And the prompt contains "\nExisting module (runner.py):\n```python\nX = 1\n\n```"
    When generate_refactor_patch(spec, current_code="def broken(:\n") is called
    Then the prompt does not contain "Outline of"
    And the prompt contains "\nExisting module (runner.py):"

  @rule-R7 @rule-R9
  Scenario: Single-file GREEN's rules tell it how to scope a block
    When generate_patch(spec, existing_code="class Runner:\n    def run_a(self):\n        return 1\n", error_output="", test_code="") is called
    Then the prompt contains "(it must match exactly once).\n- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n- If every match of the SEARCH text should change the same way, put '### ALL' on the line before '<<<<<<< SEARCH' instead.\n- Output multiple SEARCH/REPLACE blocks for multiple separate edits."
    And the prompt does not contain a backslash followed by "n"
    When generate_multi_file_patch(spec, existing_by_file={"runner.py": "class Runner:\n    pass\n"}) is called
    Then that prompt contains "with <name> from that file's outline (e.g. Runner.run_b)" and does not contain "### ALL" or "from the module's outline"

  @rule-R8 @rule-R9
  Scenario: Single-file REFACTOR's instructions tell it how to scope a block
    When generate_refactor_patch(spec, current_code="class Runner:\n    def run_a(self):\n        return 1\n") is called
    Then the prompt ends with "The SEARCH text must match the module EXACTLY (same whitespace) and only once. Keep each block minimal.\n- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n- If every match of the SEARCH text should change the same way, put '### ALL' on the line before '<<<<<<< SEARCH' instead.\nIf the code needs no refactoring, output exactly NO_CHANGES and nothing else."
    And the prompt does not contain a backslash followed by "n"
