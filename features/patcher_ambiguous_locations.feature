# Built via:
#   ace tdd --feature features/patcher_ambiguous_locations.feature \
#           --impl acezero/utils/patcher.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: the iterative_tdd_runner_scenario_filter
# build lost 9 of 15 cycles (4-12) to "SEARCH text matches 2 locations in
# the file (ambiguous) -- narrow it with more surrounding context". The
# model's anchors (`result = runner.run(spec)` ..., the project-root check
# in acezero/cli/main.py) each appear in more than one function, and the error
# never said where, so every retry guessed again. Multi-file GREEN has no
# whole-file fallback, so each miss cost the cycle.
#
# Change, in acezero/utils/patcher.py only, pure and deterministic:
#   _ambiguous_error lists every exact match of the SEARCH text, in file
#   order, one per line, after the existing first line:
#
#     <label>: SEARCH text matches <N> locations in the file (ambiguous) -- narrow it with more surrounding context so it matches exactly once:
#       line <L>, in <qualname>
#       line <L>, in <qualname>
#     Include a line that only the intended location has, such as its enclosing def line.
#     Or put '### IN: <name>' ... (added by part 2's [R6])
#     <the SEARCH text, unchanged>
#
#   - <L> is the 1-based line on which that match starts. Matches are
#     found the way str.count counts them: non-overlapping, left to right.
#   - <qualname> is the dotted chain of class/def/async def names that
#     enclose line L (innermost last, e.g. "IterativeTDDRunner._run_gherkin_driven"),
#     taken from ast.parse of the text being patched using lineno/end_lineno.
#     A match outside any def or class reads "line <L>, at module level".
#   - When the text being patched does not parse as Python (a non-.py file,
#     or a file an earlier block left broken), each line is just
#     "line <L>" with no ", in ..." part. Never raise from building the
#     message.
#   - The first line is unchanged, so existing checks for "ambiguous" and
#     "matches 2 locations" keep passing.
#   - _apply_one_block passes the text being patched to _ambiguous_error;
#     nothing else in the patcher changes.
#
# Existing tests in tests/test_patcher.py and tests/test_patcher_*.py must
# keep passing.
#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-11-11): a block can name the def or class it edits.
#
# Built 2026-11-12 (13 of 13; [R6] after a spec fix).
#
# Today (checked 2026-11-11): saying where each match is (part 1) did not
# stop the misses. Both pre_build_check builds lost GREEN attempts to
# "acezero/agents/iterative_tdd_runner.py: block 4/6: SEARCH text matches 2
# locations", the same lines in _run_gherkin_driven and _run_planner_driven,
# after part 1 had shipped. A block can only pick its location by text, so
# in a file with repeated code the model must guess an anchor long enough
# to be unique. The patcher already knows each def's dotted name and lines
# (_ambiguous_locations); a block cannot use them.
#
# acezero/utils/patcher.py, pure, stdlib only (ast, difflib, re):
#   [R1] SearchReplaceBlock gains `scope: str | None = None` (last field,
#        so SearchReplaceBlock(search=..., replace=...) still works). In
#        parse_search_replace_blocks, a line "### IN: <name>" (spaces and
#        tabs allowed around the parts, as for "### FILE:") followed by a
#        block's "<<<<<<< SEARCH" line, with only blank lines between, sets
#        that block's scope to <name>. It scopes that one block only. Blocks
#        without it have scope None and behave exactly as today. The
#        "### IN:" line is never part of any block's SEARCH or REPLACE text.
#   [R2] A block with a scope is matched only inside the def or class its
#        scope names: the dotted chain of class/def/async def names, as in
#        part 1's "line <L>, in <qualname>", found by ast.parse of the text
#        being patched (after earlier blocks), spanning lines
#        lineno..end_lineno of that node (from part 5, [R12], the region
#        starts at its first decorator instead).
#        Inside that region: one exact match is replaced there; several
#        raise the ambiguous error, counting and listing only the matches
#        in the region, with "in the file" in its first line replaced by
#        "in <scope>"; none falls back to the fuzzy match, searching only
#        windows inside the region. When that fails too, the not-found error
#        says "not found in <scope>" instead of "not found in the current
#        file", and, if the SEARCH text occurs exactly elsewhere in the
#        file, adds "It does occur outside <scope>:\n" and those matches
#        in part 1's "  line <L>, in <qualname>\n" form.
#   [R3] A scope that cannot be used raises PatchError and patches nothing:
#        - no def or class has that dotted name:
#          "<label>: no def or class <scope> in the file. It has:\n" + outline(text)
#        - several do (a redefinition):
#          "<label>: <scope> names <N> definitions, at lines <L1>, <L2> -- it must name exactly one"
#        - the text does not parse as Python:
#          "<label>: cannot find <scope>: the file does not parse as Python"
#   [R4] outline(source: str) -> str, public: one line per class, def and
#        async def, in file order, each "<kind> <name>  (lines <start>-<end>)\n"
#        with kind "class", "def" or "async def", start/end the node's
#        lineno/end_lineno (from part 5, [R12], start is the first
#        decorator's line), indented two spaces per enclosing class or def.
#        "" when source does not parse or has none. Never raises.
#   [R5] apply_multi_file_patch honours scopes: a "### IN:" line inside a
#        "### FILE:" section scopes the block after it in that file, and an
#        error is prefixed with the file name as today.
#   [R6] The ambiguous error (scoped or not) adds, right after its
#        "Include a line that only the intended location has, ..." line:
#        "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n"
#        Its first line and its final SEARCH text are unchanged. Both
#        places that build it get the line: _ambiguous_error (unscoped)
#        and the scoped ambiguous error in _apply_scoped_block.
#        This changes part 1's layout: the line goes between "Include a
#        line ..." and the SEARCH text. Part 1's exact-layout test,
#        test_ambiguous_error_message_is_laid_out_exactly_as_specified in
#        tests/test_patcher_ambiguous_locations.py, was updated by hand to
#        match (2026-11-12); before that, building [R6] broke it.
#
# Not in scope: prompts (features/worker_agent.feature tells GREEN about
# "### IN:" and gives it each file's outline); scopes for non-Python files;
# a scope covering several blocks.
#
# Testing strategy: pure functions on literal strings; no files, no
# sandbox, no model. Existing patcher tests must keep passing.
#
# ---------------------------------------------------------------------------
# Part 3 (spec 2026-11-12): fuzzy matches keep line breaks, and deep
# expressions cannot break the def and class lookup.
#
# Built 2026-11-12 (7 of 7), except the last scenario, added after; the
# command at the end of this part builds it (or all of part 3).
#
# Today (checked 2026-11-12, after part 2 shipped):
# - The unscoped fuzzy fallback (_apply_one_block) joins two lines. Its
#   window ends with the line break, but the parsed REPLACE text has none:
#   "def f():\n    return 1\n    pass\n" with SEARCH "    return 2" and
#   REPLACE "    return 3" gives "def f():\n    return 3    pass\n" (the
#   same with "\r\n"). The scoped path (_apply_scoped_block) adds the
#   window's line ending back, but it also adds it to an empty REPLACE, so
#   a fuzzy deletion inside a scope leaves a blank line: "def f():\n\n".
# - Finding defs and classes (_scope_ranges, _ambiguous_locations,
#   _scope_outline) walks every AST node, expressions included, by
#   recursion. A module-level "y = 1 + 1 + ... + 1" of 3000 terms parses
#   fine, but the walk raises RecursionError out of
#   apply_search_replace_blocks, for both an ambiguous unscoped block and
#   any scoped block, and outline() returns "" for a file that has a def.
#
# acezero/utils/patcher.py, pure, stdlib only:
#   [R7] A fuzzy match, scoped or not, follows one rule: when the matched
#        window ends with a line ending ("\r\n" or "\n") and REPLACE is not
#        empty and does not end with "\n" or "\r", that line ending is
#        added to REPLACE. An empty REPLACE gets nothing: the block deletes
#        the window's lines. Exact matches are unchanged.
#   [R8] Finding defs and classes looks only at statements: it goes into
#        bodies, else and finally blocks, except handlers and match cases,
#        never into expressions, so every def and class is still found and
#        expression depth does not matter. A file with a 3000-term
#        expression gives the same locations, scope and outline as a short
#        one. When ast.parse itself raises (SyntaxError, ValueError,
#        RecursionError or MemoryError), the text counts as not Python:
#        a scoped block gets [R3]'s "does not parse as Python" error, the
#        ambiguous error lists line numbers only, and outline returns "".
#        No RecursionError escapes from the patcher. In particular, the
#        ambiguous error never guesses scopes another way (for example
#        from indentation) when ast.parse fails: its lines are just
#        "  line <L>\n". (Added 2026-11-12: the first build of part 3
#        guessed them; a 200,000-term "+" chain makes ast.parse itself
#        raise RecursionError, in about 0.2 s.)
#
# Build (part 3 only):
#   ace tdd --feature features/patcher_ambiguous_locations.feature \
#     --impl acezero/utils/patcher.py \
#     --scenario "An unscoped fuzzy match keeps the line break" \
#     --scenario "An unscoped fuzzy match keeps a CRLF line break" \
#     --scenario "A fuzzy deletion leaves no blank line" \
#     --scenario "A deep expression does not break the ambiguous error" \
#     --scenario "A deep expression does not break a scoped block" \
#     --scenario "A deep expression does not empty the outline" \
#     --scenario "Defs inside if, else and except blocks are still found" \
#     --scenario "Text too deep for ast.parse gets line numbers only" \
#     --model openrouter/openai/gpt-6-luna-pro
#
# ---------------------------------------------------------------------------
# Part 4 (spec 2026-11-21): a scope may be a method's short
# name when only one def or class has it.
#
# Today (checked 2026-11-21 at an earlier commit): _scope_ranges matches a scope only
# against each definition's full dotted name. worker_agent.feature gave single-file GREEN
# the outline, which shows methods indented under their class by their
# short names ("  def _run_green_impl  (lines 383-521)"). In the
# pod_phase_events build of 2026-11-21 (.ace/runs/
# pod_phase_events.20261121T073449Z.events.jsonl) GREEN wrote
# "### IN: _run_green_impl" on all three attempts and each was refused
# with "no def or class _run_green_impl in the file", so the scenario
# failed with GREEN_PATCH_ESCALATED.
#
# acezero/utils/patcher.py, pure, stdlib only:
#   [R9] When no definition's full dotted name equals the scope, but
#        exactly one definition's dotted name ends with the scope's
#        components, the block is scoped to that definition, as if its
#        full name had been given. Ending with means whole names only:
#        scope "run_b" or "Runner.run_b" matches "Outer.Runner.run_b";
#        "un_b" matches nothing. Every error that names the scope (the
#        scoped ambiguous error's "in <scope>", "not found in <scope>",
#        "It does occur outside <scope>:") then uses the full dotted name.
#   [R10] When no full name equals the scope and several definitions end
#        with it, PatchError, patching nothing:
#        "<label>: <scope> could mean <N> definitions: <full1> (line <L1>), <full2> (line <L2>) -- give the full name"
#        listing them in file order. Example: scope "run" in a file with
#        A.run at line 2 and B.run at line 7 gives
#        "block 1/1: run could mean 2 definitions: A.run (line 2), B.run (line 7) -- give the full name"
#   [R11] Unchanged: a full-name match always wins, even when the short
#        name would also match elsewhere (a module-level def run and a
#        method A.run: scope "run" is the module-level one); R3's errors
#        are as today, including "no def or class <scope> in the file.
#        It has:\n" + outline(text) when neither a full nor a short match
#        exists, and the redefinition error when two definitions have the
#        same full name; blocks without a scope, '### ALL' and
#        apply_multi_file_patch behave as today.
#
# Build (part 4 only):
#   ace tdd --feature features/patcher_ambiguous_locations.feature
#     --impl acezero/utils/patcher.py
#     --test tests/test_patcher_short_scope.py
#     --scenario "A method's short name scopes the block"
#     --scenario "Errors for a short scope name the full definition"
#     --scenario "A short name two methods share is refused"
#     --scenario "A full name wins over a short one"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Testing strategy for part 4: tests/test_patcher_short_scope.py, pure
# functions on literal strings, the Background text where a scenario does
# not give its own; messages compared with == or in.
#
# Import as:
#   from acezero.utils.patcher import (
#       PatchError, SearchReplaceBlock, apply_multi_file_patch, apply_patch,
#       apply_search_replace_blocks, outline, parse_search_replace_blocks,
#   )
#
# ---------------------------------------------------------------------------
# Part 5 (spec 2026-11-26): a def's or class's decorators are part of
# it.
#
# Today (checked 2026-11-26): every place the patcher finds defs and
# classes (_scope_ranges, _ambiguous_locations, _scope_outline) takes a
# node's lines as lineno..end_lineno, and lineno is the "def" or "class"
# line, below any decorators. So a scoped block whose SEARCH starts at a
# decorator is never inside its scope. A build on 2026-11-26 needed a
# "@dataclass" class deleted from a module; GREEN wrote "### IN: <class>"
# with SEARCH starting "@dataclass", and two scenarios each failed after
# 3 attempts with "SEARCH text not found in <class>, even fuzzily (best
# match ratio 0.00 < 0.85)".
#
# acezero/utils/patcher.py, pure, stdlib only:
#   [R12] A def's, async def's or class's first line is its first
#        decorator's line when it has decorators (the smallest lineno in
#        node.decorator_list), otherwise its lineno; its last line is
#        end_lineno as today. Every use of a definition's lines takes that
#        first line: the region a scoped block is matched in (exact and
#        fuzzy), the "line <L>, in <qualname>" locations (a match on a
#        decorator line is in that definition), outline()'s
#        "(lines <start>-<end>)", the redefinition error's "at lines ..."
#        and the short-name error's "(line <L>)".
#   [R13] Unchanged for definitions without decorators, and for blocks
#        without a scope apart from the locations their errors list.
#
# Build (part 5 only):
#   ace tdd --feature features/patcher_ambiguous_locations.feature
#     --impl acezero/utils/patcher.py
#     --test tests/test_patcher_decorated_scope.py
#     --scenario "A scoped block can edit a def's decorator"
#     --scenario "A scoped block can delete a whole decorated class"
#     --scenario "The outline starts a decorated def at its first decorator"
#     --scenario "A match on a decorator line is in that def"
#     --scenario "The redefinition error gives each def's first decorator line"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Testing strategy for part 5: tests/test_patcher_decorated_scope.py, pure
# functions on literal strings given in each scenario (not the
# Background); results and messages compared with == or in. Same imports
# as part 4.
#
# ---------------------------------------------------------------------------
# Part 6 (spec 2026-11-27): a scoped block can take in the blank lines
# after its definition.
#
# Today (checked 2026-11-27): a scoped block's region ends at the
# definition's end_lineno. A SEARCH that copies a whole class and the
# blank lines after it, the natural way to delete the class, runs past
# the region, so it is never an exact match and no fuzzy window fits
# either. The error then says "SEARCH text not found in C, even fuzzily
# (best match ratio 0.00 < 0.85)" and "It does occur outside C:\n  line 4,
# in C", which contradicts itself. A build on 2026-11-27 lost a scenario
# after 3 GREEN attempts, all with this error.
#
# acezero/utils/patcher.py, pure, stdlib only:
#   [R14] A scoped block's region (exact and fuzzy matching) runs from the
#        definition's first line (R12) to the end of the last blank line
#        that follows its end_lineno before the next non-blank line or
#        the end of the file. A blank line is one that is empty or only
#        spaces and tabs. Only that region grows: outline()'s
#        "(lines <start>-<end>)", the "line <L>, in <qualname>" locations
#        and every line number in an error are as today.
#   [R15] When the SEARCH text occurs exactly at a position inside a
#        scope's region but runs on past that region's end, the
#        not-found error for that scope lists it under
#        "It starts in <scope> but runs on past it and the blank lines after it:\n"
#        in part 1's "  line <L>, in <qualname>\n" form, instead of under
#        "It does occur outside <scope>:". Matches that start outside the
#        region stay under "It does occur outside <scope>:". The first
#        line of the error is as today.
#
# Build (part 6 only):
#   ace tdd --feature features/patcher_ambiguous_locations.feature
#     --impl acezero/utils/patcher.py
#     --test tests/test_patcher_scope_trailing_blanks.py
#     --scenario "A scoped block can delete a class and the blank lines after it"
#     --scenario "The blank lines after a def at the end of the file are in its scope"
#     --scenario "A near match with the blank lines after a def is found fuzzily"
#     --scenario "A SEARCH that runs on into the next def says so"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Testing strategy for part 6: tests/test_patcher_scope_trailing_blanks.py,
# pure functions on literal strings given in each scenario (not the
# Background); results and messages compared with == or in. Same imports
# as part 4.

Feature: Ambiguous SEARCH errors say where each match is
  As the model retrying a rejected SEARCH/REPLACE patch
  I want the error to list every place the SEARCH text matched
  So that I can add context that picks out the one I meant instead of guessing again

  Background:
    Given the text being patched is
      """
      class Runner:
          def run_a(self):
              result = go()
              return result

          def run_b(self):
              result = go()
              return result


      result = go()
      """

  Scenario: Every match is listed with its line and enclosing function
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    result = go()\n", replace="    result = stop()\n")]) is called
    Then a PatchError is raised
    And its message contains "  line 3, in Runner.run_a\n  line 7, in Runner.run_b\n"

  Scenario: A match outside any def or class is at module level
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="result = go()", replace="result = stop()")]) is called
    Then a PatchError is raised
    And its message contains "  line 3, in Runner.run_a\n  line 7, in Runner.run_b\n  line 11, at module level\n"

  Scenario: The first line of the message is unchanged
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    result = go()\n", replace="x")]) is called
    Then the first line of the PatchError message is "block 1/1: SEARCH text matches 2 locations in the file (ambiguous) -- narrow it with more surrounding context so it matches exactly once:"

  Scenario: The message tells the model how to disambiguate and repeats the SEARCH text
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    result = go()\n", replace="x")]) is called
    Then the PatchError message contains "Include a line that only the intended location has, such as its enclosing def line.\n"
    And the message ends with "    result = go()\n"

  Scenario: Nested functions give the full dotted chain
    Given the text being patched is "def outer():\n    def inner():\n        x = 1\n    x = 1\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="x = 1", replace="x = 2")]) is called
    Then the PatchError message contains "  line 3, in outer.inner\n  line 4, in outer\n"

  Scenario: Text that is not Python lists line numbers only
    Given the text being patched is "# Title\n\nsame line\n\nsame line\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="same line", replace="other")]) is called
    Then the PatchError message contains "  line 3\n  line 5\n"
    And the message does not contain ", in " or "module level"

  Scenario: A later block sees the earlier block's result
    Given two blocks where block 1 replaces "    def run_b(self):\n" with "    def run_c(self):\n" and block 2 searches "    result = go()\n"
    When apply_search_replace_blocks(text, [block1, block2]) is called
    Then the PatchError message starts with "block 2/2:"
    And it contains "  line 7, in Runner.run_c\n"

  Scenario: A unique match still applies with no error
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    def run_a(self):\n        result = go()\n", replace="    def run_a(self):\n        result = stop()\n")]) is called
    Then the result contains "result = stop()" exactly once

  # --- Part 2: a block can name the def or class it edits -----------------

  @rule-R1 @rule-R2
  Scenario: A scoped block edits only inside the def it names
    When apply_patch(text, "### IN: Runner.run_b\n<<<<<<< SEARCH\n        result = go()\n=======\n        result = stop()\n>>>>>>> REPLACE\n") is called
    Then it succeeds
    And the code contains "    def run_a(self):\n        result = go()\n"
    And the code contains "    def run_b(self):\n        result = stop()\n"
    And the code ends with "\nresult = go()\n"

  @rule-R1
  Scenario: The IN line scopes only the next block
    When parse_search_replace_blocks("### IN: Runner.run_a\n\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n<<<<<<< SEARCH\nc\n=======\nd\n>>>>>>> REPLACE\n") is called
    Then the result is [SearchReplaceBlock(search="a", replace="b", scope="Runner.run_a"), SearchReplaceBlock(search="c", replace="d", scope=None)]

  @rule-R2
  Scenario: Several matches inside the scope are still ambiguous
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        result = go()\n", replace="x", scope="Runner")]) is called
    Then a PatchError is raised
    And its first line is "block 1/1: SEARCH text matches 2 locations in Runner (ambiguous) -- narrow it with more surrounding context so it matches exactly once:"
    And its message contains "  line 3, in Runner.run_a\n  line 7, in Runner.run_b\n"
    And its message does not contain "at module level"

  @rule-R2
  Scenario: A fuzzy match is looked for only inside the scope
    # Unscoped, the best fuzzy window for "goo()" is line 3, in run_a.
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        result = goo()", replace="        result = stop()", scope="Runner.run_b")]) is called
    Then the result contains "    def run_a(self):\n        result = go()\n"
    And the result contains "    def run_b(self):\n        result = stop()\n"

  @rule-R2
  Scenario: A SEARCH found only outside its scope says where it is
    Given the text being patched is "def f():\n    return 1\n\n\ndef g():\n    raise ValueError('bad')\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    raise ValueError('bad')", replace="x", scope="f")]) is called
    Then a PatchError is raised
    And its message contains "not found in f"
    And its message contains "It does occur outside f:\n  line 6, in g\n"

  @rule-R3
  Scenario: An unknown scope lists what the file has
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        result = go()\n", replace="x", scope="Runner.run_c")]) is called
    Then a PatchError is raised with message "block 1/1: no def or class Runner.run_c in the file. It has:\nclass Runner  (lines 1-8)\n  def run_a  (lines 2-4)\n  def run_b  (lines 6-8)\n"

  @rule-R3
  Scenario: A scope naming two definitions is refused
    Given the text being patched is "def f():\n    return 1\n\n\ndef f():\n    return 2\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    return 2", replace="    return 3", scope="f")]) is called
    Then a PatchError is raised with message "block 1/1: f names 2 definitions, at lines 1, 5 -- it must name exactly one"

  @rule-R3
  Scenario: A scope in text that is not Python is refused
    Given the text being patched is "# Title\n\nsame line\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="same line", replace="other", scope="f")]) is called
    Then a PatchError is raised with message "block 1/1: cannot find f: the file does not parse as Python"

  @rule-R4
  Scenario: The outline lists each class and def with its lines
    When outline(text) is called
    Then the result is "class Runner  (lines 1-8)\n  def run_a  (lines 2-4)\n  def run_b  (lines 6-8)\n"

  @rule-R4
  Scenario: The outline shows async defs and nesting
    When outline("async def a():\n    def b():\n        pass\n") is called
    Then the result is "async def a  (lines 1-3)\n  def b  (lines 2-3)\n"

  @rule-R4
  Scenario: The outline of text that is not Python is empty
    When outline("# Title\n\nsame line\n") is called
    Then the result is ""

  @rule-R5
  Scenario: A multi-file patch can scope a block
    Given files {"a.py": text, "b.py": "X = 1\n"}
    When apply_multi_file_patch(files, "### FILE: a.py\n### IN: Runner.run_b\n<<<<<<< SEARCH\n        result = go()\n=======\n        result = stop()\n>>>>>>> REPLACE\n") is called
    Then it succeeds
    And patched["a.py"] contains "    def run_b(self):\n        result = stop()\n"
    And patched["a.py"] contains "    def run_a(self):\n        result = go()\n"
    And patched["b.py"] is "X = 1\n"

  @rule-R6
  Scenario: The ambiguous error suggests a scope
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    result = go()\n", replace="x")]) is called
    Then the PatchError message contains "Include a line that only the intended location has, such as its enclosing def line.\nOr put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n"
    And the message ends with "    result = go()\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        result = go()\n", replace="x", scope="Runner")]) is called
    Then the PatchError message contains "Include a line that only the intended location has, such as its enclosing def line.\n"
    And the message ends with "        result = go()\n"
    # The scoped error's second hint line changed in
    # features/patcher_all_matches.feature part 2 (R7).

  # --- Part 3: fuzzy matches keep line breaks; deep expressions are fine ---

  @rule-R7
  Scenario: An unscoped fuzzy match keeps the line break
    Given the text being patched is "def f():\n    return 1\n    pass\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    return 2", replace="    return 3")]) is called
    Then the result is "def f():\n    return 3\n    pass\n"

  @rule-R7
  Scenario: An unscoped fuzzy match keeps a CRLF line break
    Given the text being patched is "def f():\r\n    return 1\r\n    pass\r\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    return 2", replace="    return 3")]) is called
    Then the result is "def f():\r\n    return 3\r\n    pass\r\n"

  @rule-R7
  Scenario: A fuzzy deletion leaves no blank line
    Given the text being patched is "def f():\n    return 1\n    pass\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    retrn 1\n    pass", replace="", scope="f")]) is called
    Then the result is "def f():\n"
    And the same block without its scope also gives "def f():\n"

  @rule-R8
  Scenario: A deep expression does not break the ambiguous error
    Given the text being patched is "def g():\n    x = 1\n    x = 1\n\ny = " followed by 3000 terms "1" joined with " + ", then "\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="x = 1", replace="x = 2")]) is called
    Then a PatchError is raised, not a RecursionError
    And its message contains "  line 2, in g\n  line 3, in g\n"

  @rule-R8
  Scenario: A deep expression does not break a scoped block
    Given the same text with a 3000-term expression
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    x = 1\n    x = 1\n", replace="    x = 2\n", scope="g")]) is called
    Then the result starts with "def g():\n    x = 2\n\ny = 1 + 1"

  @rule-R8
  Scenario: A deep expression does not empty the outline
    Given the same text with a 3000-term expression
    When outline(text) is called
    Then the result is "def g  (lines 1-3)\n"

  @rule-R8
  Scenario: Defs inside if, else and except blocks are still found
    When outline("if X:\n    def a():\n        pass\nelse:\n    class B:\n        pass\ntry:\n    pass\nexcept E:\n    def c():\n        pass\n") is called
    Then the result is "def a  (lines 2-3)\nclass B  (lines 5-6)\ndef c  (lines 10-11)\n"

  @rule-R8
  Scenario: Text too deep for ast.parse gets line numbers only
    Given the text being patched is "def g():\n    x = 1\n    x = 1\n\ny = " followed by 200000 terms "1" joined with " + ", then "\n"
    And ast.parse of that text raises RecursionError
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="x = 1", replace="x = 2")]) is called
    Then a PatchError is raised, not a RecursionError
    And its message contains "  line 2\n  line 3\n"
    And its message does not contain ", in " or "module level"
    When the same block is given scope "g"
    Then a PatchError is raised with message "block 1/1: cannot find g: the file does not parse as Python"

  # --- Part 4: a short name scopes a block when only one def has it -------

  @rule-R9
  Scenario: A method's short name scopes the block
    When apply_patch(text, "### IN: run_b\n<<<<<<< SEARCH\n        result = go()\n=======\n        result = stop()\n>>>>>>> REPLACE\n") is called
    Then it succeeds
    And the code contains "    def run_a(self):\n        result = go()\n"
    And the code contains "    def run_b(self):\n        result = stop()\n"
    And the code ends with "\nresult = go()\n"
    When the scope is "un_b" instead
    Then it fails and its error contains "no def or class un_b in the file. It has:\nclass Runner  (lines 1-8)\n"

  @rule-R9
  Scenario: Errors for a short scope name the full definition
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        raise ValueError('bad')\n", replace="x", scope="run_b")]) is called
    Then a PatchError is raised
    And its message starts with "block 1/1: SEARCH text not found in Runner.run_b"
    Given the text being patched is "class A:\n    def run(self):\n        x = 1\n        x = 1\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        x = 1\n", replace="        x = 2\n", scope="run")]) is called
    Then a PatchError is raised whose first line is "block 1/1: SEARCH text matches 2 locations in A.run (ambiguous) -- narrow it with more surrounding context so it matches exactly once:"

  @rule-R10
  Scenario: A short name two methods share is refused
    Given the text being patched is "class A:\n    def run(self):\n        return 1\n\n\nclass B:\n    def run(self):\n        return 1\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="        return 1\n", replace="        return 2\n", scope="run")]) is called
    Then a PatchError is raised with message "block 1/1: run could mean 2 definitions: A.run (line 2), B.run (line 7) -- give the full name"
    And apply_patch(text, "### IN: B.run\n<<<<<<< SEARCH\n        return 1\n=======\n        return 2\n>>>>>>> REPLACE\n") succeeds and its code ends with "    def run(self):\n        return 2\n"

  @rule-R11
  Scenario: A full name wins over a short one
    Given the text being patched is "def run():\n    return 1\n\n\nclass A:\n    def run(self):\n        return 1\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    return 1\n", replace="    return 2\n", scope="run")]) is called
    Then the result starts with "def run():\n    return 2\n"
    And the result ends with "    def run(self):\n        return 1\n"
    Given the text being patched is "def f():\n    return 1\n\n\ndef f():\n    return 2\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    return 2", replace="    return 3", scope="f")]) is called
    Then a PatchError is raised with message "block 1/1: f names 2 definitions, at lines 1, 5 -- it must name exactly one"

  # --- Part 5: a def's or class's decorators are part of it ---------------

  @rule-R12
  Scenario: A scoped block can edit a def's decorator
    Given the text being patched is "import functools\n\n\n@functools.cache\ndef f():\n    return 1\n\n\n@functools.cache\ndef g():\n    return 2\n"
    When apply_patch(text, "### IN: g\n<<<<<<< SEARCH\n@functools.cache\ndef g():\n=======\ndef g():\n>>>>>>> REPLACE\n") is called
    Then it succeeds
    And the code == text.replace("@functools.cache\ndef g():", "def g():")
    And the code still contains "@functools.cache\ndef f():"

  @rule-R12
  Scenario: A scoped block can delete a whole decorated class
    Given the text being patched is "from dataclasses import dataclass\n\n\n@dataclass\nclass D:\n    x: int\n\n\ndef keep():\n    return 1\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="@dataclass\nclass D:\n    x: int\n", replace="", scope="D")]) is called
    Then the result is "from dataclasses import dataclass\n\n\n\n\ndef keep():\n    return 1\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="@dataclas\nclass D:\n    x: int\n", replace="", scope="D")]) is called
    Then the result is "from dataclasses import dataclass\n\n\n\n\ndef keep():\n    return 1\n"

  @rule-R12 @rule-R13
  Scenario: The outline starts a decorated def at its first decorator
    Given the text being patched is "import functools\n\n\n@functools.cache\ndef f():\n    return 1\n\n\n@functools.cache\ndef g():\n    return 2\n"
    When outline(text) is called
    Then the result is "def f  (lines 4-6)\ndef g  (lines 9-11)\n"
    And outline("def h():\n    pass\n") is "def h  (lines 1-2)\n"

  @rule-R12
  Scenario: A match on a decorator line is in that def
    Given the text being patched is "import functools\n\n\n@functools.cache\ndef f():\n    return 1\n\n\n@functools.cache\ndef g():\n    return 2\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="@functools.cache\n", replace="")]) is called
    Then a PatchError is raised whose message contains "  line 4, in f\n  line 9, in g\n"
    And the message does not contain "at module level"

  @rule-R12
  Scenario: The redefinition error gives each def's first decorator line
    Given the text being patched is "@a\n@b\ndef f():\n    pass\n\n\n@a\ndef f():\n    pass\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    pass", replace="    return", scope="f")]) is called
    Then a PatchError is raised with message "block 1/1: f names 2 definitions, at lines 1, 7 -- it must name exactly one"

  # --- Part 6: a scoped block can take in the blank lines after its def ---

  @rule-R14
  Scenario: A scoped block can delete a class and the blank lines after it
    Given the text being patched is "import x\n\n\nclass C:\n    a = 1\n    b = 2\n\n\ndef f():\n    pass\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="class C:\n    a = 1\n    b = 2\n\n\n", replace="", scope="C")]) is called
    Then the result is "import x\n\n\ndef f():\n    pass\n"
    And outline(text) is "class C  (lines 4-6)\ndef f  (lines 9-10)\n"

  @rule-R14
  Scenario: The blank lines after a def at the end of the file are in its scope
    Given the text being patched is "def f():\n    return 1\n\n  \n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="def f():\n    return 1\n\n  \n", replace="def f():\n    return 2\n", scope="f")]) is called
    Then the result is "def f():\n    return 2\n"

  @rule-R14
  Scenario: A near match with the blank lines after a def is found fuzzily
    Given the text being patched is "import x\n\n\nclass C:\n    a = 1\n    b = 2\n\n\ndef f():\n    pass\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="class C:\n    a = 1\n    b = 3\n\n\n", replace="", scope="C")]) is called
    Then the result is "import x\n\n\ndef f():\n    pass\n"

  @rule-R14 @rule-R15
  Scenario: A SEARCH that runs on into the next def says so
    Given the text being patched is "import x\n\n\nclass C:\n    a = 1\n    b = 2\n\n\ndef f():\n    pass\n"
    When apply_search_replace_blocks(text, [SearchReplaceBlock(search="    b = 2\n\n\ndef f():\n", replace="", scope="C")]) is called
    Then a PatchError is raised whose first line starts with "block 1/1: SEARCH text not found in C, even fuzzily"
    And its message contains "It starts in C but runs on past it and the blank lines after it:\n  line 6, in C\n"
    And the message does not contain "It does occur outside C"
