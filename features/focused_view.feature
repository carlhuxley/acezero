# Built 2026-12-17 with:
#   ace tdd --feature features/focused_view.feature \
#           --impl acezero/utils/focused_view.py
# Rebuild with --test tests/test_focused_view.py --skip-passed.
#
# Amended 2026-12-17 after the first build. The code folded by statement
# count where R3 counts lines: it folded a one-line method body and left a
# one-statement body over several lines unfolded. No scenario covered
# either, so two R3 scenarios were added. Mutation advice on that build
# found two more gaps, a shown class as a scoping unit and scope_blocks on
# source that does not parse, and an R5 scenario was added for each.
#
# GREEN and REFACTOR are shown the whole implementation module. Measured on
# December's build logs (2026-12-17): the module was about 36% of all
# prompt text (67% of GREEN's prompt, 94% of REFACTOR's), but the median
# GREEN diff changed one function, and the units GREEN changed were 12% of
# the module's characters. This module makes a focused view of a module:
# the units a phase works on in full, every other function's body folded
# to its docstring and one line. On December's GREEN changes, a view of
# the changed units plus the outline the prompts already carry was 44% of
# the module (31% without docstrings; first paragraphs only, 42%).
#
# features/focused_refactor.feature uses it for REFACTOR. A GREEN planner
# (a stronger model choosing the units, a smaller one editing them) is
# being prototyped outside the package.
#
# Units are named as acezero/utils/refactor_scope.py names them: a
# top-level function by its name ("total"), a class by its name ("Cart",
# its header and every member that isn't a method), a method as
# "<class>.<method>" ("Cart.add").
#
# Rules (acezero/utils/focused_view.py, stdlib only):
#   [R1] focused_view(source: str, show) -> str, show being any iterable of
#        unit names. The result is source with some function bodies folded
#        (R2); every other line is copied exactly, in order. So any text
#        copied from a shown unit matches source, and a SEARCH/REPLACE patch
#        written against the view applies to source.
#   [R2] A body is folded when its function is not shown:
#        - a top-level function not in show;
#        - a method of an involved class, when "<class>.<method>" is not in
#          show (a class is involved when its name or any of its methods'
#          "<class>.<method>" names is in show); its decorators and def
#          line(s) stay;
#        - a class that is not involved: its whole body.
#        A folded body keeps its docstring, if it has one: the docstring is
#        the folded code's contract, what a model needs to call it or to
#        see that a helper already exists. The folded lines run from the
#        first statement after the docstring (or the first line of the
#        body, without one) to the last line of the def or class. They are
#        replaced by one line: the indentation of the first folded line,
#        then "...  # lines <first>-<last> not shown", then "\n", with
#        <first> and <last> the 1-based line numbers in source.
#   [R3] Nothing is folded when what would be folded is one line, or
#        nothing (a body that is only a docstring), or when the body starts
#        on its def line (`def one(): return 1`): the fold would be no
#        shorter.
#        A function nested in a shown unit is shown with it; one nested in
#        a folded body is folded with it. Imports, the module docstring,
#        other module-level statements, comments and blank lines outside a
#        folded body are always kept.
#   [R4] A name in show that names no unit is ignored. When every unit is
#        shown, the result equals source. Source that does not parse is
#        returned unchanged. It is pure and deterministic, reads no file,
#        and imports only ast and re.
#
# Part 2: a patch written against a view. The model sees one copy of some
# lines, but a folded body may hold the same lines, so its SEARCH would be
# ambiguous on the whole file and the patch would fail for a reason the
# model cannot see. Found in a dry run of the GREEN planner prototype
# (2026-12-17). acezero/utils/patcher.py already takes '### IN: <unit>'
# before a block to match inside one def or class only.
#   [R5] scope_blocks(reply: str, source: str, show) -> str. A SEARCH block
#        starts at a line that is exactly "<<<<<<< SEARCH" and its text runs
#        to the next line that is exactly "=======". A block gets the line
#        "### IN: <unit>" inserted directly before its "<<<<<<< SEARCH" line
#        when all of these hold: the line before it does not start with
#        "###"; its text occurs more than once in source; and exactly one
#        shown unit's lines (from its first decorator, or its def or class
#        line, to its last line) contain the text. A method is preferred to
#        its class: when both a class and one of its methods contain it, the
#        method is the one unit. Nothing else in reply changes, and a source
#        that does not parse gives reply back unchanged.
#
# How the steps map onto the code:
#   from acezero.utils.focused_view import focused_view
#   from acezero.utils.focused_view import scope_blocks
#   "the source" is the Background's doc string followed by one newline:
#   the test file holds it as a module-level constant SOURCE. "the view of
#   <names>" is focused_view(SOURCE, {<names>}), compared with the
#   scenario's doc string followed by one newline, exactly (==).
#
# Pinned text: none (a new module).
#
#   Part 2's scenarios use TWIN, the source
#       def first(x):
#           if x < 1:
#               raise ValueError("x")
#           return x
#
#
#       def second(x):
#           if x < 1:
#               raise ValueError("x")
#           return -x
#   (each line ending in "\n"), held as a module-level constant, and the
#   reply "<<<<<<< SEARCH\n    if x < 1:\n=======\n    if x <= 1:\n>>>>>>> REPLACE\n"
#   as REPLY.
#
# Testing strategy: tests/test_focused_view.py, plain strings; no files.

Feature: A focused view of a module shows the units being worked on and folds the rest

  Background:
    Given the source:
      ```
      """Orders."""
      import re

      LIMIT = 3


      def total(items):
          """Sum them."""
          def add(a, b):
              return a + b
          return sum(items)


      def tax(amount):
          return amount * 0.2


      class Cart:
          """A cart."""

          size = 0

          def add(self, item):
              self.size += 1
              return self.size

          @property
          def empty(self):
              """True when nothing was added."""
              size = self.size
              return size == 0


      class Order:
          def place(self):
              return True


      def one(): return 1
      ```

  @rule-R1 @rule-R2 @rule-R3
  Scenario: Showing one function folds the other functions and classes
    Then the view of "tax" is:
      ```
      """Orders."""
      import re

      LIMIT = 3


      def total(items):
          """Sum them."""
          ...  # lines 9-11 not shown


      def tax(amount):
          return amount * 0.2


      class Cart:
          """A cart."""

          ...  # lines 21-31 not shown


      class Order:
          ...  # lines 35-36 not shown


      def one(): return 1
      ```

  @rule-R2
  Scenario: Showing a method keeps its class's header and members and folds its other methods
    Then the view of "Cart.add" is:
      ```
      """Orders."""
      import re

      LIMIT = 3


      def total(items):
          """Sum them."""
          ...  # lines 9-11 not shown


      def tax(amount):
          return amount * 0.2


      class Cart:
          """A cart."""

          size = 0

          def add(self, item):
              self.size += 1
              return self.size

          @property
          def empty(self):
              """True when nothing was added."""
              ...  # lines 30-31 not shown


      class Order:
          ...  # lines 35-36 not shown


      def one(): return 1
      ```

  @rule-R2
  Scenario: Showing a class keeps its members and folds every method
    Then the view of "Cart" is:
      ```
      """Orders."""
      import re

      LIMIT = 3


      def total(items):
          """Sum them."""
          ...  # lines 9-11 not shown


      def tax(amount):
          return amount * 0.2


      class Cart:
          """A cart."""

          size = 0

          def add(self, item):
              ...  # lines 24-25 not shown

          @property
          def empty(self):
              """True when nothing was added."""
              ...  # lines 30-31 not shown


      class Order:
          ...  # lines 35-36 not shown


      def one(): return 1
      ```

  @rule-R3
  Scenario: A function nested in a shown function is shown with it
    Then the view of "total" is:
      ```
      """Orders."""
      import re

      LIMIT = 3


      def total(items):
          """Sum them."""
          def add(a, b):
              return a + b
          return sum(items)


      def tax(amount):
          return amount * 0.2


      class Cart:
          """A cart."""

          ...  # lines 21-31 not shown


      class Order:
          ...  # lines 35-36 not shown


      def one(): return 1
      ```

  @rule-R3
  Scenario: A method body of one line is not folded
    Then focused_view("class A:\n    def one(self):\n        return 1\n\n    def two(self):\n        return 2\n", {"A.one"}) == "class A:\n    def one(self):\n        return 1\n\n    def two(self):\n        return 2\n"

  @rule-R3
  Scenario: A body of one statement over several lines is folded
    Then focused_view("def long():\n    return (1 +\n            2)\n\n\ndef other():\n    return 0\n", {"other"}) == "def long():\n    ...  # lines 2-3 not shown\n\n\ndef other():\n    return 0\n"

  @rule-R4
  Scenario: Showing every unit gives the source back
    Then the view of "total", "tax", "Cart", "Cart.add", "Cart.empty", "Order", "Order.place", "one" equals the source

  @rule-R4
  Scenario: Names that are not units are ignored
    Then the view of "nope", "<imports>", "Cart.nope" equals the view of no names

  @rule-R4
  Scenario: Source that does not parse is returned unchanged
    Then focused_view("def f(:\n", {"f"}) == "def f(:\n"

  @rule-R1
  Scenario: A patch copied from the view applies to the source
    Given the view of "Cart.add"
    When the lines "        self.size += 1\n        return self.size\n" are copied from it
    Then they occur exactly once in the source

  @rule-R5
  Scenario: A SEARCH that also matches folded code is scoped to the unit shown
    Then scope_blocks(REPLY, TWIN, {"second"}) == "### IN: second\n" + REPLY

  @rule-R5
  Scenario: A SEARCH found in two shown units is left alone
    Then scope_blocks(REPLY, TWIN, {"first", "second"}) == REPLY

  @rule-R5
  Scenario: A block that is already scoped is left alone
    Then scope_blocks("### ALL\n" + REPLY, TWIN, {"second"}) == "### ALL\n" + REPLY

  @rule-R5
  Scenario: A SEARCH that matches once is left alone
    Then scope_blocks("<<<<<<< SEARCH\n    return -x\n=======\n    return 0\n>>>>>>> REPLACE\n", TWIN, {"second"}) is unchanged

  @rule-R5
  Scenario: A method is chosen over its class
    Given the source
    Then scope_blocks("<<<<<<< SEARCH\n        return self.size\n=======\n        return 1\n>>>>>>> REPLACE\n", SOURCE + "\n\ndef extra(self):\n        return self.size\n", {"Cart", "Cart.add"}) starts with "### IN: Cart.add\n<<<<<<< SEARCH\n"

  @rule-R5
  Scenario: A SEARCH inside a shown class is scoped to the class
    Given the source
    Then scope_blocks("<<<<<<< SEARCH\n        return self.size\n=======\n        return 1\n>>>>>>> REPLACE\n", SOURCE + "\n\ndef extra(self):\n        return self.size\n", {"Cart"}) starts with "### IN: Cart\n<<<<<<< SEARCH\n"

  @rule-R5
  Scenario: A source that does not parse gives the reply back unchanged
    Then scope_blocks(REPLY, "def f(:\n", {"f"}) == REPLY
