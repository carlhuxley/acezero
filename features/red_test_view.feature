# Built 2026-12-23 with:
#   ace tdd --feature features/red_test_view.feature \
#           --impl acezero/utils/red_test_view.py \
#           --model openrouter/openai/gpt-6-luna-pro
# The config key and RED's prompt (below the rules) are written by hand:
# prompts and wiring are glue that ACE's sandbox can't test.
#
# Issue #53. RED's prompt carries the whole existing test file in every
# cycle, so its cost grows with the square of the scenario count. On a
# downstream build of 51 scenarios (2026-12-20) RED was 66% of the $1.40
# cost, and by the last cycle the test file was 180,769 of the RED
# prompt's 242,090 characters. In the build of 2026-12-21 the 52 RED
# prompts came to 3,543,204 characters, rising from 27,450 to 114,180.
#
# RED appends one test (features/red_append.feature), so it needs the
# file's imports, fixtures, helpers and data, the names of the tests
# that exist, and an example or two of how a test is written; it does not
# need every test body. acezero/utils/focused_view.py already folds the
# bodies of the definitions it is not asked to show into one line,
# "...  # lines <a>-<b> not shown", keeping decorators, def lines and
# leading comments. This reuses it. On that build's final test file
# (2,496 lines, 51 tests) the view is 654 lines, 41% of the characters.
#
# Rules, all in the new pure module acezero/utils/red_test_view.py
# (stdlib and acezero.utils only):
#   [R1] red_test_view(source: str, examples: int = 2) -> str: the test
#        file with the body of every test folded except the last
#        `examples` tests in source order, by one call to
#        acezero.utils.focused_view.focused_view(source, show), where show
#        names everything to keep whole; the module does no folding of its
#        own (a first build re-implemented it, and folded one-line bodies
#        that focused_view leaves). A test is a
#        module-level function whose name starts "test", or a method whose
#        name starts "test" of a module-level class whose name starts
#        "Test"; a method counts as "<Class>.<method>" for focused_view.
#        Everything else is shown whole: imports, module-level
#        assignments and data, fixtures and other helper functions,
#        classes that are not Test classes, and the methods of a Test
#        class that are not tests (setup_method, fixtures).
#   [R2] A Test class is never folded as a whole: its name is always
#        shown, so each of its tests keeps its def line, and only the
#        bodies of its folded tests are replaced.
#   [R3] The source is returned unchanged when it has no more than
#        `examples` tests, or when it does not parse.
#
# Glue, by hand, with its own tests:
#   - The config key red_test_view (bool, default true); false sends the
#     whole file as today. Passed by the factory to WorkerAgent, whose own
#     default is false, so a WorkerAgent built without it is unchanged.
#   - When on, RED's prompt shows red_test_view(existing_code) in place
#     of the file, under "Existing tests (already in the file; only the
#     last two tests and the fixtures and helpers are shown whole, the
#     other bodies are folded):". The rest of the prompt, the append rule
#     and red_guard's checks of the file on disk do not change.
#   - prompt_sections' prefix for that section loses its closing "):" so
#     both headings count as "Existing tests" (one string in
#     SECTION_HEADERS; features/prompt_sections.feature R2 amended to match).
#
# Out of scope: the issue's other two fixes (one parametrised cycle for
# all of a Scenario Outline's rows, and a cost limit), choosing the
# example tests by similarity to the scenario, the TypeScript pod, and
# the unexplained charge of cycle 1.
#
# Acceptance check (after the build): rebuild the downstream module in a
# scratch copy with its own models, as the 2026-12-21 build was, and
# compare the RED prompt characters summed from the prompt_context
# events, RED's cost, the scenarios passed, and the hand-written rule
# cases failing (7 of 23 last time).
#
# Acceptance result (2026-12-23, against the 2026-12-20 build, whose log
# is the one that was kept): RED's prompts came to 4,330,433 characters,
# down from 7,246,838 (40%), and the last one to 111,326, down from
# 242,090. RED cost $0.71, down from $0.92, and the build $1.01, down from
# $1.40; some of that is fewer GREEN and REFACTOR calls (35 scenarios
# already satisfied, 23 before). 50 of 51 scenarios passed; the planner
# refused the other (issue #49), before RED. The hand-written rule cases
# failing fell from 12 to 2, but other changes since then may explain it.
# RED's tests caught 128 of 137 mutants of the hand-written module, the
# earlier build's 131; one new test was left out because it fails on that
# module, asserting something untrue of the parser. In the build GREEN met
# that test by replacing the parser's function from the new module. The
# earlier build's tests make similar assertions, so folding isn't the
# likely cause, but one build can't rule it out.
#
# Import as:
#   from acezero.utils.red_test_view import red_test_view
# Uses:
#   from acezero.utils.focused_view import focused_view

Feature: Show RED the test file with most test bodies folded
  As someone paying for a build
  I want RED's prompt to grow with the number of test names, not test bodies
  So that a long spec's build doesn't cost the square of its scenario count

  @rule-R1
  Scenario: All but the last two tests are folded, and fixtures stay whole
    Given source is:
      """
      import pytest

      from src.kinds import kind


      @pytest.fixture
      def titles():
          names = ["Birth Index", "1939 Register"]
          return names


      def test_birth(titles):
          result = kind(titles[0])
          assert result == "birth"


      def test_census(titles):
          result = kind(titles[1])
          assert result == "census"


      @pytest.mark.parametrize("title", ["Deaths", "Death Index"])
      def test_death(title):
          result = kind(title)
          assert result == "death"
      """
    When red_test_view(source) is called
    Then the result is:
      """
      import pytest

      from src.kinds import kind


      @pytest.fixture
      def titles():
          names = ["Birth Index", "1939 Register"]
          return names


      def test_birth(titles):
          ...  # lines 13-14 not shown


      def test_census(titles):
          result = kind(titles[1])
          assert result == "census"


      @pytest.mark.parametrize("title", ["Deaths", "Death Index"])
      def test_death(title):
          result = kind(title)
          assert result == "death"
      """

  @rule-R1
  Scenario: With no examples every test body is folded
    Given source is "def helper():\n    value = 1\n    return value\n\n\ndef test_one():\n    value = helper()\n    assert value == 1\n"
    When red_test_view(source, 0) is called
    Then the result is "def helper():\n    value = 1\n    return value\n\n\ndef test_one():\n    ...  # lines 7-8 not shown\n"

  @rule-R2
  Scenario: A Test class keeps its setup and every test's def line
    Given source is:
      """
      from src.kinds import kind


      class TestKinds:
          def setup_method(self):
              self.title = "Birth Index"
              self.other = "x"

          def test_birth(self):
              result = kind(self.title)
              assert result == "birth"

          def test_other(self):
              result = kind(self.other)
              assert result == "other"


      def test_census():
          result = kind("1939 Register")
          assert result == "census"
      """
    When red_test_view(source, 1) is called
    Then the result is:
      """
      from src.kinds import kind


      class TestKinds:
          def setup_method(self):
              self.title = "Birth Index"
              self.other = "x"

          def test_birth(self):
              ...  # lines 10-11 not shown

          def test_other(self):
              ...  # lines 14-15 not shown


      def test_census():
          result = kind("1939 Register")
          assert result == "census"
      """

  @rule-R3
  Scenario: A file with no more tests than examples is unchanged
    Given source is "def test_one():\n    value = 1\n    assert value == 1\n\n\ndef test_two():\n    value = 2\n    assert value == 2\n"
    When red_test_view(source) is called
    Then the result is the source unchanged

  @rule-R3
  Scenario: A file that does not parse is unchanged
    When red_test_view("def test_one(:\n    pass\n") is called
    Then the result is "def test_one(:\n    pass\n"

  @rule-R2
  Scenario: A Test class with only tests and a class with no methods are not folded whole
    Given source is "from dataclasses import dataclass\n\n\n@dataclass\nclass Row:\n    title: str\n    kind: str\n\n\nclass TestRows:\n    def test_birth(self):\n        row = Row('Birth Index', 'birth')\n        assert row.kind == 'birth'\n\n    def test_death(self):\n        row = Row('Deaths', 'death')\n        assert row.kind == 'death'\n"
    When red_test_view(source, 1) is called
    Then the result is "from dataclasses import dataclass\n\n\n@dataclass\nclass Row:\n    title: str\n    kind: str\n\n\nclass TestRows:\n    def test_birth(self):\n        ...  # lines 12-13 not shown\n\n    def test_death(self):\n        row = Row('Deaths', 'death')\n        assert row.kind == 'death'\n"
