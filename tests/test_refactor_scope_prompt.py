# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.refactor_scope import scope_note


def test_scope_note_for_withdraw_names_out_of_scope_code():
    assert scope_note({"withdraw"}) == "Scope: this cycle changed only `withdraw`.\nLeave every other def, method, class and module-level statement exactly as it is, even where it repeats the code in scope. You may add new functions or classes (such as a helper extracted from the code in scope) and change imports, but don't call a new helper from code outside the scope.\nDon't add, change or remove module-level statements (constants or other code outside any def or class): they are outside the scope."


def test_scope_note_sorts_units_and_omits_imports():
    assert scope_note(["withdraw", "<imports>", "Ledger.add", "deposit"]).splitlines()[0] == "Scope: this cycle changed only `Ledger.add`, `deposit`, `withdraw`."


def test_scope_note_names_module_statements_after_function_units():
    assert scope_note({"<module>", "withdraw"}) == "Scope: this cycle changed only `withdraw`, module-level statements.\nLeave every other def, method, class and module-level statement exactly as it is, even where it repeats the code in scope. You may add new functions or classes (such as a helper extracted from the code in scope) and change imports, but don't call a new helper from code outside the scope."


def test_scope_note_for_only_module_level_code():
    assert scope_note({"<module>"}) == "Scope: this cycle changed only module-level statements.\nLeave every other def, method, class and module-level statement exactly as it is, even where it repeats the code in scope. You may add new functions or classes (such as a helper extracted from the code in scope) and change imports, but don't call a new helper from code outside the scope."


def test_scope_note_for_empty_scope_allows_only_new_definitions_and_imports():
    assert scope_note(set()) == "Scope: this cycle changed no existing def, class or module-level statement. Leave all existing code exactly as it is: you may only add new functions or classes, or change imports."


def test_scope_note_for_imports_only_matches_empty_scope():
    assert scope_note({"<imports>"}) == scope_note(set())
