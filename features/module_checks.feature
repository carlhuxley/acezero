# Issue #115. Build in two passes:
#   Pass 1, the pure module ([R1]-[R7]):
#   ace tdd --feature features/module_checks.feature
#     --impl acezero/utils/module_checks.py
#     --scenario "A name the module uses but never binds is reported"
#     --scenario "Names bound in any way are not reported"
#     --scenario "Builtins and module attributes are not reported"
#     --scenario "Names are not tracked by scope"
#     --scenario "A star import turns the name check off"
#     --scenario "An entry module needs a main block"
#     --scenario "Only a top-level main block counts"
#     --scenario "A module that is not the entry is not checked for a main block"
#     --scenario "A syntax error is the only finding"
#     --scenario "Each name is reported once and findings are ordered"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 10 of 10 (2026-11-15, $0.09; 3 already satisfied). Review
#   fixed by hand: ast.Param (gone in Python 3.14), entry not keyword-only,
#   no type hints, a wrong docstring, and PEP 695 type parameters reported
#   as undefined (test added).
#   Pass 2, the wiring ([R8], [R9]):
#   ace tdd --feature features/module_checks.feature
#     --impl acezero/contracts/module_tdd_builder.py
#     --test tests/test_module_tdd_builder_repair.py
#     --scenario "A module with an undefined name is repaired"
#     --scenario "An entry module without a main block is repaired"
#     --scenario "A clean module builds as before"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2 built 3 of 3 (2026-11-15, $0.08; 1 already satisfied), but GREEN
#   wrote its own weaker module_check_failures in module_tdd_builder.py
#   (no line numbers, other messages), as #114 pass 2 did: the spec says
#   where the function lives only in prose. Replaced by hand with
#   `from acezero.utils.module_checks import module_check_failures`, and
#   a dead `passed = False` removed.
#   Glue, by hand (tests/test_entry_module_wiring.py; ace tdd's sandbox
#   cannot reach cmd_project): `entry:` in .ace/config.yaml and
#   `ace project --entry` name the entry module; ProjectBuilder builds it
#   with entry=True and adds a `python <entry>.py --help` run to assembly
#   (entry_smoke_test), which fails on a traceback.
#
# ACE's batch build (`ace project`) must not report success for a module
# that cannot run.
#
# Today (checked 2026-11-15): ModuleTDDBuilder.build_module in
# acezero/contracts/module_tdd_builder.py builds each function on its own,
# joins them, and runs the integration tests in the sandbox. Those tests
# import the module and call its functions, so a module that never imports
# argparse still passes when the tests do not reach that line, and a module
# with no `if __name__ == "__main__":` block passes every test while
# `python <module>.py` does nothing. On a benchmark task
# (2026-11-15) ACE's entry module shipped with no import statements and no
# main block, its own suite passed, and every hidden test (which runs the
# script) failed. A prototype of [R1]-[R3] flags none of the 462 .py files
# under acezero/ and tests/, and flags that module for argparse, datetime,
# timezone, load_schedule and get_due_jobs.
#
# acezero/utils/module_checks.py (new), pure and stdlib only (ast,
# builtins), one public function:
#   module_check_failures(source: str, *, entry: bool = False) -> list[str]
# It returns one message per finding, and [] for a clean module. It never
# raises, reads no files and runs no code.
#
# Pass 2: _run_integration_tests already puts the messages of
# _redeclared_upstream ahead of the sandbox's failures (issue #28), so that
# the repair loop sees them and the module counts as failing. The findings
# of module_check_failures join the same list the same way. Rule R8 and
# R9 scenarios use the helpers of tests/test_module_tdd_builder_repair.py
# (from tests.test_module_tdd_builder_repair import _builder, _contract):
# _contract() is a ModuleContract named counter with one integration test
# "bumps"; _builder(max_repair_attempts=1) is a ModuleTDDBuilder whose
# _build_function returns the code a scenario gives. The sandbox is faked
# by patching acezero.contracts.module_tdd_builder.validate_module to
# return (True, []), and the repair by patching the builder's
# _repair_module, as test_locally_redefined_dependency_triggers_a_repair_pass
# in that file does.
#
# Rules:
#   [R1] A name read anywhere in the module that the module never binds,
#        and that is not a builtin, is reported as
#        "undefined name '<name>' at line <n>: import it or define it",
#        where <n> is the line of its first use.
#   [R2] A name counts as bound if anything in the module binds it:
#        import (`import a.b` binds a, `import a as b` binds b), from-import
#        (with or without as), def, async def, class, an assignment target
#        (including tuple unpacking, augmented and annotated assignment),
#        a for target, `with ... as`, `except ... as`, a function or lambda
#        parameter (positional-only, *args, keyword-only, **kwargs), a
#        comprehension target, `:=`, global, nonlocal, del, and a match
#        capture (`case [x, *rest]`, `case {"k": v, **others}`,
#        `case Point(x=a) as p`).
#   [R3] Builtins (the names in dir(builtins)) and the module attributes
#        __file__, __builtins__, __annotations__, __path__ and __cached__
#        are never reported. Scopes are not tracked: a name bound anywhere
#        in the module counts as bound everywhere in it.
#   [R4] A module with a star import (`from x import *`) gets no
#        undefined-name findings.
#   [R5] With entry=True, a module with no top-level
#        `if __name__ == "__main__":` block (either side of the ==, single
#        or double quotes) gets the finding
#        'no if __name__ == "__main__": block: running this module as a script must call main and exit with its status'.
#        Its body is not checked. With entry=False no such finding is made.
#   [R6] Source that does not parse gives exactly one finding,
#        "syntax error at line <n>: <message>", with the SyntaxError's
#        lineno and msg, and no other finding.
#   [R7] Each undefined name is reported once. Undefined-name findings are
#        ordered by line, then by name; the main-block finding comes after
#        them.
#   [R8] build_module(..., entry: bool = False) passes entry on to every
#        run of _run_integration_tests, which adds the findings of
#        module_check_failures(module_code, entry=entry) to the front of
#        its failures. A module with findings fails its run, so the repair
#        loop runs, and _repair_module receives the findings among its
#        failures.
#   [R9] Without findings, build_module behaves as before: a module the
#        integration tests pass builds, with no repair call.

Feature: Module checks before a batch-built module counts as built
  As ACE's batch builder
  I want modules that use names they never import, and entry modules with no main block, to fail their build
  So that ace project repairs them instead of reporting success for code that cannot run

  @rule-R1
  Scenario: A name the module uses but never binds is reported
    Given the source
      """
      def main(argv=None):
          parser = argparse.ArgumentParser()
          args = parser.parse_args(argv)
          return run(args)
      """
    When module_check_failures is called with that source
    Then it returns exactly
      """
      undefined name 'argparse' at line 2: import it or define it
      undefined name 'run' at line 4: import it or define it
      """

  @rule-R2
  Scenario: Names bound in any way are not reported
    Given the source
      """
      import os.path
      import json as j
      from datetime import datetime, timezone as tz
      from typing import TYPE_CHECKING

      LIMIT: int = 3
      count = 0
      count += 1
      first, (second, third) = 1, (2, 3)


      class Job:
          kind = "daily"


      async def fetch(url, /, *parts, timeout=1, **options):
          return url, parts, timeout, options


      def run(jobs):
          global count
          total = 0

          def inner():
              nonlocal total
              total += 1

          for job in jobs:
              inner()
          with open(os.path.join("a", "b")) as handle:
              text = handle.read()
          try:
              data = j.loads(text)
          except ValueError as error:
              data = str(error)
          squares = [n * n for n in range(LIMIT) if (half := n // 2)]
          scale = lambda value, factor=2: value * factor
          match data:
              case [head, *rest]:
                  pass
              case {"k": value, **others}:
                  pass
              case Job(kind=kind) as matched:
                  pass
          stale = 1
          del stale
          return datetime.now(tz.utc), Job, fetch, squares, half, scale, head, rest, value, others, kind, matched, TYPE_CHECKING
      """
    When module_check_failures is called with that source
    Then it returns []

  @rule-R3
  Scenario: Builtins and module attributes are not reported
    Given the source
      """
      def where():
          print(len(__file__), __name__, __doc__, __builtins__, __annotations__, __path__, __cached__)
          raise ValueError(sorted({1}))
      """
    When module_check_failures is called with that source
    Then it returns []

  @rule-R3
  Scenario: Names are not tracked by scope
    Given the source
      """
      def setup():
          helper = 1
          return helper


      def use():
          return helper
      """
    When module_check_failures is called with that source
    Then it returns []

  @rule-R4
  Scenario: A star import turns the name check off
    Given the source
      """
      from schedule_loader import *


      def main():
          return load_schedule(argparse)
      """
    When module_check_failures is called with that source
    Then it returns []

  @rule-R5
  Scenario: An entry module needs a main block
    Given the source
      """
      import sys


      def main(argv):
          return 0
      """
    When module_check_failures is called with that source and entry=True
    Then it returns exactly
      """
      no if __name__ == "__main__": block: running this module as a script must call main and exit with its status
      """
    And with the same source followed by each of these blocks, entry=True returns []
      """
      if __name__ == "__main__":
          raise SystemExit(main(sys.argv[1:]))
      ---
      if '__main__' == __name__:
          main(sys.argv[1:])
      ---
      if __name__ == '__main__':
          pass
      """

  @rule-R5
  Scenario: Only a top-level main block counts
    Given the source
      """
      def main():
          if __name__ == "__main__":
              return 1
          return 0
      """
    When module_check_failures is called with that source and entry=True
    Then it returns exactly
      """
      no if __name__ == "__main__": block: running this module as a script must call main and exit with its status
      """

  @rule-R5
  Scenario: A module that is not the entry is not checked for a main block
    Given the source
      """
      def main():
          return 0
      """
    When module_check_failures is called with that source
    Then it returns []
    And module_check_failures with that source and entry=False returns []

  @rule-R6
  Scenario: A syntax error is the only finding
    Given the source
      """
      def main(:
          return argparse
      """
    When module_check_failures is called with that source and entry=True
    Then it returns a list of exactly one message
    And that message is "syntax error at line <lineno>: <msg>" with the lineno and msg of the SyntaxError that ast.parse raises for that source

  @rule-R7
  Scenario: Each name is reported once and findings are ordered
    Given the source
      """
      def main():
          b = zeta + alpha
          c = alpha + zeta
          return beta
      """
    When module_check_failures is called with that source and entry=True
    Then it returns exactly
      """
      undefined name 'alpha' at line 2: import it or define it
      undefined name 'zeta' at line 2: import it or define it
      undefined name 'beta' at line 4: import it or define it
      no if __name__ == "__main__": block: running this module as a script must call main and exit with its status
      """

  @rule-R8
  Scenario: A module with an undefined name is repaired
    Given _builder(max_repair_attempts=1) whose _build_function returns the code
      """
      def bump():
          return argparse.Namespace()
      """
    And validate_module is patched to return (True, [])
    And _repair_module is patched to return
      """
      import argparse


      def bump():
          return argparse.Namespace()
      """
    When build_module(_contract()) runs
    Then _repair_module is called once
    And one of the failures it receives (its third positional argument) contains "undefined name 'argparse'"
    And the result's success is True

  @rule-R8
  Scenario: An entry module without a main block is repaired
    Given _builder(max_repair_attempts=1) whose _build_function returns the code
      """
      def bump():
          return 1
      """
    And validate_module is patched to return (True, [])
    And _repair_module is patched to return
      """
      def bump():
          return 1


      if __name__ == "__main__":
          raise SystemExit(bump())
      """
    When build_module(_contract(), entry=True) runs
    Then _repair_module is called once
    And one of the failures it receives contains 'no if __name__ == "__main__": block'
    And the result's success is True
    And build_module(_contract()) on a fresh builder with the same patches never calls _repair_module

  @rule-R9
  Scenario: A clean module builds as before
    Given _builder(max_repair_attempts=1), whose _build_function returns its default bump code
    And validate_module is patched to return (True, [])
    When build_module(_contract()) runs
    Then _repair_module is not called
    And the result's success is True
