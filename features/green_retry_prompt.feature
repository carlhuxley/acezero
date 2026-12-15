# Build with:
#   ace tdd --feature features/green_retry_prompt.feature \
#           --impl acezero/agents/worker_agent.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Issue #26, part 1 of 2: GREEN retries can't see their previous attempt, so
# at temperature 0 they repeat it. This part teaches WorkerAgent's GREEN
# prompts to show earlier attempts; part 2
# (features/green_retry_attempts.feature) makes PythonLanguagePod record
# them and pass them in. Until part 2 is built nothing passes
# previous_attempts, so no prompt changes.
#
# Today (checked 2026-12-10), acezero/agents/worker_agent.py, WorkerAgent:
# - generate_patch(self, spec, *, existing_code, error_output="",
#   test_code="") builds its prompt with
#   _patch_prompt(spec, existing_code, error_output, test_code, bullets).
# - generate_implementation(self, spec, error_output="", module_context="",
#   failing_test_ids=None, test_code="", existing_code="") builds its prompt
#   with _impl_prompt(spec, error_output, module_context, bullets,
#   test_code, existing_code).
# - Both prompts are parts joined with "\n". Both add the failure as
#   parts.append(f"\nTest failure output:\n{error_output}") when
#   error_output is non-empty, right after the "\nTest file to satisfy:"
#   part. Nothing tells the model what the failed attempt changed: the
#   module shown is the version before it.
# - WorkerAgent calls the model at temperature 0.0, so an unchanged prompt
#   gets an unchanged answer.
#
# acezero/agents/worker_agent.py, WorkerAgent:
#   [R1] generate_patch and generate_implementation take a keyword argument
#        previous_attempts: list[str] | None = None, each a unified diff of
#        one failed attempt, oldest first, and hand it to the prompt they
#        build (_patch_prompt, _impl_prompt).
#   [R2] When previous_attempts is non-empty, the prompt gets one more part,
#        appended immediately before the "\nTest failure output:\n" part (at
#        the same place when error_output is empty). The part is these lines
#        joined with "\n":
#        - first, exactly: "\nYour earlier attempts in this cycle were NOT
#          applied -- the module above is the version before them, and
#          their + lines are not in it: base your change, and any SEARCH
#          text, on the module above. Each was rejected; do not repeat one
#          as it was:"
#          (Not "failed the tests": an attempt can pass its tests and fail
#          the security gate. The SEARCH warning stops a patch retry
#          copying SEARCH text from a diff whose lines were never applied.)
#        - then one entry per attempt, numbered n from 1:
#          an empty diff: f"Attempt {n}: changed nothing."
#          a diff equal to an earlier attempt's (m, the first such):
#          f"Attempt {n}: the same change as attempt {m}."
#          otherwise: f"Attempt {n}:\n```diff\n{diff.rstrip()}\n```"
#        - last, exactly: "The failure output below is from your most recent
#          attempt." It names no attempt number: the pod records only
#          attempts that reached the sandbox, so an attempt that failed
#          earlier (a patch that didn't apply, a model error) is not listed,
#          yet its error is the failure output the runner passes on.
#   [R3] With previous_attempts None or empty, every prompt is exactly what
#        it is today.
#   [R4] Nothing else changes: generate_multi_file_patch, generate_test,
#        generate_refactor, generate_refactor_patch, and
#        acezero/agents/prompt_sections.py.
#
# Tests use the helpers in tests/test_worker_agent.py: WorkerAgent(_llm()),
# _spec(tmp_path) (implementation file order.py) and _captured_prompt(worker)
# for the prompt string. D1 below is the diff of "def foo():\n    return 1\n"
# to "def foo():\n    return 2\n":
#   "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"
#
# Not in scope: recording attempts (part 2); a section name for the new part
# in prompt_sections.py (its count is pinned by tests/test_prompt_sections.py;
# a follow-up).

Feature: GREEN prompts can show earlier failed attempts
  As someone running ace tdd
  I want a GREEN retry prompt to show the changes that already failed
  So that the model makes a different change, not the same one again

  @rule-R1 @rule-R2
  Scenario: The patch prompt shows an earlier attempt before the failure output
    Given a WorkerAgent
    When generate_patch is called with existing_code "def foo():\n    return 1\n", error_output "E   assert 90 == 89" and previous_attempts [D1]
    Then the prompt contains "\nYour earlier attempts in this cycle were NOT applied -- the module above is the version before them, and their + lines are not in it: base your change, and any SEARCH text, on the module above. Each was rejected; do not repeat one as it was:\nAttempt 1:\n```diff\n--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n```\nThe failure output below is from your most recent attempt.\n\nTest failure output:\nE   assert 90 == 89"

  @rule-R2
  Scenario: A repeated attempt is named, not shown twice
    Given a WorkerAgent
    When generate_patch is called with existing_code "def foo():\n    return 1\n", error_output "E   assert 90 == 89" and previous_attempts [D1, D1]
    Then the prompt contains "Attempt 2: the same change as attempt 1.\nThe failure output below is from your most recent attempt."
    And the prompt contains "```diff" exactly once

  @rule-R2
  Scenario: An attempt that changed nothing says so
    Given a WorkerAgent
    When generate_patch is called with existing_code "def foo():\n    return 1\n", error_output "E   assert 90 == 89" and previous_attempts [""]
    Then the prompt contains "Attempt 1: changed nothing.\nThe failure output below is from your most recent attempt."

  @rule-R1 @rule-R2
  Scenario: The whole-file prompt shows earlier attempts too
    Given a WorkerAgent
    When generate_implementation is called with existing_code "def foo():\n    return 1\n", error_output "E   assert 90 == 89" and previous_attempts [D1]
    Then the prompt contains "Attempt 1:\n```diff\n--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n```\nThe failure output below is from your most recent attempt.\n\nTest failure output:\nE   assert 90 == 89"

  @rule-R3
  Scenario: Without earlier attempts the patch prompt is unchanged
    Given two WorkerAgents
    When one calls generate_patch with existing_code "def foo():\n    return 1\n" and error_output "E   assert 90 == 89"
    And the other makes the same call with previous_attempts []
    Then the two prompts are equal
    And neither contains "Your earlier attempts"

  @rule-R4
  Scenario: Multi-file patches take no earlier attempts
    Given the WorkerAgent class
    When the parameters of generate_multi_file_patch are read with inspect.signature
    Then there is no parameter named previous_attempts
