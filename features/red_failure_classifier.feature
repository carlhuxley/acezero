# Built via `ace tdd --impl acezero/agents/red_failure_classifier.py` in the
# package sandbox layout. Real failure this addresses: building
# tdd_cycle_runner.py, RED accepted a new test that failed with
#   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet
#   section
#     Field required
# raised while the test built its own fixtures -- before it ever reached the
# module under construction. GREEN cannot fix a test, the test stayed in the
# file, and every later cycle failed on it. The Reflector's own diagnosis of
# that cycle: "A RED failure caused by a fixture ValidationError is not a
# valid RED. It should be treated as a generator error and retried."
#
# New module acezero/agents/red_failure_classifier.py, standard library only
# (`ast`, `re`, `dataclasses` -- NO os/sys/subprocess). Public API:
#
#   @dataclass(frozen=True)
#   class RedVerdict:
#       valid: bool
#       reason: str        # "" when valid; a one-line explanation when not
#
#   classify_red_failure(output: str, test_name: str, target_source: str) -> RedVerdict
#
# `output` is the sandbox's `pytest -v --tb=short` output for the whole test
# file. `test_name` is the ONE new test function RED just added. Only that
# test's own failure section (the block under the "____ test_name ____"
# header, or "____ ERROR at setup of test_name ____") is inspected; when no
# such section exists, the whole output is inspected. `target_source` is the
# current source of the module under construction ("" before it exists).
#
# The rule is deliberately conservative -- when in doubt, VALID. A test is
# INVALID only when its failure is a construction error on a class that is
# NOT defined (as a top-level `class`) in target_source:
#   * "N validation error(s) for <Class>"            (pydantic)
#   * "<Class>.__init__() missing ... required ..."  (dataclass / plain class)
#   * "<Class>.__init__() got an unexpected keyword argument ..."
#   * "<Class>() takes ... positional argument..."
# or when pytest reports "fixture '<name>' not found" for that test.
# A construction error on a class the target DOES define is a VALID RED: the
# test is asking the target for a new constructor parameter. Everything else
# (AssertionError, NotImplementedError, ImportError / ModuleNotFoundError /
# "cannot import name", AttributeError, any other exception) is VALID.
# An INVALID reason names the class (or fixture) and the error line, e.g.
#   "test setup failed before reaching the target: 1 validation error for DeltaBullet"
# Import as `from acezero.agents.red_failure_classifier import RedVerdict, classify_red_failure`.

#
# Fifth change (2026-12-19, ACEZero #1), described at the end of the file:
#   [R1] When test_source parses, and the new test's section's error line
#        is "NameError: name '<name>' is not defined", and the last
#        --tb=short frame of the section is in test_file, and <name> is
#        bound neither at the top level of test_source (an assignment,
#        an import, a def or a class) nor anywhere inside the new test's
#        own function (an assignment, a parameter, a for, with, except or
#        comprehension target, a nested def or import), and the new test's
#        own function reads <name> and refers to the target (the frame
#        check's reference: the target's module name, its top-level
#        definitions, or a name the test imports from it), and test_source
#        has no star import (`from ... import *`), the verdict is invalid
#        with the reason
#          "NameError in <test>: the test reads <name>, which the test file
#          never defines or imports, and no star import could supply it;
#          define <name> in the test file or import it"
#        This check runs after the target-frame check of the fourth
#        change and before the construction rules.
#   [R2] With a star import in test_source the NameError is left to the
#        other rules, as before: a star import from the target is how a
#        first cycle reaches a function GREEN hasn't written yet, so
#        NameError for it is a valid RED. Likewise when test_source is ""
#        or doesn't parse. A name read only in a fixture or helper, and a
#        test that never refers to the target, stay with the frame check,
#        which already decides those (tests/test_red_frame_classifier.py).

Feature: Classify whether a RED failure is a valid missing-behavior failure
  As the TDD cycle runner
  I want to tell a test that fails because the behavior is missing from one that fails building its own fixtures
  So that a self-broken test is retried instead of being committed and poisoning every later cycle

  Background:
    Given target_source "class Gate:\n    def __init__(self, curator):\n        self.curator = curator\n"

  Scenario: A pydantic validation error on a collaborator is invalid
    Given output:
      """
      test_m.py::test_drain FAILED
      ___________________________ test_drain ___________________________
      test_m.py:12: in test_drain
          bullet = DeltaBullet(content="rule A")
      E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet
      E   section
      E     Field required [type=missing, input_value={'content': 'rule A'}, input_type=dict]
      """
    When classify_red_failure(output, "test_drain", target_source) is called
    Then the verdict's valid is false
    And the verdict's reason contains "DeltaBullet"
    And the verdict's reason contains "validation error"

  Scenario: A missing required constructor argument on a collaborator is invalid
    Given output:
      """
      ___________________________ test_cycle ___________________________
      test_m.py:20: in test_cycle
          result = PhaseResult(output="x")
      E   TypeError: PhaseResult.__init__() missing 1 required positional argument: 'passed'
      """
    When classify_red_failure(output, "test_cycle", target_source) is called
    Then the verdict's valid is false
    And the verdict's reason contains "PhaseResult"

  Scenario: An unexpected keyword on a collaborator constructor is invalid
    Given output:
      """
      ___________________________ test_cycle ___________________________
      E   TypeError: PodSpec.__init__() got an unexpected keyword argument 'cycle'
      """
    When classify_red_failure(output, "test_cycle", target_source) is called
    Then the verdict's valid is false
    And the verdict's reason contains "PodSpec"

  Scenario: A constructor error on the target's own class is a valid RED
    Given output:
      """
      ___________________________ test_new_param ___________________________
      E   TypeError: Gate.__init__() got an unexpected keyword argument 'judge'
      """
    When classify_red_failure(output, "test_new_param", target_source) is called
    Then the verdict's valid is true
    And the verdict's reason is ""

  Scenario: An assertion failure is a valid RED
    Given output:
      """
      ___________________________ test_drain ___________________________
      E   AssertionError: assert () == ('breaks rule A',)
      """
    When classify_red_failure(output, "test_drain", target_source) is called
    Then the verdict's valid is true

  Scenario: A missing method on the target is a valid RED
    Given output:
      """
      ___________________________ test_drain ___________________________
      E   AttributeError: 'Gate' object has no attribute 'drain_rejections'
      """
    When classify_red_failure(output, "test_drain", target_source) is called
    Then the verdict's valid is true

  Scenario: An import error for the target is a valid RED
    Given output:
      """
      E   ImportError: cannot import name 'drain_rejections' from 'acezero.core.curator.gate'
      """
    When classify_red_failure(output, "test_drain", "") is called
    Then the verdict's valid is true

  Scenario: A missing pytest fixture is invalid
    Given output:
      """
      _________________ ERROR at setup of test_with_fixture _________________
      file /workspace/test_m.py, line 5
        def test_with_fixture(gate_factory):
      E       fixture 'gate_factory' not found
      """
    When classify_red_failure(output, "test_with_fixture", target_source) is called
    Then the verdict's valid is false
    And the verdict's reason contains "gate_factory"

  Scenario: Only the new test's own section is inspected
    Given output:
      """
      ___________________________ test_old ___________________________
      E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet
      ___________________________ test_new ___________________________
      E   AssertionError: assert 1 == 2
      """
    When classify_red_failure(output, "test_new", target_source) is called
    Then the verdict's valid is true

  Scenario: A collaborator error in the new test's section is found even after other sections
    Given output:
      """
      ___________________________ test_old ___________________________
      E   AssertionError: assert 1 == 2
      ___________________________ test_new ___________________________
      E   TypeError: PhaseResult.__init__() missing 1 required positional argument: 'passed'
      """
    When classify_red_failure(output, "test_new", target_source) is called
    Then the verdict's valid is false

  Scenario: Unparseable target_source is treated as defining no classes
    Given output:
      """
      ___________________________ test_x ___________________________
      E   TypeError: Foo.__init__() missing 1 required positional argument: 'a'
      """
    When classify_red_failure(output, "test_x", "def broken(:\n") is called
    Then the verdict's valid is false

  Scenario: Empty output is valid (nothing to classify)
    When classify_red_failure("", "test_x", target_source) is called
    Then the verdict's valid is true

  # --- second build: with no "____ test_name ____" section the first build
  # returned invalid ("no failure section found"). That is exactly a first
  # cycle's normal RED: the target module doesn't exist yet, so pytest fails
  # at COLLECTION and prints no per-test section at all. ---

  Scenario: A collection error for a not-yet-existing target module is a valid RED
    Given output:
      """
      ==================================== ERRORS ====================================
      ______________________ ERROR collecting tests/test_m.py _______________________
      ImportError while importing test module '/workspace/tests/test_m.py'.
      tests/test_m.py:1: in <module>
          from acezero.agents.red_gate import *
      E   ModuleNotFoundError: No module named 'acezero.agents.red_gate'
      """
    When classify_red_failure(output, "test_new", "") is called
    Then the verdict's valid is true

  Scenario: Output without the test's own section is inspected as a whole
    Given output "E   AssertionError: assert 1 == 2\n"
    When classify_red_failure(output, "test_x", target_source) is called
    Then the verdict's valid is true

  Scenario: A collaborator error in sectionless output is still found
    Given output "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet\n"
    When classify_red_failure(output, "test_x", target_source) is called
    Then the verdict's valid is false

  # --- third build: the second build whitelisted only the sectionless
  # cases above and still returned invalid for anything else -- including a
  # real flat-layout first cycle, "No module named 'add'". The default for
  # anything not matching a construction-error rule is VALID, with or without
  # a section. ---

  Scenario: A flat-layout missing target module is a valid RED
    Given output:
      """
      ______________________ ERROR collecting test_add.py _______________________
      ImportError while importing test module '/workspace/test_add.py'.
      test_add.py:1: in <module>
          from add import add
      E   ModuleNotFoundError: No module named 'add'
      """
    When classify_red_failure(output, "test_add", "") is called
    Then the verdict's valid is true

  Scenario: Any other sectionless failure defaults to valid
    Given output "E   RuntimeError: not implemented yet\n"
    When classify_red_failure(output, "test_x", target_source) is called
    Then the verdict's valid is true
    And the verdict's reason is ""

  # --- fourth change (2026-11-17): the construction rules above ran before
  # anything looked at where the error was raised. Building iterative_module_build,
  # GREEN's stub `return ModuleOutcome()` raised
  #   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments
  # inside the target module's own function. ModuleOutcome is imported into
  # the target, not defined there, so every later RED test was rejected as
  # "the test calls ModuleOutcome(...) without a required positional
  # argument" and 9 of 10 scenarios never reached GREEN.
  # The call site passes test_file, target_file (both bare file names) and
  # test_source as keywords: classify_red_failure(output, test_name,
  # target_source, *, test_file="", target_file="", test_source="").
  # Rule: when target_file is given and the new test's section has a
  # --tb=short frame ("<path>:<line>: in <func>") whose file name is
  # target_file, the failure is a valid RED, whatever the error -- the target's
  # own code raised it, so GREEN can fix it. This check runs before the
  # construction rules. Without such a frame the construction rules apply
  # exactly as before. Change only acezero/agents/red_failure_classifier.py.

  Scenario: A constructor error raised inside the target's own code is a valid RED
    Given output:
      """
      ___________________________ test_widget_build ___________________________
      tests/test_widget.py:14: in test_widget_build
          outcome = build_iterative_module(request, make_runner=runner, diff_editing=False)
      acezero/cli/iterative_module_build.py:27: in build_iterative_module
          return ModuleOutcome()
      E   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments: 'name' and 'status'
      """
    When classify_red_failure(output, "test_widget_build", "from acezero.cli.project_results import ModuleOutcome\n", test_file="test_widget.py", target_file="iterative_module_build.py", test_source="") is called
    Then the verdict's valid is true
    And the verdict's reason is ""

  Scenario: A constructor error raised only in the test's own frames is still invalid
    Given output:
      """
      ___________________________ test_widget_build ___________________________
      tests/test_widget.py:9: in test_widget_build
          outcome = ModuleOutcome()
      E   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments: 'name' and 'status'
      """
    When classify_red_failure(output, "test_widget_build", "from acezero.cli.project_results import ModuleOutcome\n", test_file="test_widget.py", target_file="iterative_module_build.py", test_source="") is called
    Then the verdict's valid is false
    And the verdict's reason contains "ModuleOutcome"

  Scenario: A frame in a collaborator module is not a frame in the target
    Given output:
      """
      ___________________________ test_widget_build ___________________________
      tests/test_widget.py:9: in test_widget_build
          outcome = make_outcome()
      acezero/cli/project_results.py:40: in make_outcome
          return ModuleOutcome()
      E   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments: 'name' and 'status'
      """
    When classify_red_failure(output, "test_widget_build", "from acezero.cli.project_results import ModuleOutcome\n", test_file="test_widget.py", target_file="iterative_module_build.py", test_source="") is called
    Then the verdict's valid is false

  # --- fifth change (2026-12-19), ACEZero #1: a test that reads a name
  # nothing defines. Building refactor_scope_prompt, the spec bound OTHERS
  # and NO_MODULE as constants of the test file; RED used both without
  # defining them, and the test imported only scope_note from the target.
  # It failed with
  #   E   NameError: name 'OTHERS' is not defined
  # and was accepted as a red failure, because the failing line names the
  # target (scope_note). Nothing GREEN writes in the target can reach a
  # name the test neither binds nor star-imports, so GREEN passed by
  # assigning builtins.OTHERS and builtins.NO_MODULE in the target.
  # focused_view did the same with SOURCE.
  #
  # Rules [R1] and [R2] are stated in the header.
  # Change only acezero/agents/red_failure_classifier.py.

  @rule-R1
  Scenario: A name the test reads but never defines or imports is invalid
    Given output:
      """
      ___________________________ test_note_names_others ___________________________
      tests/test_refactor_scope.py:5: in test_note_names_others
          assert OTHERS in scope_note(["a"], ["b"])
      E   NameError: name 'OTHERS' is not defined
      """
    When classify_red_failure(output, "test_note_names_others", "def scope_note(units, others):\n    return ''\n", test_file="test_refactor_scope.py", target_file="refactor_scope.py", test_source="from acezero.utils.refactor_scope import scope_note\n\n\ndef test_note_names_others():\n    assert OTHERS in scope_note(['a'], ['b'])\n") is called
    Then the verdict's valid is false
    And the verdict's reason is "NameError in test_note_names_others: the test reads OTHERS, which the test file never defines or imports, and no star import could supply it; define OTHERS in the test file or import it"

  @rule-R1
  Scenario: A name bound only inside another test is not bound for this one
    Given output:
      """
      ___________________________ test_b ___________________________
      tests/test_refactor_scope.py:9: in test_b
          assert scope_note([], []) == SOURCE
      E   NameError: name 'SOURCE' is not defined
      """
    When classify_red_failure(output, "test_b", "def scope_note(units, others):\n    return ''\n", test_file="test_refactor_scope.py", target_file="refactor_scope.py", test_source="from acezero.utils.refactor_scope import scope_note\n\n\ndef test_a():\n    SOURCE = 'x'\n    assert SOURCE\n\n\ndef test_b():\n    assert scope_note([], []) == SOURCE\n") is called
    Then the verdict's valid is false
    And the verdict's reason contains "the test reads SOURCE"

  @rule-R1
  Scenario: A name the test binds at the top level or in its own function is not this defect
    Given output:
      """
      ___________________________ test_note ___________________________
      tests/test_refactor_scope.py:9: in test_note
          assert scope_note(units, OTHERS) == ""
      E   NameError: name 'OTHERS' is not defined
      """
    When classify_red_failure(output, "test_note", "", test_file="test_refactor_scope.py", target_file="refactor_scope.py", test_source="from acezero.utils.refactor_scope import scope_note\n\nOTHERS = ['b']\n\n\ndef test_note():\n    units = ['a']\n    assert scope_note(units, OTHERS) == ''\n") is called
    Then the verdict's valid is true

  @rule-R2
  Scenario: With a star import a NameError stays a valid RED
    Given output:
      """
      ___________________________ test_decide ___________________________
      tests/test_policy.py:4: in test_decide
          assert decide(None) == "DENY"
      E   NameError: name 'decide' is not defined
      """
    When classify_red_failure(output, "test_decide", "", test_file="test_policy.py", target_file="policy.py", test_source="from policy import *\n\n\ndef test_decide():\n    assert decide(None) == 'DENY'\n") is called
    Then the verdict's valid is true
    And the verdict's reason is ""

  @rule-R2
  Scenario: Without test_source a NameError stays a valid RED
    Given output:
      """
      ___________________________ test_note_names_others ___________________________
      tests/test_refactor_scope.py:5: in test_note_names_others
          assert OTHERS in scope_note(["a"], ["b"])
      E   NameError: name 'OTHERS' is not defined
      """
    When classify_red_failure(output, "test_note_names_others", "def scope_note(units, others):\n    return ''\n", test_file="test_refactor_scope.py", target_file="refactor_scope.py", test_source="") is called
    Then the verdict's valid is true
