# Built 2026-12-19 via:
#   ace tdd --feature features/refactor_scope_prompt.feature \
#           --impl acezero/utils/refactor_scope.py \
#           --test tests/test_refactor_scope_prompt.py
# Rebuild with --test tests/test_refactor_scope_prompt.py --skip-passed.
#
# features/refactor_scope.feature drops a REFACTOR that changes code this
# cycle's GREEN didn't change. REFACTOR's prompt never says so: the model
# is told to refactor the module and is then judged on a rule it was not
# given. `ace interview` (refactor-scope-1, 2026-12-19) found three of four
# models going out of scope on every run. Claude and qwen4-35b both pulled
# the validation that withdraw shares with deposit into a helper and
# changed deposit, apply_fee, statement, totals and module-level code;
# ministral-8b rewrote 13 or 14 units. Every such REFACTOR is a model call
# thrown away.
#
# This spec adds the note REFACTOR's prompt carries: the units in scope,
# by the names the gate checks, and what else is allowed. The gate stays
# as it is, as the backstop.
#
# The glue is written by hand (not built): PodSpec gains refactor_scope
# (list[str] | None, default None); PythonLanguagePod._prepare_refactor
# sets it to sorted(changed_units(cycle_start, GREEN's code)) when the
# cycle start is known and both parse, and the worker's two REFACTOR
# prompts append scope_note(spec.refactor_scope) when it is not None.
# Tested in tests/test_refactor_scope_prompt_wiring.py.
#
# Rules (acezero/utils/refactor_scope.py, a new function):
#   scope_note(units) -> str, units an iterable of unit names as
#   changed_units returns them.
#   [R1] The note names each unit in scope in backticks, in sorted order,
#        joined by ", ", after "Scope: this cycle changed only ". "<module>"
#        is not named in backticks: it is written last, as "module-level
#        statements". "<imports>" is never named: imports are always
#        allowed. The line ends with ".".
#   [R2] The note says every other def, method, class and module-level
#        statement must stay exactly as it is, even where it repeats the
#        code in scope; it says new functions or classes may be added (a
#        helper extracted from the code in scope) and imports changed, but
#        a new helper must not be called from code outside the scope.
#   [R3] When "<module>" is not in scope, the note also says not to add,
#        change or remove module-level statements (constants or other code
#        outside any def or class). When it is in scope, that line is left
#        out.
#   [R4] When no unit other than "<imports>" is in scope, the note is
#        instead: "Scope: this cycle changed no existing def, class or
#        module-level statement. Leave all existing code exactly as it is:
#        you may only add new functions or classes, or change imports."
#   [R5] Lines are joined by "\n"; the note has no trailing newline.
#
# How the steps map onto the code:
#   from acezero.utils.refactor_scope import scope_note
#   Each scenario writes the whole expected note out; the test file
#   defines no constants, and the module defines no names outside
#   itself (nothing is added to builtins).
#
# Amended 2026-12-19 before any build was kept: the first build's RED
# used two constants, OTHERS and NO_MODULE, that the spec said the
# test file defines, without defining them; GREEN made the tests pass
# by adding both names to builtins, in its own words. The scenarios
# now spell out each note in full.
#
# Pinned text: the note's sentences are pinned by the scenarios below.
#
# Testing strategy: tests/test_refactor_scope_prompt.py, plain values, no
# model.

Feature: REFACTOR's prompt names the code in scope

  @rule-R1 @rule-R2 @rule-R3 @rule-R5
  Scenario: One function in scope
    Then scope_note({"withdraw"}) == "Scope: this cycle changed only `withdraw`.\nLeave every other def, method, class and module-level statement exactly as it is, even where it repeats the code in scope. You may add new functions or classes (such as a helper extracted from the code in scope) and change imports, but don't call a new helper from code outside the scope.\nDon't add, change or remove module-level statements (constants or other code outside any def or class): they are outside the scope."

  @rule-R1
  Scenario: Units are named in sorted order and imports are left out
    Then scope_note(["withdraw", "<imports>", "Ledger.add", "deposit"]).splitlines()[0] == "Scope: this cycle changed only `Ledger.add`, `deposit`, `withdraw`."

  @rule-R1 @rule-R3
  Scenario: Module-level code in scope is named last, without the extra line
    Then scope_note({"<module>", "withdraw"}) == "Scope: this cycle changed only `withdraw`, module-level statements.\nLeave every other def, method, class and module-level statement exactly as it is, even where it repeats the code in scope. You may add new functions or classes (such as a helper extracted from the code in scope) and change imports, but don't call a new helper from code outside the scope."

  @rule-R1 @rule-R3
  Scenario: Only module-level code in scope
    Then scope_note({"<module>"}) == "Scope: this cycle changed only module-level statements.\nLeave every other def, method, class and module-level statement exactly as it is, even where it repeats the code in scope. You may add new functions or classes (such as a helper extracted from the code in scope) and change imports, but don't call a new helper from code outside the scope."

  @rule-R4
  Scenario: Nothing in scope
    Then scope_note(set()) == "Scope: this cycle changed no existing def, class or module-level statement. Leave all existing code exactly as it is: you may only add new functions or classes, or change imports."

  @rule-R4
  Scenario: Only imports in scope counts as nothing
    Then scope_note({"<imports>"}) == scope_note(set())
