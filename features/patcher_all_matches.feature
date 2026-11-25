# Issue #113, part 3. Built 10 of 10 (2026-11-14, two runs, $0.23 in all;
# the first run's tests parsed patch text, so the spec now says how tests
# build blocks). This spec's first commit also updated
# tests/test_patcher_ambiguous_locations.py::
# test_ambiguous_error_message_is_laid_out_exactly_as_specified by hand to
# expect the [R3] hint line. Review: dropped a no-op start/end slice in the
# '### ALL' branch. Rebuild with:
#   ace tdd --feature features/patcher_all_matches.feature
#     --impl acezero/utils/patcher.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Let a SEARCH/REPLACE block say "change every exact match", for an edit
# that belongs at several identical places.
#
# Today (checked 2026-11-14), acezero/utils/patcher.py:
# - _apply_one_block applies a block once. When the SEARCH text occurs
#   more than once it raises the ambiguous error (_ambiguous_error), which
#   lists each match's line and enclosing def or class and suggests adding
#   context or a '### IN: <name>' marker (parsed by _IN_MARKER_RE in
#   parse_search_replace_blocks) to search inside one def or class.
# - Nothing helps when the change belongs at every match and the matches
#   are identical and inside the same def. Real failure: features/
#   dependency_policy.feature [R6] has to change both
#   `check_contract_consistency(contract, context)` calls in
#   ModuleArchitect.generate_module_contract. Across two runs, 6 scenario
#   builds and 18 GREEN attempts, most attempts failed as ambiguous and no
#   scenario passed.
# - The single-file patch prompt (WorkerAgent._patch_prompt) does not
#   mention '### IN'; GREEN learns it from the ambiguous error alone, and
#   it will learn '### ALL' the same way.
#
# acezero/utils/patcher.py:
#   [R1] SearchReplaceBlock gains a field `all_matches: bool = False` after
#        `scope`. parse_search_replace_blocks sets it True for a block when
#        the line just before its "<<<<<<< SEARCH" (blank lines between are
#        allowed) is "### ALL", with any spaces or tabs around "###" and
#        "ALL", the same way it finds '### IN: <name>'. The marker applies
#        only to the block right after it. '### ALL' and '### IN' are not
#        combined: a block has one or the other.
#   [R2] A block with all_matches=True replaces every non-overlapping exact
#        occurrence of its SEARCH text with its REPLACE text, left to right,
#        as str.replace does. It needs at least one exact occurrence and
#        never matches fuzzily; with none it raises PatchError, exactly:
#          f"{label}: SEARCH text after '### ALL' not found exactly ('### ALL' "
#          f"never matches fuzzily). Copy the SEARCH text verbatim from the "
#          f"current file. SEARCH was:\n{block.search}"
#        The message ends with block.search exactly as it is; nothing is
#        appended to it, whether or not it ends in a newline. It works
#        wherever blocks are applied: apply_search_replace_blocks,
#        apply_patch and apply_multi_file_patch. A block built with both
#        all_matches=True and a scope (only possible by constructing it
#        directly) is not applied; it raises PatchError, exactly:
#          f"{label}: '### ALL' and '### IN' cannot be combined on one block"
#   [R3] The unscoped ambiguous error (_ambiguous_error) gains one line,
#        after the '### IN' line and before the SEARCH text:
#          "Or, if every match should change the same way, put '### ALL' on the line before <<<<<<< SEARCH instead.\n"
#        The scoped ambiguous error (in _apply_scoped_block) is unchanged
#        (until part 2's R7).
#   [R4] Nothing else changes: blocks without '### ALL' are applied, matched
#        and reported exactly as today, '### IN' works as today, and no
#        other file changes.
#
# Tests use this module text (the _RUNNER fixture in
# tests/test_patcher_ambiguous_locations.py), copied into the new tests:
#   "class Runner:\n    def run_a(self):\n        result = go()\n"
#   "        return result\n\n    def run_b(self):\n        result = go()\n"
#   "        return result\n\n\nresult = go()\n"
# It has "        result = go()\n" twice (in Runner.run_a and Runner.run_b)
# and "result = go()\n" three times.
#
# Tests build blocks directly, e.g. SearchReplaceBlock(search="        result
# = go()\n", replace="x", all_matches=True), as
# tests/test_patcher_ambiguous_locations.py does, unless a scenario says the
# block comes from patch text. parse_search_replace_blocks drops the final
# newline of SEARCH: "<<<<<<< SEARCH\n        result = go()\n=======" gives
# search "        result = go()", so an error that ends with block.search
# then ends without a newline.
#
# Not in scope: the patch prompts in acezero/agents/worker_agent.py,
# combining '### ALL' with '### IN', and fuzzy matching for '### ALL'.
#
# Part 2 (spec 2026-11-21, #128 pass 2d): '### ALL' inside a scope.
# Real failure: the pod_phase_events R11 build (.ace/runs/
# pod_phase_events.20261121T110655Z.events.jsonl) had to change two
# identical "except Exception as exc: / self._record_usage(...) / return
# PhaseResult(...)" blocks, both inside PythonLanguagePod._run_green_impl,
# while the same lines also occur in run_red and _run_multi_file_green.
# GREEN scoped the block with "### IN: _run_green_impl"; the scoped
# ambiguous error then suggested '### IN' again, which cannot help when both
# matches are in the named def, and '### ALL' could not be scoped. Both
# attempts failed the same way and the scenario escalated.
# Today, parse_search_replace_blocks finds each marker only when it is the
# last line before "<<<<<<< SEARCH", so with both marker lines only the
# second is read: "### IN: f\n### ALL\n" gives all_matches=True, scope None
# (every match in the file changes), and "### ALL\n### IN: f\n" gives
# scope "f" and all_matches False.
# Before building, delete
# test_all_matches_with_runner_scope_raises_exact_combination_error (the R2 "cannot be
# combined" test) and test_scoped_runner_ambiguity_message_does_not_suggest_all_matches
# (R3's "does not suggest '### ALL'") from tests/test_patcher_all_matches.py
# by hand; R5-R7 replace those rules. Build:
#   ace tdd --feature features/patcher_all_matches.feature
#     --impl acezero/utils/patcher.py
#     --test tests/test_patcher_scoped_all.py
#     --scenario "'### IN' and '### ALL' together mark one block"
#     --scenario "'### ALL' inside a scope changes only the matches there"
#     --scenario "A scoped '### ALL' with no match in its scope is refused"
#     --scenario "The scoped ambiguous error offers '### ALL'"
#     --model openrouter/openai/gpt-6-luna-pro
#
#   [R5] When the two lines just before a block's "<<<<<<< SEARCH" (blank
#        lines allowed between and after them) are a '### IN: <name>' line
#        and a '### ALL' line, in either order, the block gets both
#        scope=<name> and all_matches=True. A marker line further back
#        still does not apply. This replaces R1's "a block has one or the
#        other" and R2's "cannot be combined" error.
#   [R6] A block with all_matches=True and a scope replaces, left to right,
#        every non-overlapping exact occurrence of its SEARCH text that
#        lies wholly inside the scope's def or class, and nothing outside
#        it. The scope is resolved as for any scoped block (full or short
#        name, and the same errors for an unknown, shared or redefined
#        name, patching nothing). No exact occurrence inside the scope
#        raises PatchError, exactly:
#          f"{label}: SEARCH text after '### ALL' not found exactly in {full_scope} ('### ALL' "
#          f"never matches fuzzily). Copy the SEARCH text verbatim from the "
#          f"current file. SEARCH was:\n{block.search}"
#        where full_scope is the scope's full dotted name. It works in
#        apply_search_replace_blocks, apply_patch and apply_multi_file_patch.
#   [R7] The scoped ambiguous error (several matches inside the scope)
#        replaces its line "Or put '### IN: <name>' (a name from the list
#        above) on the line before <<<<<<< SEARCH to search only inside that
#        def or class.\n" with:
#          f"Or, if every match in {full_scope} should change the same way, add a '### ALL' line next to the '### IN' line.\n"
#        Its first line, its location list, its "Include a line ..." line
#        and the SEARCH text after the hint are as today.
#   [R8] Unchanged: blocks with only '### ALL' or only '### IN', blocks
#        with neither, and the unscoped ambiguous error behave and read as
#        today.

Feature: A SEARCH/REPLACE block can change every exact match
  As GREEN editing a file where the same lines appear in several places
  I want to mark a block with '### ALL' to change every exact match at once
  So that an edit that belongs at identical places doesn't fail as ambiguous on every attempt

  @rule-R1
  Scenario: '### ALL' marks only the block right after it
    Given patch text with a '### ALL' line, a blank line, then a SEARCH/REPLACE block, followed by a second block with no marker
    When parse_search_replace_blocks parses it
    Then the first block has all_matches True and scope None
    And the second block has all_matches False

  @rule-R2
  Scenario: An '### ALL' block changes every exact match
    Given the Runner module text
    When apply_search_replace_blocks applies an all_matches block searching "        result = go()\n" and replacing it with "        result = stop()\n"
    Then both run_a and run_b now have "        result = stop()\n"
    And the module-level "result = go()\n" line is unchanged

  @rule-R2
  Scenario: An '### ALL' block with a single match changes it
    Given the Runner module text
    When apply_search_replace_blocks applies an all_matches block searching "    def run_a(self):\n" and replacing it with "    def run_first(self):\n"
    Then the result has "    def run_first(self):\n" and no "    def run_a(self):\n"

  @rule-R2
  Scenario: An '### ALL' block with no exact match fails without trying a fuzzy match
    Given the Runner module text
    When apply_search_replace_blocks applies an all_matches block, labelled "block 1/1", searching "        result = go( )\n"
    Then it raises PatchError "block 1/1: SEARCH text after '### ALL' not found exactly ('### ALL' never matches fuzzily). Copy the SEARCH text verbatim from the current file. SEARCH was:\n        result = go( )\n"

  @rule-R2
  Scenario: A parsed '### ALL' block's error ends with the SEARCH text as parsed
    Given the Runner module text
    When apply_search_replace_blocks applies the blocks parse_search_replace_blocks gives for "### ALL\n<<<<<<< SEARCH\n        result = go( )\n=======\n        result = stop()\n>>>>>>> REPLACE\n"
    Then it raises PatchError whose message is exactly "block 1/1: SEARCH text after '### ALL' not found exactly ('### ALL' never matches fuzzily). Copy the SEARCH text verbatim from the current file. SEARCH was:\n        result = go( )"

  # Superseded by part 2 (R5-R6): a block may have both all_matches and a
  # scope. Its test was deleted; "'### ALL' inside a scope changes only the
  # matches there" covers the case.

  @rule-R2
  Scenario: A multi-file patch honours '### ALL'
    Given files {"a.py": the Runner module text, "b.py": "X = 1\n"}
    When apply_multi_file_patch applies "### FILE: a.py\n### ALL\n<<<<<<< SEARCH\n        result = go()\n=======\n        result = stop()\n>>>>>>> REPLACE\n"
    Then it succeeds and a.py has "        result = stop()\n" in both run_a and run_b
    And b.py is unchanged

  @rule-R3
  Scenario: The unscoped ambiguous error suggests '### ALL'
    Given the Runner module text
    When apply_search_replace_blocks applies a block with no marker searching "        result = go()\n"
    Then it raises PatchError whose message is exactly "block 1/1: SEARCH text matches 2 locations in the file (ambiguous) -- narrow it with more surrounding context so it matches exactly once:\n  line 3, in Runner.run_a\n  line 7, in Runner.run_b\nInclude a line that only the intended location has, such as its enclosing def line.\nOr put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\nOr, if every match should change the same way, put '### ALL' on the line before <<<<<<< SEARCH instead.\n        result = go()\n"

  # Superseded by part 2 (R7): the scoped ambiguous error now offers
  # '### ALL'. Its test was deleted; "The scoped ambiguous error offers
  # '### ALL'" covers the case.

  @rule-R4
  Scenario: Blocks without '### ALL' behave as today
    Given the Runner module text
    When apply_search_replace_blocks applies a block with scope "Runner.run_b" searching "        result = go()\n" and replacing it with "        result = stop()\n"
    Then only run_b has "        result = stop()\n"
    And a block with no marker searching "    def run_a(self):\n" changes that one line

  # --- Part 2: '### ALL' inside a scope ---------------------------------
  # These use this text, copied into tests/test_patcher_scoped_all.py:
  #   "class Runner:\n    def run_a(self):\n        x = 1\n        x = 1\n"
  #   "        return x\n\n    def run_b(self):\n        x = 1\n"
  #   "        return x\n"
  # "        x = 1\n" occurs twice in Runner.run_a and once in Runner.run_b.

  @rule-R5
  Scenario: '### IN' and '### ALL' together mark one block
    When parse_search_replace_blocks parses "### IN: run_a\n### ALL\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n"
    Then the result is [SearchReplaceBlock(search="a", replace="b", scope="run_a", all_matches=True)]
    And "### ALL\n\n### IN: run_a\n\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n" gives the same result
    And "### ALL\nx = 1\n### IN: run_a\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n" gives scope "run_a" and all_matches False

  @rule-R6
  Scenario: '### ALL' inside a scope changes only the matches there
    When apply_patch(text, "### IN: run_a\n### ALL\n<<<<<<< SEARCH\n        x = 1\n=======\n        x = 2\n>>>>>>> REPLACE\n") is called
    Then it succeeds and its code is "class Runner:\n    def run_a(self):\n        x = 2\n        x = 2\n        return x\n\n    def run_b(self):\n        x = 1\n        return x\n"
    And with the two marker lines in the other order the code is the same
    And apply_multi_file_patch({"a.py": text}, "### FILE: a.py\n" + the same patch text) gives a.py the same code

  @rule-R6
  Scenario: A scoped '### ALL' with no match in its scope is refused
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        return 1\n", replace="x", scope="run_b", all_matches=True)]) is called
    Then a PatchError is raised with message "block 1/1: SEARCH text after '### ALL' not found exactly in Runner.run_b ('### ALL' never matches fuzzily). Copy the SEARCH text verbatim from the current file. SEARCH was:\n        return 1\n"
    And with scope "run_c" instead, the error contains "no def or class run_c in the file"

  @rule-R7 @rule-R8
  Scenario: The scoped ambiguous error offers '### ALL'
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        x = 1\n", replace="        x = 2\n", scope="run_a")]) is called
    Then a PatchError is raised whose first line is "block 1/1: SEARCH text matches 2 locations in Runner.run_a (ambiguous) -- narrow it with more surrounding context so it matches exactly once:"
    And its message contains "Or, if every match in Runner.run_a should change the same way, add a '### ALL' line next to the '### IN' line.\n"
    And its message does not contain "Or put '### IN: <name>'"
    And with no scope, the error still contains "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n" and "Or, if every match should change the same way, put '### ALL' on the line before <<<<<<< SEARCH instead.\n"
