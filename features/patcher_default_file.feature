# Built via `ace tdd --impl acezero/utils/patcher.py` in the package sandbox
# layout (#81). Real failure this addresses: in the first `ace tdd --edit`
# run, 3/10 GREEN attempts failed with "no '### FILE: <name>' sections with
# SEARCH/REPLACE blocks found in the response" -- the model answered with
# perfectly good SEARCH/REPLACE blocks for the primary module but omitted
# the per-file markers, and multi-file GREEN has no whole-file fallback.
#
# apply_multi_file_patch(files, patch_text, *, validate_python=True,
#   fuzzy_threshold=0.85, protected_shapes=None, default_file=None)
#   -> MultiFilePatchResult(success, patched, error, blocks_applied)
# `files` maps "path as named in ### FILE: markers" -> current content.
# Import it as `from acezero.utils.patcher import apply_multi_file_patch`.

Feature: Unmarked SEARCH/REPLACE blocks fall back to a default file
  As the multi-file GREEN phase
  I want a response that omits every "### FILE:" marker to still apply to the primary file
  So that a correct single-file edit isn't thrown away for a formatting slip

  Background:
    Given files {"src/a.py": "def f():\n    return 1\n", "src/b.py": "X = 1\n"}
    And an unmarked patch text that is one plain SEARCH/REPLACE block replacing "    return 1" with "    return 2", with no "### FILE:" line anywhere

  Scenario: Unmarked blocks apply to default_file
    When apply_multi_file_patch(files, unmarked patch, default_file="src/a.py") is called
    Then the result's success is true
    And the result's patched["src/a.py"] contains "return 2"
    And the result's patched["src/b.py"] is "X = 1\n" unchanged
    And the result's blocks_applied is 1

  Scenario: Without default_file the existing error is unchanged
    When apply_multi_file_patch(files, unmarked patch) is called with no default_file
    Then the result's success is false
    And the result's error contains "no '### FILE: <name>' sections"

  Scenario: A default_file that is not in files is an error, not a silent no-op
    When apply_multi_file_patch(files, unmarked patch, default_file="src/c.py") is called
    Then the result's success is false
    And the result's error contains "src/c.py"

  Scenario: Text with no SEARCH/REPLACE blocks at all still fails even with default_file
    When apply_multi_file_patch(files, "I could not produce a patch.", default_file="src/a.py") is called
    Then the result's success is false

  Scenario: Marked patches ignore default_file entirely
    Given a marked patch "### FILE: src/b.py" whose block replaces "X = 1" with "X = 2"
    When apply_multi_file_patch(files, marked patch, default_file="src/a.py") is called
    Then the result's success is true
    And the result's patched["src/b.py"] contains "X = 2"
    And the result's patched["src/a.py"] contains "return 1"

  Scenario: The fallback still enforces Python validation on the default file
    Given an unmarked block replacing "    return 1" with "    return (" (a syntax error)
    When apply_multi_file_patch(files, that patch, default_file="src/a.py") is called
    Then the result's success is false
