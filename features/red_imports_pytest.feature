# Built 2026-12-19 (gpt-6-luna-pro). To rebuild:
#   ace tdd --feature features/red_imports_pytest.feature \
#           --impl acezero/agents/python_language_pod.py \
#           --test tests/test_red_imports_pytest.py
# (--test is needed: python_language_pod.py has been built before, so
# without it the build would write into tests/test_python_language_pod.py.)
#
# Part of ACEZero #1, with the fifth change in
# features/red_failure_classifier.feature.
# features/missing_test_imports.feature gives RED's merged
# test file an import for each name it reads but never binds, from the
# module under test, a sibling module, or the standard library.
# PythonLanguagePod._with_test_imports passes add_missing_imports the set
# frozenset(sys.stdlib_module_names) as the modules it may import by name.
# pytest is not in it, so a test that uses pytest.raises, pytest.mark or
# pytest.approx without `import pytest` keeps that NameError: GREEN can't
# edit the test file, so every GREEN attempt fails on it. Seen in a small
# benchmark with openrouter/mistralai/ministral-8b-2512: all 3 attempts
# failed with `TEST_FAILED: NameError: name 'pytest' is not defined`.
# Checked 2026-12-17 against today's pod: each scenario under R1 below
# leaves the test without `import pytest`.
#
# Rules:
#   [R1] _with_test_imports passes add_missing_imports
#        frozenset(sys.stdlib_module_names) | {"pytest"}, so a test that
#        reads pytest without importing it gets `import pytest` the way a
#        standard-library module gets its import: a plain `import pytest`
#        line, sorted with any other plain imports added, before the
#        `from ... import ...` lines. A test that already imports pytest
#        gets no second import. add_missing_imports is unchanged.
#   [R2] Only pytest joins the set. Every test file in the sandbox can rely
#        on pytest; other packages installed there are the project's
#        dependencies, which differ from project to project, so a test
#        that reads one without importing it is left as it is today.
#
# How the steps map onto the code:
#   from unittest.mock import MagicMock
#   from acezero.agents.language_pod import PhaseResult, PodSpec
#   from acezero.agents.python_language_pod import PythonLanguagePod
#   The project is tmp_path, with tmp_path / "tests" and tmp_path / "src"
#   created. "the implementation" is src/policy.py, written with:
#       def decide(p):
#           return 'DENY'
#   The spec is PodSpec(feature_requirement="decide",
#   test_file=tmp_path / "tests" / "test_policy.py",
#   implementation_file=tmp_path / "src" / "policy.py", cycle_number=1).
#   "RED replies with:" means worker = MagicMock() whose generate_test
#   returns the doc string followed by one newline; orchestrator =
#   MagicMock() whose pulse returns PhaseResult(passed=False,
#   output="FAILED tests/test_policy.py::test_x - AssertionError"); and the
#   pod is PythonLanguagePod(worker, tmp_path, orchestrator).
#   "RED runs" is pod.run_red(spec). "the test file is:" compares
#   spec.test_file.read_text() with the doc string followed by one newline,
#   exactly (==).
#
# Pinned text: none. tests/test_missing_imports_wiring.py's tests read no
# pytest name, and tests/test_missing_imports.py passes its own stdlib set
# to add_missing_imports.
#
# Not in scope: other packages in the sandbox image (R2); the rest of #1's
# suggestions (rejecting GREEN code that touches builtins or adds a
# module-level __getattr__), which features/missing_test_imports.feature
# made unnecessary by giving the test its own imports.
#
# Testing strategy: PythonLanguagePod with a MagicMock worker and
# orchestrator, as in tests/test_missing_imports_wiring.py; no model, no
# sandbox.

Feature: A generated test that uses pytest gets import pytest

  @rule-R1
  Scenario: A test that uses pytest.raises without importing pytest gets the import
    Given the implementation
    And RED replies with:
      """
      def test_bad_policy_is_refused():
          with pytest.raises(ValueError):
              decide(None)
      """
    When RED runs
    Then the test file is:
      """
      import pytest
      from policy import decide
      def test_bad_policy_is_refused():
          with pytest.raises(ValueError):
              decide(None)
      """

  @rule-R1
  Scenario: pytest is sorted with the other plain imports
    Given the implementation
    And RED replies with:
      """
      def test_copy_is_unchanged():
          p = {}
          assert copy.deepcopy(p) == p
          with pytest.raises(ValueError):
              decide(None)
      """
    When RED runs
    Then the test file is:
      """
      import copy
      import pytest
      from policy import decide
      def test_copy_is_unchanged():
          p = {}
          assert copy.deepcopy(p) == p
          with pytest.raises(ValueError):
              decide(None)
      """

  @rule-R1
  Scenario: A pytest decorator gets the import too
    Given the implementation
    And RED replies with:
      """
      @pytest.mark.parametrize("p", [{}, {"a": 1}])
      def test_any_policy_is_denied(p):
          assert decide(p) == "DENY"
      """
    When RED runs
    Then the test file is:
      """
      import pytest
      from policy import decide
      @pytest.mark.parametrize("p", [{}, {"a": 1}])
      def test_any_policy_is_denied(p):
          assert decide(p) == "DENY"
      """

  @rule-R1
  Scenario: A test that imports pytest gets no second import
    Given the implementation
    And RED replies with:
      """
      import pytest


      def test_bad_policy_is_refused():
          with pytest.raises(ValueError):
              decide(None)
      """
    When RED runs
    Then the test file is:
      """
      import pytest
      from policy import decide


      def test_bad_policy_is_refused():
          with pytest.raises(ValueError):
              decide(None)
      """

  @rule-R2
  Scenario: Another installed package is left as it is
    Given the implementation
    And RED replies with:
      """
      def test_model():
          assert decide(pydantic.BaseModel) == "DENY"
      """
    When RED runs
    Then the test file is:
      """
      from policy import decide
      def test_model():
          assert decide(pydantic.BaseModel) == "DENY"
      """
