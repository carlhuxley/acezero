# Name and size the parts of a worker prompt, so
# ace watch can show what a model call was given while it runs.
#   ace tdd --feature features/prompt_sections.feature
#     --impl acezero/agents/prompt_sections.py
#     --test tests/test_prompt_sections.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-11-19 at an earlier commit): WorkerAgent's prompt builders
# (acezero/agents/worker_agent.py, _test_prompt to _refactor_patch_prompt)
# join their parts with "\n"; each part after the task text starts with a
# header line, listed in R2 with the strings quoted from the source
# (including lint_feedback.lint_prompt's "Lint findings (ruff)",
# iterative_module_build.dependency_context's "Already-built sibling
# modules" and _trace_instructions' "COGNITIVE TRACE").
#
# acezero/agents/prompt_sections.py (new). Standard library only, no
# acezero imports. Its public names are exactly SECTION_HEADERS and
# prompt_sections:
#   SECTION_HEADERS: tuple[tuple[str, str], ...]
#   def prompt_sections(prompt: str) -> list[dict[str, object]]
#
#   [R1] prompt_sections splits prompt into consecutive sections that
#        together are the whole prompt: "".join of the section texts
#        (not returned) == prompt, so the "chars" values sum to
#        len(prompt). Each section is {"name": str, "chars": int} with
#        exactly those keys, in prompt order. A section starts at the
#        beginning of a header line (R2) and runs to the beginning of the
#        next header line or the end of the prompt. Text before the first
#        header line is a section named "Task", left out when it is empty.
#        "" gives [].
#   [R2] A header line is a line (after removing any leading spaces) that
#        starts with one of these prefixes; the section's name is the
#        second string. SECTION_HEADERS is exactly this tuple, in this
#        order:
#          ("Existing module (", "Existing module"),
#          ("Existing file (", "Existing file"),
#          ("Outline of ", "Outline"),
#          ("Module context (AST signatures):", "Module context"),
#          ("Existing tests (already in the file):", "Existing tests"),
#          ("Current code:", "Current code"),
#          ("Acceptance criteria", "Acceptance criteria"),
#          ("Already-built sibling modules", "Sibling modules"),
#          ("Test file to satisfy:", "Test file"),
#          ("Test failure output:", "Test failure output"),
#          ("Patch failure output", "Patch failure output"),   (part 2, R5)
#          ("Lint findings (ruff)", "Lint findings"),
#          ("Playbook guidance:", "Playbook guidance"),
#          ("Reviewed test rules", "Reviewed test rules"),   (part 3, R6)
#          ("Assertion contract rules:", "Assertion contract rules"),
#          ("Your previous test was rejected", "Previous test rejected"),
#          ("Output ONLY", "Output format"),
#          ("COGNITIVE TRACE", "Cognitive trace")
#   [R3] Lines inside a fenced block do not start sections: a line whose
#        text (after removing leading spaces) starts with "```" opens a
#        block, and the next such line closes it; header-like lines
#        between them belong to the current section. An unclosed block
#        runs to the end of the prompt.
#   [R4] Two sections may share a name (a prompt with two "Existing file
#        (" blocks gives two "Existing file" sections); they are not
#        merged.
#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-12-17): the patch failure heading. Build with
# --scenario "A patch failure is its own section" and the command above,
# but with --test tests/test_prompt_sections_patch_failure.py: the table
# size test below lives in tests/test_prompt_sections.py, and a build
# can't start while its own test file fails nor pass while it expects 16.
# features/green_patch_failure_label.feature gives GREEN's patch
# prompts a new heading for a rejected patch, "Patch failure output (your
# SEARCH/REPLACE blocks were rejected, ...):". Without an entry here it
# would be counted as part of the "Test file" section before it.
#   [R5] SECTION_HEADERS gains ("Patch failure output", "Patch failure output")
#        right after ("Test failure output:", "Test failure output"), so it
#        has 17 pairs. Nothing else changes.
#        This changes part 1's table: R2's list and the scenario "The
#        header table is exact" now say 17 pairs, and its test,
#        tests/test_prompt_sections.py::test_header_registry_and_lint_and_current_code_section_sizes,
#        is updated by hand to match.
#
# Part 3 (spec 2026-12-17): the reviewed test rules heading. Build with
# --scenario "Reviewed test rules are their own section" and the command
# above, but with --test tests/test_prompt_sections_reviewed_rules.py, for
# the reason part 2 gives (the table size test now expects 17).
# features/red_curated_rules.feature gives RED's prompt a section of the
# rules a person approved, headed "Reviewed test rules (a person approved
# each one; follow every one):". Without an entry here it would be counted
# as part of the section before it.
#   [R6] SECTION_HEADERS gains ("Reviewed test rules", "Reviewed test rules")
#        right before ("Assertion contract rules:", "Assertion contract
#        rules"), so it has 18 pairs. Nothing else changes.
#        This changes part 1's table again: R2's list and the scenario "The
#        header table is exact" now say 18 pairs, and
#        tests/test_prompt_sections.py::test_header_registry_and_lint_and_current_code_section_sizes
#        is updated by hand to match.
#
# Part 4 (spec 2026-12-23): the spec rules heading. Build with
# --scenario "Spec rules are their own section" and the command above, but
# with --test tests/test_prompt_sections_spec_rules.py, for the reason part
# 2 gives. features/green_spec_rules.feature gives every GREEN prompt a
# section headed "Spec rules this scenario must meet (from the spec's
# header; ...):". Without an entry here it is counted as part of the
# section before it, so the event log could not show whether GREEN got the
# rules; a downstream report found that while tracing a bug in which it
# did not.
#   [R7] SECTION_HEADERS gains ("Spec rules this scenario must meet",
#        "Spec rules") right before ("Playbook guidance:", "Playbook
#        guidance"), so it has 19 pairs. Nothing else changes.
#        This changes part 1's table again: R2's list and the scenario "The
#        header table is exact" now say 19 pairs, and
#        tests/test_prompt_sections.py::test_header_registry_and_lint_and_current_code_section_sizes
#        is updated by hand to match.
#
# Not in scope: token counts (the caller estimates them from chars);
# calling it from WorkerAgent (features/worker_agent.feature R5).
#
# Testing strategy: tests/test_prompt_sections.py calls prompt_sections on
# prompts written in the test; no WorkerAgent, no LLM.

Feature: A worker prompt is split into named, sized sections
  As a user watching a build
  I want to see what each model call was given and how big each part was
  So that I can tell why a prompt is large or what feedback a retry carried

  @rule-R1 @rule-R2
  Scenario: A patch prompt is split at its headers
    Given prompt = "Modify the EXISTING module below.\nFeature: add\n\nExisting module (add.py):\n```python\ndef add(a, b):\n    return 0\n```\n\nTest file to satisfy:\n```python\ndef test_add():\n    assert add(1, 2) == 3\n```\n\nTest failure output:\nE assert 0 == 3\n\nPlaybook guidance:\n- [b-1] Keep it simple\n\nOutput ONLY one or more SEARCH/REPLACE blocks\nRules:\n- copy it"
    Then [s["name"] for s in prompt_sections(prompt)] == ["Task", "Existing module", "Test file", "Test failure output", "Playbook guidance", "Output format"]
    And the "Task" section's chars == len("Modify the EXISTING module below.\nFeature: add\n\n")
    And sum(s["chars"] for s in prompt_sections(prompt)) == len(prompt)
    And every section dict has exactly the keys "name" and "chars"

  @rule-R2
  Scenario: The header table is exact
    Then SECTION_HEADERS has 19 pairs, its first is ("Existing module (", "Existing module") and its last is ("COGNITIVE TRACE", "Cognitive trace")
    And prompt_sections("Lint findings (ruff) in the module; fix each one:\n- line 1: F401\n") == [{"name": "Lint findings", "chars": 65}]
    And prompt_sections("  Current code:\nx = 1\n") == [{"name": "Current code", "chars": 22}]

  @rule-R1 @rule-R3
  Scenario: Headers inside code blocks do not start sections
    Given prompt = "Write tests.\nCurrent code:\n```python\n# Test failure output: none\nOutput ONLY = 1\n```\nCOGNITIVE TRACE (required): begin"
    Then [s["name"] for s in prompt_sections(prompt)] == ["Task", "Current code", "Cognitive trace"]
    And the sections' chars sum to len(prompt)
    And prompt_sections("Current code:\n```python\nTest file to satisfy:\n") has the one section "Current code" (the block never closes)

  @rule-R1 @rule-R4
  Scenario: Edge cases
    Then prompt_sections("") == []
    And prompt_sections("Just a task.") == [{"name": "Task", "chars": 12}]
    And prompt_sections("Playbook guidance:\n- a\n") starts with the "Playbook guidance" section (no "Task" section)
    And prompt_sections("Existing file (a.py):\nx\nExisting file (b.py):\ny\n") == [{"name": "Existing file", "chars": 24}, {"name": "Existing file", "chars": 24}]

  @rule-R1
  Scenario: The module's public surface is exact
    Given acezero/agents/prompt_sections.py parsed with ast
    Then every import is from the standard library and none is from acezero
    And its top-level function, class and assigned names not starting with "_" are exactly {"SECTION_HEADERS", "prompt_sections"}
    And prompt_sections has exactly one parameter, prompt, positional, annotated str, with no default

  @rule-R5
  Scenario: A patch failure is its own section
    Given prompt = "Modify the EXISTING module below.\nFeature: add\n\nTest file to satisfy:\n```python\ndef test_add():\n    assert add(1, 2) == 3\n```\n\nPatch failure output (your SEARCH/REPLACE blocks were rejected, so nothing was changed and no test ran):\nPATCH_APPLY_FAILED: block 1/1: SEARCH text not found\n\nOutput ONLY one or more SEARCH/REPLACE blocks\n"
    Then [s["name"] for s in prompt_sections(prompt)] == ["Task", "Test file", "Patch failure output", "Output format"]
    And SECTION_HEADERS has ("Patch failure output", "Patch failure output") right after ("Test failure output:", "Test failure output")

  @rule-R6
  Scenario: Reviewed test rules are their own section
    Given prompt = "Add exactly ONE new pytest test for: Process an order\n\nReviewed test rules (a person approved each one; follow every one):\n- [ctx-2] Start every new test file with the two SPDX lines.\n\nAssertion contract rules:\n- Use tmp_path for files.\nOutput only valid Python code."
    Then [s["name"] for s in prompt_sections(prompt)] == ["Task", "Reviewed test rules", "Assertion contract rules"]
    And SECTION_HEADERS has ("Reviewed test rules", "Reviewed test rules") right before ("Assertion contract rules:", "Assertion contract rules")

  @rule-R7
  Scenario: Spec rules are their own section
    Given prompt = "Write the minimal implementation to make the failing tests pass.\nFeature: kinds\n\nSpec rules this scenario must meet (from the spec's header; the test gives one example of each, and the code must meet the rule, not just the example):\n[R6] Titles name a kind in the singular or plural.\n\nPlaybook guidance:\n- Keep it small.\n"
    Then [s["name"] for s in prompt_sections(prompt)] == ["Task", "Spec rules", "Playbook guidance"]
    And SECTION_HEADERS has ("Spec rules this scenario must meet", "Spec rules") right before ("Playbook guidance:", "Playbook guidance")
