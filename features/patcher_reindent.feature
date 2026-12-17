# Not built yet. Build with:
#   ace tdd --feature features/patcher_reindent.feature \
#           --impl acezero/utils/patcher.py
#
# Issue #25. With --diff-editing, GREEN answers with SEARCH/REPLACE blocks
# and acezero/utils/patcher.py applies them. Models often copy a method
# without its class's indentation. Today (checked 2026-12-16) such a patch
# either fails with an error that doesn't say why ("not found exactly ...
# copy the SEARCH text verbatim", when the text is there, only indented),
# or it matches fuzzily and is applied as written: the method, and anything
# the patch adds after it, silently end up outside the class. The result
# still parses, so nothing stops it. A related failure: a model copied the
# file outline the prompt shows ("class Cart  (lines 1-6)" ...) as its
# SEARCH text, and the error didn't say so.
#
# Rules:
#   [R1] A patch whose SEARCH text has lost some of its indentation is
#        applied where it fits once indented, when there is exactly one
#        such place, and its REPLACE text is given the same extra
#        indentation, so the new code stays where the old code was.
#   [R2] When the SEARCH text fits more than one place once indented, the
#        patch is refused, and the error lists each place by line, by the
#        def or class it is in, and by its indentation, so the retry can
#        pick one.
#   [R3] A '### ALL' patch does the same: it changes every place the
#        SEARCH text fits once indented, as long as all of them have the
#        same indentation. If they don't, it is refused with the places
#        listed. If it fits nowhere, today's error is unchanged.
#   [R4] A patch applied by near match (fuzzy) never moves code to another
#        indentation level: when the matched lines are indented more or
#        less than the SEARCH text, the REPLACE text is shifted by the
#        same difference. This holds for '### IN' patches too.
#   [R5] When a patch's SEARCH text is the file's outline from the prompt
#        rather than lines of the file, the error says so.
#   [R6] Everything else behaves as today: a SEARCH text that matches
#        exactly is applied as written, with or without '### ALL', even
#        when it would also fit somewhere else once indented; and no
#        existing error message changes, whichever function reports it.
#
# How the steps map onto the code:
#   from acezero.utils.patcher import apply_patch
#   "the patch is applied to <file>" is apply_patch(<file's text>,
#   <patch text>), which returns PatchResult(success, code, error).
#   "it succeeds" checks success; "<file> is now:" compares code;
#   "it is refused with the error:" compares error, exactly.
#   Newlines at the end differ by kind of doc string, so every test must
#   treat them the same way:
#   - a file ("Given the file ...:", "<file> is now:") ends with one
#     newline after its last line;
#   - a patch ("And a patch ...:") is its doc string plus one final
#     newline;
#   - an error ("it is refused with the error:") is its doc string exactly,
#     with NO newline added: it ends with the last character shown, which
#     is usually the end of the SEARCH text (the patcher drops a SEARCH
#     text's final newline when it reads the patch).
#   Doc strings keep their indentation: the lines are indented exactly as
#   shown, relative to the opening """.
#   The doc strings of the scenarios that say "tabs" contain real tab
#   characters.
#
# Notes for the build (what the scenarios rely on, not how to do it):
#   - "Indentation" is a line's leading spaces and tabs. Indenting a text
#     adds the same indentation to each of its non-blank lines; blank lines
#     stay empty.
#   - A place the SEARCH text "fits once indented" starts at the start of
#     a line, at an indentation some line of the file already has.
#   - Each place in a [R2] or [R3] error is one line,
#     "  line <L>, in <qualname>, indented <I>", where <L> and <qualname>
#     are what today's ambiguous-match error already says for a match
#     starting on line L ("at module level" outside any def or class),
#     and <I> is "4 spaces", "1 tab" and so on.
#   - The outline's line format is outline()'s: "class", "def" or
#     "async def", a name, two spaces, "(lines <n>-<m>)", indented two
#     spaces per level. [R5] applies when every non-blank line of the
#     SEARCH text has that format, whether it is all of the outline or
#     part of it, and whatever its line numbers: a model may copy an
#     outline from before an earlier block changed the file. It applies
#     to both not-found errors (with and without '### IN').
#
# Since features/patcher_scoped_reindent.feature [R3], an error listing
# places that are all inside a def or class also suggests '### IN'; the
# two scenarios here that list such places were updated to match.
#
# Pinned text: the '### ALL' not-found message is unchanged. Two tests in
# tests/test_patcher_all_matches.py pin it with a different SEARCH text,
# so ace tdd's pinned-text check sees a difference that isn't one:
# test_all_matches_missing_exact_search_raises_with_verbatim_search_text
# and test_parsed_all_block_no_exact_match_reports_search_without_trailing_newline.
# Neither needs to change.
#
# Not in scope:
# - The GREEN prompt (acezero/agents/worker_agent.py): showing the outline
#   in its own fence after the module, and discouraging '### ALL' when
#   nothing repeats. A separate spec.
# - Protecting the classes and methods of an existing project's file, so
#   that removing or moving one fails whatever its cause. Its own issue.
# - A SEARCH text indented more than the file (only a near match, [R4],
#   handles it), and a one-line SEARCH that matches after a line's
#   indentation while its multi-line REPLACE drops that indentation: the
#   patcher can't tell which indentation the model meant.
#
# Testing strategy: pure functions on literal strings; no files, no
# sandbox, no model. The existing tests in tests/test_patcher.py and
# tests/test_patcher_*.py must keep passing.

Feature: Patches written without their indentation land where the model meant

  @rule-R1
  Scenario: A method edited without its class's indentation stays in the class
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch whose SEARCH and REPLACE have lost the class's 4 spaces:
      """
      <<<<<<< SEARCH
      def subtotal(self) -> int:
          return sum(item.price * item.quantity for item in self.items)
      =======
      def subtotal(self) -> int:
          return sum(item.price * item.quantity for item in self.items)

      def total(self) -> int:
          return self.subtotal()
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)

          def total(self) -> int:
              return self.subtotal()
      """

  @rule-R1
  Scenario: Blank lines the patch adds stay blank
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch whose SEARCH and REPLACE have lost the class's 4 spaces, with a blank line in REPLACE:
      """
      <<<<<<< SEARCH
      def subtotal(self) -> int:
          return sum(item.price * item.quantity for item in self.items)
      =======
      def subtotal(self) -> int:

          return 0
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:

              return 0
      """

  @rule-R1
  Scenario: A file indented with tabs gets tabs
    Given the file c.py, indented with tabs:
      """
      class C:
      	def f(self):
      		return 0
      """
    And a patch that has lost the class's tab:
      """
      <<<<<<< SEARCH
      def f(self):
      	return 0
      =======
      def f(self):
      	return 1
      >>>>>>> REPLACE
      """
    When the patch is applied to c.py
    Then it succeeds
    And c.py is now:
      """
      class C:
      	def f(self):
      		return 1
      """

  @rule-R2
  Scenario: A patch that fits two places at different depths is refused, with both places listed
    Given the file shapes.py:
      """
      class A:
          def f(self):
              return 0


      class B:
          class Inner:
              def f(self):
                  return 0
      """
    And a patch with no indentation:
      """
      <<<<<<< SEARCH
      def f(self):
          return 0
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to shapes.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:
        line 2, in A.f, indented 4 spaces
        line 8, in B.Inner.f, indented 8 spaces
      Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.
      def f(self):
          return 0
      """

  @rule-R2
  Scenario: A patch that fits two places at the same depth is refused too
    Given the file shapes.py:
      """
      class A:
          def f(self):
              return 0


      class B:
          def f(self):
              return 0
      """
    And a patch with no indentation:
      """
      <<<<<<< SEARCH
      def f(self):
          return 0
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to shapes.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:
        line 2, in A.f, indented 4 spaces
        line 7, in B.f, indented 4 spaces
      Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.
      def f(self):
          return 0
      """

  @rule-R2
  Scenario: Places outside any def or class, in a file indented with tabs, are listed as such
    Given the file flags.py, indented with tabs:
      """
      if A:
      	x = 1
      	y = 2
      if B:
      	x = 1
      	y = 2
      """
    And a patch with no indentation:
      """
      <<<<<<< SEARCH
      x = 1
      y = 2
      =======
      x = 3
      >>>>>>> REPLACE
      """
    When the patch is applied to flags.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:
        line 2, at module level, indented 1 tab
        line 5, at module level, indented 1 tab
      x = 1
      y = 2
      """

  @rule-R3
  Scenario: '### ALL' changes every place at one depth
    Given the file shapes.py:
      """
      class A:
          def f(self):
              return 0


      class B:
          def f(self):
              return 0
      """
    And a '### ALL' patch with no indentation:
      """
      ### ALL
      <<<<<<< SEARCH
      def f(self):
          return 0
      =======
      def f(self):
          return 1
      >>>>>>> REPLACE
      """
    When the patch is applied to shapes.py
    Then it succeeds
    And shapes.py is now:
      """
      class A:
          def f(self):
              return 1


      class B:
          def f(self):
              return 1
      """

  @rule-R3
  Scenario: '### ALL' is refused when the places are at different depths
    Given the file shapes.py:
      """
      class A:
          def f(self):
              return 0


      class B:
          class Inner:
              def f(self):
                  return 0
      """
    And a '### ALL' patch with no indentation:
      """
      ### ALL
      <<<<<<< SEARCH
      def f(self):
          return 0
      =======
      def f(self):
          return 1
      >>>>>>> REPLACE
      """
    When the patch is applied to shapes.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text after '### ALL' is not in the file as written, but matches once indented at 2 different indentations -- '### ALL' changes matches at one indentation only; use one block per indentation:
        line 2, in A.f, indented 4 spaces
        line 8, in B.Inner.f, indented 8 spaces
      def f(self):
          return 0
      """

  @rule-R3 @rule-R6
  Scenario: '### ALL' that fits nowhere keeps today's error
    Given the file shapes.py:
      """
      class A:
          def f(self):
              return 0


      class B:
          def f(self):
              return 0
      """
    And a '### ALL' patch for a method the file doesn't have:
      """
      ### ALL
      <<<<<<< SEARCH
      def g(self):
          return 0
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to shapes.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text after '### ALL' not found exactly ('### ALL' never matches fuzzily). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def g(self):
          return 0
      """

  @rule-R3 @rule-R6
  Scenario: '### ALL' with an exact match changes only the exact matches, as today
    Given the file shapes.py:
      """
      def f():
          pass


      class C:
          def f():
              pass
      """
    And a '### ALL' patch that matches the module-level f exactly, and C.f only once indented:
      """
      ### ALL
      <<<<<<< SEARCH
      def f():
          pass
      =======
      def f():
          return 1
      >>>>>>> REPLACE
      """
    When the patch is applied to shapes.py
    Then it succeeds
    And shapes.py is now:
      """
      def f():
          return 1


      class C:
          def f():
              pass
      """

  @rule-R4
  Scenario: A near match deeper than the SEARCH text shifts REPLACE in to match
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch that has lost the class's 4 spaces and misquotes the method ("qty" for "quantity"):
      """
      <<<<<<< SEARCH
      def subtotal(self) -> int:
          return sum(item.price * item.qty for item in self.items)
      =======
      def subtotal(self) -> int:
          return sum(item.price * item.quantity for item in self.items)

      def total(self) -> int:
          return self.subtotal()
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)

          def total(self) -> int:
              return self.subtotal()
      """

  @rule-R4
  Scenario: A near match shallower than the SEARCH text shifts REPLACE out to match
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch indented 4 spaces too far that misquotes the method ("qty" for "quantity"):
      """
      <<<<<<< SEARCH
              def subtotal(self) -> int:
                  return sum(item.price * item.qty for item in self.items)
      =======
              def subtotal(self) -> int:
                  return sum(item.price * item.quantity for item in self.items) // 1
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items) // 1
      """

  @rule-R4
  Scenario: A '### IN' patch's near match is shifted too
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch for Cart that has lost the class's 4 spaces and misquotes the method ("qty" for "quantity"):
      """
      ### IN: Cart
      <<<<<<< SEARCH
      def subtotal(self) -> int:
          return sum(item.price * item.qty for item in self.items)
      =======
      def subtotal(self) -> int:
          return sum(item.price * item.quantity for item in self.items)

      def total(self) -> int:
          return self.subtotal()
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)

          def total(self) -> int:
              return self.subtotal()
      """

  @rule-R4 @rule-R6
  Scenario: A near match at the SEARCH text's own depth uses REPLACE as written
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a correctly indented patch that misquotes the method ("qty" for "quantity"):
      """
      <<<<<<< SEARCH
          def subtotal(self) -> int:
              return sum(item.price * item.qty for item in self.items)
      =======
          def subtotal(self) -> int:
              return 0
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return 0
      """

  @rule-R5
  Scenario: A patch that copied the outline is told so
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch whose SEARCH text is the outline the prompt showed for cart.py:
      """
      <<<<<<< SEARCH
      class Cart  (lines 1-6)
        def add  (lines 2-3)
        def subtotal  (lines 5-6)
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.44 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      class Cart  (lines 1-6)
        def add  (lines 2-3)
        def subtotal  (lines 5-6)
      That SEARCH text is the file's outline from the prompt, not lines of the file: copy the SEARCH text from the module itself.
      """

  @rule-R5
  Scenario: A '### IN' patch that copied the outline is told so
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch for Cart whose SEARCH text is the outline the prompt showed for cart.py:
      """
      ### IN: Cart
      <<<<<<< SEARCH
      class Cart  (lines 1-6)
        def add  (lines 2-3)
        def subtotal  (lines 5-6)
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text not found in Cart, even fuzzily (best match ratio 0.44 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      class Cart  (lines 1-6)
        def add  (lines 2-3)
        def subtotal  (lines 5-6)
      That SEARCH text is the file's outline from the prompt, not lines of the file: copy the SEARCH text from the module itself.
      """

  @rule-R5
  Scenario: A patch that copied part of the outline is told so
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch whose SEARCH text is two lines of the outline the prompt showed for cart.py:
      """
      <<<<<<< SEARCH
        def add  (lines 2-3)
        def subtotal  (lines 5-6)
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.49 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
        def add  (lines 2-3)
        def subtotal  (lines 5-6)
      That SEARCH text is the file's outline from the prompt, not lines of the file: copy the SEARCH text from the module itself.
      """

  @rule-R5
  Scenario: A patch that copied an outline whose line numbers are out of date is told so
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch whose SEARCH text is outline lines from an earlier version of cart.py, with line numbers the file no longer has:
      """
      <<<<<<< SEARCH
      class Cart  (lines 1-4)
        def add  (lines 2-4)
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.58 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      class Cart  (lines 1-4)
        def add  (lines 2-4)
      That SEARCH text is the file's outline from the prompt, not lines of the file: copy the SEARCH text from the module itself.
      """

  @rule-R5 @rule-R6
  Scenario: A patch for code that isn't there keeps today's error
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a patch for a function the file doesn't have:
      """
      <<<<<<< SEARCH
      def missing():
          pass
      =======
      x
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text not found in the current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from the current file. SEARCH was:
      def missing():
          pass
      """

  @rule-R6
  Scenario: A patch that matches exactly is applied as written
    Given the file cart.py:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      """
    And a correctly indented patch:
      """
      <<<<<<< SEARCH
          def subtotal(self) -> int:
              return sum(item.price * item.quantity for item in self.items)
      =======
          def subtotal(self) -> int:
              return 6
      >>>>>>> REPLACE
      """
    When the patch is applied to cart.py
    Then it succeeds
    And cart.py is now:
      """
      class Cart:
          def add(self, item) -> None:
              self.items.append(item)

          def subtotal(self) -> int:
              return 6
      """
