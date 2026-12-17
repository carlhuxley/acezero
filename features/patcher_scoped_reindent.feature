# Not built yet. Build with:
#   ace tdd --feature features/patcher_scoped_reindent.feature \
#           --impl acezero/utils/patcher.py \
#           --test tests/test_patcher_scoped_reindent.py
#
# Follow-up to features/patcher_reindent.feature (issue #25). When a patch
# whose SEARCH text has lost its indentation fits several places, the
# patcher refuses it and lists each place, and that error is the model's
# only guide for its retry: GREEN gets 2 patch failures per file per cycle,
# then gives up (GREEN_PATCH_ESCALATED). Today (checked 2026-12-17):
# - The error says to add context, but not that '### IN: <name>' would pick
#   one of the places, although the older ambiguous-match error does say
#   so.
# - Following that advice would fail anyway for a short SEARCH text deep in
#   the file: a '### IN' patch is never tried indented, only by near match,
#   and an unindented "def f(self):\n    return 0" scores 0.76 inside
#   B.Inner.f (indented 8 spaces), below the 0.85 threshold.
# So a '### IN' patch has to be tried indented first, before the error may
# suggest it.
#
# Rules:
#   [R1] A '### IN' patch whose SEARCH text has lost some of its
#        indentation is applied where it fits once indented inside the
#        named def or class, when there is exactly one such place there,
#        and its REPLACE text is given the same extra indentation, as
#        features/patcher_reindent.feature [R1] does for a patch without
#        '### IN'.
#   [R2] When it fits more than one place inside the named def or class,
#        the patch is refused, and the error lists each place.
#   [R3] When a patch without '### IN' fits several places once indented
#        and every one of them is inside a def or class, the error also
#        says that '### IN' would pick one, with the same line the older
#        ambiguous-match error uses. When any place is at module level, it
#        doesn't: '### IN' can't name a module-level place.
#   [R4] Everything else behaves as today: a '### IN' patch that matches
#        exactly is applied as written, and a near match is shifted as
#        features/patcher_reindent.feature [R4] says.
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
#     with NO newline added: it ends with the last character shown.
#   Doc strings keep their indentation: the lines are indented exactly as
#   shown, relative to the opening """.
#   Call apply_patch with positional arguments, as above.
#
# Notes for the build (what the scenarios rely on, not how to do it):
#   - "Fits once indented" means what features/patcher_reindent.feature
#     says, limited to the lines of the named def or class.
#   - Each listed place is "  line <L>, in <qualname>, indented <I>", as
#     in features/patcher_reindent.feature.
#   - The [R3] line is exactly the one _ambiguous_error already uses:
#     "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class."
#     It goes after the list of places and before the SEARCH text.
#
# Pinned text: [R3] adds a line to an error that
# features/patcher_reindent.feature pins in two scenarios. That spec's two
# scenarios ("A patch that fits two places at different depths is refused,
# with both places listed" and "A patch that fits two places at the same
# depth is refused too") are updated to match, and so, by hand, are their
# tests in tests/test_patcher_reindent.py:
# test_apply_patch_refuses_ambiguous_reindent_matches_with_locations and
# test_apply_patch_refuses_same_depth_reindent_matches_with_exact_locations.
#
# Not in scope: suggesting a narrower '### IN' when a '### IN' patch fits
# several places inside its def or class; '### ALL' with '### IN' (still
# exact matches only); the GREEN prompt (features/green_patch_failure_label.feature).
#
# Testing strategy: pure functions on literal strings; no files, no
# sandbox, no model. The existing tests in tests/test_patcher.py and
# tests/test_patcher_*.py must keep passing.

Feature: '### IN' patches that lost their indentation, and errors that suggest '### IN'

  @rule-R1
  Scenario: A '### IN' patch for a deeply nested method that lost its indentation is applied there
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
    And a patch for B.Inner.f with no indentation:
      """
      ### IN: B.Inner.f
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
              return 0


      class B:
          class Inner:
              def f(self):
                  return 1
      """

  @rule-R1
  Scenario: '### IN' picks one of two places that look the same
    Given the file checks.py:
      """
      class A:
          def f(self, x):
              if x:
                  return 0

          def g(self, x):
              if x:
                  return 0
      """
    And a patch for A.g with no indentation:
      """
      ### IN: A.g
      <<<<<<< SEARCH
      if x:
          return 0
      =======
      if x:
          return 1
      >>>>>>> REPLACE
      """
    When the patch is applied to checks.py
    Then it succeeds
    And checks.py is now:
      """
      class A:
          def f(self, x):
              if x:
                  return 0

          def g(self, x):
              if x:
                  return 1
      """

  @rule-R2
  Scenario: A '### IN' patch that fits two places inside its class is refused, with both listed
    Given the file checks.py:
      """
      class A:
          def f(self, x):
              if x:
                  return 0

          def g(self, x):
              if x:
                  return 0
      """
    And a patch for A with no indentation:
      """
      ### IN: A
      <<<<<<< SEARCH
      if x:
          return 0
      =======
      if x:
          return 1
      >>>>>>> REPLACE
      """
    When the patch is applied to checks.py
    Then it is refused with the error:
      """
      block 1/1: SEARCH text is not in A as written, but matches 2 locations in it once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:
        line 3, in A.f, indented 8 spaces
        line 7, in A.g, indented 8 spaces
      if x:
          return 0
      """

  @rule-R3
  Scenario: An error listing places inside defs suggests '### IN'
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

  @rule-R3
  Scenario: An error listing places at module level doesn't suggest '### IN'
    Given the file flags.py:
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
        line 2, at module level, indented 4 spaces
        line 5, at module level, indented 4 spaces
      x = 1
      y = 2
      """

  @rule-R4
  Scenario: A '### IN' patch that matches exactly is applied as written
    Given the file checks.py:
      """
      class A:
          def f(self, x):
              if x:
                  return 0

          def g(self, x):
              if x:
                  return 0
      """
    And a correctly indented patch for A.g:
      """
      ### IN: A.g
      <<<<<<< SEARCH
              if x:
                  return 0
      =======
              if x:
                  return 2
      >>>>>>> REPLACE
      """
    When the patch is applied to checks.py
    Then it succeeds
    And checks.py is now:
      """
      class A:
          def f(self, x):
              if x:
                  return 0

          def g(self, x):
              if x:
                  return 2
      """
