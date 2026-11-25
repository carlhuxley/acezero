# Not built yet. To build:
#   ace tdd --feature features/star_import_resolver.feature \
#           --impl acezero/utils/star_import_resolver.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: PythonLanguagePod._ensure_test_import
# (acezero/agents/python_language_pod.py) prepends `from <module> import *` to a
# generated test that doesn't import the module under test. It runs at RED,
# when the module may not exist yet, so a star import is a reasonable
# stopgap. But nothing removes it afterwards: tests/test_contract_entrypoint.py
# shipped with both the star import and a later explicit
# `from ... import scaffold_module`, and the pre-commit ruff hook blocked the
# commit (F403/F405). sample-backend's tests/test_worker_daemon.py and
# test_worker_daemon_main.py carry the same line.
#
# resolve_star_import(test_source: str, module_name: str, module_source: str) -> str
#   Replaces `from <module_name> import *` in test_source with an explicit
#   `from <module_name> import a, b, c` naming exactly the names the star
#   import was supplying to the test. Pure and deterministic: no LLM, no
#   file I/O, no imports executed.
#
# The invariant is behavioral equivalence with the star import:
#   - Names the star import exports: the literal strings in a top-level
#     `__all__ = [...]` / `(...)` if module_source has one; otherwise every
#     top-level binding in module_source (def, async def, class, import /
#     from-import aliases, Assign / AnnAssign Name targets) not starting
#     with "_".
#   - Names the test needs from it: names test_source reads that are not
#     bound in any scope that encloses the read and are not builtins.
#     Suggested approach: the stdlib `symtable` module, collecting names
#     that are global in some scope but not assigned at module scope.
#   - The import lists the intersection, sorted alphabetically, on the
#     star import's own line. Only that one star line is changed.
#
# A star import copies values just like an explicit import, so module
# state read through it is equally stale before and after; that is
# unchanged by design (module_tdd_builder._qualify handles live state
# separately).
#
# Out of scope (follow-up): calling this from PythonLanguagePod after each
# passing GREEN, with the module's current source, before the test file is
# written back to the project.
#
# Import as: from acezero.utils.star_import_resolver import resolve_star_import

Feature: Replace the RED-phase star import with explicit names after GREEN
  As the Python language pod
  I want the stopgap `from <module> import *` in generated tests resolved to explicit names
  So that generated tests pass the repo's linters without changing what they import

  Background:
    Given module_name "src.pkg.mod"
    And module_source "import json\n\nLIMIT = 3\n_cache = {}\n\ndef load():\n    pass\n\nclass Store:\n    pass\n"

  Scenario: Star import becomes an explicit import of the names the test uses
    Given test_source "from src.pkg.mod import *\nimport pytest\n\ndef test_a():\n    assert load() is None\n    assert LIMIT == 3\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the result is "from src.pkg.mod import LIMIT, load\nimport pytest\n\ndef test_a():\n    assert load() is None\n    assert LIMIT == 3\n"

  Scenario: Names bound in the test are not imported
    Given test_source "from src.pkg.mod import *\n\ndef test_a():\n    LIMIT = 9\n    assert LIMIT == 9\n    assert Store()\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the first line of the result is "from src.pkg.mod import Store"

  Scenario: Builtins are not imported
    Given test_source "from src.pkg.mod import *\n\ndef test_a():\n    assert len([load()]) == 1\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the first line of the result is "from src.pkg.mod import load"

  Scenario: Underscore names are not imported, as the star import never supplied them
    Given test_source "from src.pkg.mod import *\n\ndef test_a():\n    assert _cache == {}\n    assert load() is None\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the first line of the result is "from src.pkg.mod import load"

  Scenario: Names the module imports are re-exported, as the star import supplied them
    Given test_source "from src.pkg.mod import *\n\ndef test_a():\n    assert json.loads('1') == 1\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the first line of the result is "from src.pkg.mod import json"

  Scenario: __all__ decides what the star import exported
    Given module_source "__all__ = ['load']\n\ndef load():\n    pass\n\ndef helper():\n    pass\n"
    And test_source "from src.pkg.mod import *\n\ndef test_a():\n    assert load() is None\n    assert helper() is None\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the first line of the result is "from src.pkg.mod import load"

  Scenario: A star import supplying nothing is removed
    Given test_source "from src.pkg.mod import *\nfrom src.pkg.mod import load\n\ndef test_a():\n    assert load() is None\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the result is "from src.pkg.mod import load\n\ndef test_a():\n    assert load() is None\n"

  Scenario: Names already imported explicitly are not imported twice
    Given test_source "from src.pkg.mod import *\nfrom src.pkg.mod import load\n\ndef test_a():\n    assert load() is None\n    assert Store()\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the first line of the result is "from src.pkg.mod import Store"
    And the second line of the result is "from src.pkg.mod import load"

  Scenario: Star imports of other modules are left alone
    Given test_source "from os.path import *\n\ndef test_a():\n    assert join('a', 'b')\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the result equals test_source unchanged

  Scenario: The rewrite is idempotent
    Given test_source "from src.pkg.mod import *\n\ndef test_a():\n    assert load() is None\n"
    When resolve_star_import is applied twice
    Then the second result equals the first result

  Scenario: Unparseable input is returned unchanged
    Given test_source "from src.pkg.mod import *\n\ndef test_a(:\n"
    When resolve_star_import(test_source, module_name, module_source) is called
    Then the result equals test_source unchanged
    And calling it with a test_source that parses and module_source "def broken(:\n" also returns test_source unchanged
