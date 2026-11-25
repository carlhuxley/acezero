# STATUS (2026-10-17): BUILT BY HAND, LAYERED (#91). Scenarios 1-2 run as a
# fallback in acezero/agents/red_failure_classifier.py: the anchored pattern
# rules still decide first, and the frame check only classifies
# failures they don't recognise. It accepts AssertionError, pytest's Failed
# and NotImplementedError outright, and anything it can't place (no frames,
# no reference to the target in the test) is a valid RED. Scenario 3 (remove
# the test when GREEN is exhausted) is covered by features/red_gate_cycle.feature.

Feature: RED Failure Classification and Cycle Gate
  As the ACE TDD orchestrator
  I want to classify test failures by their traceback frames and isolate broken tests
  So that GREEN is never poisoned by tests failing in their own setup or collaborator instantiation

  Scenario: Reject a RED test that fails in its own fixture/collaborator setup
    Given a generated RED phase test for a target module
    And the test execution fails with an exception (e.g., ValidationError, TypeError, NameError)
    When the RED failure classifier analyzes the pulse output
    And it walks the traceback up from third-party libraries to find the last user-owned frame
    And that user-owned frame lies in the test file before the first call into the target module
    And the exception string does NOT explicitly name the target module or class
    Then the failure should be classified as an invalid test bug
    And the test must NOT be committed to disk
    And the RED phase should retry generation with the traceback error shown
    And the rejection reason should be fed to the Reflector as RED-phase evidence

  Scenario: Accept a RED test that is a valid implementation failure
    Given a generated RED phase test for a target module
    And the test execution fails with an AssertionError, NotImplementedError, AttributeError, or ImportError
    When the RED failure classifier analyzes the pulse output
    And it walks the traceback up to the last user-owned frame
    And that frame lies inside the target implementation file
    Or the exception is an AttributeError/ImportError that explicitly names the target in its exception string
    Then the failure should be classified as a valid RED
    And the test should be committed to disk
    And the TDD loop should proceed to the GREEN phase

  Scenario: Safety net removes tests when GREEN is exhausted
    Given a valid RED test has been committed to disk
    When the GREEN phase exhausts all its generation retries without passing the test
    Then the cycle should abort
    And the offending test must be removed from the test file
    And subsequent TDD cycles should not be poisoned by the lingering test

