# Built via `ace tdd --impl acezero/utils/patcher.py` in the package sandbox
# layout. Real failure this addresses: a build with a second target in
# another package (`--edit`), where every multi-file GREEN failed with
# "patch referenced file(s) not in the target set: <its basename>" --
# in package layout the target keys are project-relative paths, and the
# model wrote the bare basename despite the prompt listing the full key.
#
# apply_multi_file_patch(files, patch_text, *, validate_python=True,
#   fuzzy_threshold=0.85, protected_shapes=None, default_file=None)
#   -> MultiFilePatchResult(success, patched, error, blocks_applied)
# `patched` is keyed by the canonical keys of `files`, never by an alias.
# Import it as `from acezero.utils.patcher import apply_multi_file_patch`.

Feature: A "### FILE:" marker naming a target's bare basename resolves to that target
  As the multi-file GREEN phase
  I want "### FILE: gate.py" to mean "acezero/core/curator/gate.py" when that is unambiguous
  So that a correct coordinated edit isn't rejected over a path-spelling slip

  Background:
    Given files {"acezero/agents/runner.py": "def run():\n    return 1\n", "acezero/core/curator/gate.py": "X = 1\n"}

  Scenario: A unique basename marker resolves to its full key
    Given a patch "### FILE: gate.py" whose block replaces "X = 1" with "X = 2"
    When apply_multi_file_patch(files, patch) is called
    Then the result's success is true
    And the result's patched["acezero/core/curator/gate.py"] contains "X = 2"
    And "gate.py" is not a key of the result's patched

  Scenario: Exact keys still work unchanged
    Given a patch "### FILE: acezero/core/curator/gate.py" whose block replaces "X = 1" with "X = 2"
    When apply_multi_file_patch(files, patch) is called
    Then the result's success is true
    And the result's patched["acezero/core/curator/gate.py"] contains "X = 2"

  Scenario: An ambiguous basename is an error naming every candidate
    Given files {"src/a/module.py": "A = 1\n", "src/b/module.py": "B = 1\n"}
    And a patch "### FILE: module.py" whose block replaces "A = 1" with "A = 2"
    When apply_multi_file_patch(files, patch) is called
    Then the result's success is false
    And the result's error contains "src/a/module.py"
    And the result's error contains "src/b/module.py"

  Scenario: A basename and its full key in one patch merge into one file's blocks
    Given a patch with a "### FILE: acezero/agents/runner.py" section replacing "    return 1" with "    return 2"
    And a "### FILE: runner.py" section replacing "def run():" with "def run() -> int:"
    When apply_multi_file_patch(files, patch) is called
    Then the result's success is true
    And the result's patched["acezero/agents/runner.py"] contains "def run() -> int:" and "return 2"
    And the result's blocks_applied is 2

  Scenario: A name matching no target's basename is still rejected
    Given a patch "### FILE: unknown.py" with one block
    When apply_multi_file_patch(files, patch) is called
    Then the result's success is false
    And the result's error contains "not in the target set"
