# Not built yet. Build with:
#   ace tdd --feature features/green_patch_failure_label.feature \
#           --impl acezero/agents/worker_agent.py \
#           --test tests/test_green_patch_failure_label.py
#
# When GREEN's SEARCH/REPLACE blocks don't apply, PythonLanguagePod rejects
# them before anything runs, with the error "PATCH_APPLY_FAILED: <the
# patcher's message>", and TDDCycleRunner passes that error to the next
# attempt as its error_output. Today (checked 2026-12-17) WorkerAgent's
# patch prompts show it under the same heading as a test run's output,
# "Test failure output:", although no test ran and the module is unchanged.
# That points the model at its code, when what it has to fix is its SEARCH
# text, and it has only one more patch attempt before GREEN gives up on the
# file (GREEN_PATCH_ESCALATED).
#
# Rules:
#   [R1] When the failure GREEN's patch prompt shows is a rejected patch
#        (it starts with "PATCH_APPLY_FAILED: "), its heading says so:
#        "Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing was changed and no test ran):"
#        instead of "Test failure output:". This holds for the one-file
#        patch prompt (generate_patch) and the multi-file one
#        (generate_multi_file_patch). The failure text under it is
#        unchanged, and so is where it sits in the prompt.
#   [R2] Any other failure keeps its "Test failure output:" heading, and a
#        prompt with no failure has neither heading. The whole-file prompt
#        (generate_implementation) is unchanged: a rejected patch never
#        reaches it.
#
# How the steps map onto the code:
#   from unittest.mock import MagicMock
#   from acezero.agents.language_pod import PodSpec
#   from acezero.agents.worker_agent import WorkerAgent
#   "a GREEN worker" is WorkerAgent(client), where client is a MagicMock
#   whose generate returns {"content": "patch", "tokens_used": 1,
#   "latency_ms": 1, "model": "m"}; "the prompt" is
#   client.generate.call_args[0][0] after the call.
#   The spec is PodSpec(feature_requirement="Process an order",
#   test_file=tmp_path / "test_order.py",
#   implementation_file=tmp_path / "order.py", cycle_number=1).
#   "asks for a patch to order.py" is generate_patch(spec,
#   existing_code=<order.py>, error_output=<the failure>,
#   test_code=<the test file>); "asks for a patch to order.py and
#   pricing.py" is generate_multi_file_patch(spec,
#   existing_by_file={"order.py": <order.py>, "pricing.py": <pricing.py>},
#   error_output=<the failure>, test_code=<the test file>).
#   A file or test file in a doc string ends with one newline after its
#   last line. A failure is its doc string exactly, with no newline added.
#   "the prompt contains:" checks that the doc string, exactly, is a
#   substring of the prompt.
#
# Pinned text: none. Tests that pin "\nTest failure output:\n" pass a test
# failure, whose heading doesn't change.
#
# Not in scope: other non-test failures shown under "Test failure output:"
# (a security gate finding, a rejected cognitive trace); the prompt's
# outline and its '### ALL' instructions (issue #25's comment). Naming the
# new heading as a prompt section is features/prompt_sections.feature
# part 2.
#
# Testing strategy: WorkerAgent with a MagicMock client; no model, no
# sandbox.

Feature: GREEN's prompt says when its last patch was rejected rather than tested

  @rule-R1
  Scenario: A rejected patch is shown as a patch failure, not a test failure
    Given a GREEN worker
    And order.py:
      """
      def total():
          return 1
      """
    And the test file:
      """
      def test_total():
          assert total() == 2
      """
    And the last patch was rejected with:
      """
      PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def missing():
          pass
      """
    When it asks for a patch to order.py
    Then the prompt contains:
      """

      Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing was changed and no test ran):
      PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def missing():
          pass
      """
    And the prompt does not contain "Test failure output:"

  @rule-R1
  Scenario: The patch failure stays where the failure output was, after the test file
    Given a GREEN worker
    And order.py:
      """
      def total():
          return 1
      """
    And the test file:
      """
      def test_total():
          assert total() == 2
      """
    And the last patch was rejected with:
      """
      PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def missing():
          pass
      """
    When it asks for a patch to order.py
    Then the prompt contains:
      """
      Test file to satisfy:
      ```python
      def test_total():
          assert total() == 2

      ```

      Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing was changed and no test ran):
      """

  @rule-R1
  Scenario: A multi-file patch prompt says so too
    Given a GREEN worker
    And order.py:
      """
      def total():
          return 1
      """
    And pricing.py:
      """
      RATE = 1
      """
    And the test file:
      """
      def test_total():
          assert total() == 2
      """
    And the last patch was rejected with:
      """
      PATCH_APPLY_FAILED: order.py: block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def missing():
          pass
      """
    When it asks for a patch to order.py and pricing.py
    Then the prompt contains:
      """

      Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing was changed and no test ran):
      PATCH_APPLY_FAILED: order.py: block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def missing():
          pass
      """
    And the prompt does not contain "Test failure output:"

  @rule-R2
  Scenario: A test failure keeps its heading
    Given a GREEN worker
    And order.py:
      """
      def total():
          return 1
      """
    And the test file:
      """
      def test_total():
          assert total() == 2
      """
    And the last attempt's tests failed with:
      """
      E   assert 1 == 2
      """
    When it asks for a patch to order.py
    Then the prompt contains:
      """

      Test failure output:
      E   assert 1 == 2
      """
    And the prompt does not contain "Patch failure output"

  @rule-R2
  Scenario: A first attempt has neither heading
    Given a GREEN worker
    And order.py:
      """
      def total():
          return 1
      """
    And the test file:
      """
      def test_total():
          assert total() == 2
      """
    And there was no earlier attempt, so the failure is ""
    When it asks for a patch to order.py
    Then the prompt does not contain "Test failure output:"
    And the prompt does not contain "Patch failure output"
