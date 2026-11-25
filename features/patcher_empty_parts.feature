# Issue #120. Build with:
#   ace tdd --feature features/patcher_empty_parts.feature
#     --impl acezero/utils/patcher.py
#     --test tests/test_patcher_empty_parts.py
#     --model openrouter/openai/gpt-6-luna-pro
#
#   First run (2026-11-15, $0.10): 6 of 6 (2 built, 4 already satisfied),
#   but the new pattern also ended a part at a marker in the middle of a
#   line (a REPLACE line holding ">>>>>>> REPLACE" in a string was cut
#   there); [R5] and its scenario were added and built with --skip-passed
#   (1 of 1, $0.02: the markers are anchored to the start of a line).
#   Review: no hand changes; CRLF and two deletions in a row also parse.
#
# A SEARCH/REPLACE block that deletes code (nothing between "=======" and
# ">>>>>>> REPLACE") is one block that deletes its SEARCH text.
#
# Today (checked 2026-11-15 at an earlier commit), acezero/utils/patcher.py parses
# blocks with
#   _BLOCK_RE = re.compile(
#       r"<<<<<<<\s*SEARCH\s*\r?\n(.*?)\r?\n=======\s*\r?\n(.*?)\r?\n>>>>>>>\s*REPLACE",
#       re.DOTALL,
#   )
# which needs a newline between the REPLACE text and ">>>>>>> REPLACE".
# An empty REPLACE does not end there; the lazy DOTALL match runs on to the
# next block's ">>>>>>> REPLACE", so the deletion's replace becomes
# ">>>>>>> REPLACE\n\n<<<<<<< SEARCH\n<next search>\n=======\n<next replace>"
# and the next block disappears. apply_patch then fails with "patched
# module has a syntax error", and a deletion that is the only block gives
# "no SEARCH/REPLACE blocks found in the response". An empty SEARCH
# misparses the same way. On #118 step 2 (2026-11-15) GREEN failed 3 runs
# of 3 because of this.
#
# parse_search_replace_blocks drops the final newline of SEARCH and of
# REPLACE: "<<<<<<< SEARCH\nfoo\n=======\nbar\n>>>>>>> REPLACE" gives
# search "foo" and replace "bar". So a deletion of a whole line is written
# with SEARCH "x = 1\n" ending in its newline only when the block's SEARCH
# part ends in a blank line. Blank lines at the start of a SEARCH or
# REPLACE part are dropped too (the "\s*" after the marker); that stays as
# it is. Tests compare the patched text exactly.
#
# Tests build blocks from patch text with parse_search_replace_blocks,
# apply_patch(original, patch_text) or
# apply_multi_file_patch(files, patch_text), all importable from
# acezero.utils.patcher, as tests/test_patcher.py does. Patch text in the
# scenarios is shown with real newlines.
#
# Rules:
#   [R1] A block whose REPLACE part is empty ("=======" then, on the next
#        line, ">>>>>>> REPLACE") parses as one SearchReplaceBlock with
#        replace "" and its own search, and the block after it parses as
#        its own block, unchanged. Applying it removes its SEARCH text.
#   [R2] A block whose SEARCH part is empty ("<<<<<<< SEARCH" then, on the
#        next line, "=======") parses as one SearchReplaceBlock with
#        search "" and its own replace, and does not absorb the block after
#        it. Applying such a block is unchanged from today's handling of
#        search "" (it fails; this spec does not give it a meaning).
#   [R3] Deletions work in a multi-file patch ("### FILE: <name>"
#        sections) the same way.
#   [R4] Blocks with non-empty SEARCH and REPLACE parse exactly as today:
#        the same search and replace text, including the dropped final
#        newline, the same '### IN' and '### ALL' markers, and the same
#        "no SEARCH/REPLACE blocks found in the response" error when the
#        text has no complete block.
#   [R5] "=======" and ">>>>>>> REPLACE" end a part only at the start of a
#        line. Text such as `b = "done >>>>>>> REPLACE later"` or
#        `title = 1  # =======` inside a SEARCH or REPLACE part is kept as
#        part of the text, as it is today.

Feature: SEARCH/REPLACE blocks that delete code
  As GREEN editing an existing file
  I want a block with an empty REPLACE to delete its SEARCH text
  So that a patch can remove code without corrupting the blocks after it

  @rule-R1
  Scenario: A deletion block followed by another block parses as two blocks
    Given the patch text
      """
      <<<<<<< SEARCH
      OLD = 1
      =======
      >>>>>>> REPLACE

      <<<<<<< SEARCH
      x = load()
      =======
      x = fetch()
      >>>>>>> REPLACE
      """
    When parse_search_replace_blocks is called with it
    Then it returns exactly two blocks
    And the first has search "OLD = 1" and replace ""
    And the second has search "x = load()" and replace "x = fetch()"

  @rule-R1
  Scenario: A deletion and an edit apply together
    Given the module text "import os\nOLD = 1\n\nx = load()\n"
    And the patch text
      """
      <<<<<<< SEARCH
      OLD = 1

      =======
      >>>>>>> REPLACE

      <<<<<<< SEARCH
      x = load()
      =======
      x = fetch()
      >>>>>>> REPLACE
      """
    When apply_patch is called with the module text and the patch text
    Then the result's success is True
    And its code is exactly "import os\n\nx = fetch()\n"
    And its blocks_applied is 2

  @rule-R1
  Scenario: A patch whose only block is a deletion applies
    Given the module text "def keep():\n    return 1\n\n\ndef drop():\n    return 2\n"
    And the patch text
      """
      <<<<<<< SEARCH
      def drop():
          return 2

      =======
      >>>>>>> REPLACE
      """
    When apply_patch is called with the module text and the patch text
    Then the result's success is True
    And its code is exactly "def keep():\n    return 1\n\n\n"

  @rule-R2
  Scenario: An empty SEARCH does not absorb the next block
    Given the patch text
      """
      <<<<<<< SEARCH
      =======
      NEW = 2
      >>>>>>> REPLACE

      <<<<<<< SEARCH
      x = load()
      =======
      x = fetch()
      >>>>>>> REPLACE
      """
    When parse_search_replace_blocks is called with it
    Then it returns exactly two blocks
    And the first has search "" and replace "NEW = 2"
    And the second has search "x = load()" and replace "x = fetch()"

  @rule-R3
  Scenario: A deletion works in a multi-file patch
    Given the files {"a.py": "A = 1\nB = 2\n", "b.py": "C = 3\n"}
    And the patch text
      """
      ### FILE: a.py
      <<<<<<< SEARCH
      B = 2

      =======
      >>>>>>> REPLACE
      ### FILE: b.py
      <<<<<<< SEARCH
      C = 3
      =======
      C = 4
      >>>>>>> REPLACE
      """
    When apply_multi_file_patch is called with the files and the patch text
    Then the result's success is True
    And its patched is exactly {"a.py": "A = 1\n", "b.py": "C = 4\n"}

  @rule-R4
  Scenario: Ordinary blocks parse as before
    Given the patch text
      """
      ### IN: run
      <<<<<<< SEARCH
          result = go()
      =======
          result = stop()
      >>>>>>> REPLACE

      ### ALL
      <<<<<<< SEARCH
      a = 1
      b = 2
      =======
      a = 3
      >>>>>>> REPLACE
      """
    When parse_search_replace_blocks is called with it
    Then it returns exactly two blocks
    And the first has search "    result = go()", replace "    result = stop()", scope "run" and all_matches False
    And the second has search "a = 1\nb = 2", replace "a = 3", scope None and all_matches True
    And apply_patch("x = 1\n", "<<<<<<< SEARCH\nx = 1\n>>>>>>> REPLACE") has success False and error "no SEARCH/REPLACE blocks found in the response"

  @rule-R5
  Scenario: Markers inside a line are text
    Given the patch text
      """
      <<<<<<< SEARCH
      title = 1  # =======
      a = 1
      =======
      b = "done >>>>>>> REPLACE later"
      >>>>>>> REPLACE
      """
    When parse_search_replace_blocks is called with it
    Then it returns exactly one block
    And it has search "title = 1  # =======\na = 1" and replace "b = \"done >>>>>>> REPLACE later\""
