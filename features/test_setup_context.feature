# Issue #114. Build in two passes:
#   Pass 1, the pure module ([R1]-[R6]):
#   ace tdd --feature features/test_setup_context.feature
#     --impl acezero/utils/test_setup_context.py
#     --scenario "Helpers and fixtures of a test file that imports the module are shown"
#     --scenario "Files that do not import the module, do not parse, or have no helpers give nothing"
#     --scenario "Only top-level helpers are shown"
#     --scenario "A file importing a name the scenarios mention comes first"
#     --scenario "A name mentioned only in the header does not count"
#     --scenario "With equal scores the module's own test file comes first"
#     --scenario "Modules take turns and the budget skips what does not fit"
#     --scenario "Nothing to show gives an empty string"
#     --scenario "The function reads no files"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 9 of 9 (2026-11-15, $0.10; 6 already satisfied). Review
#   found a 4,000 default budget, a budget that counted only helpers, and
#   one score summed over all modules; rebuild the three scenarios below
#   them with --scenario (their rebuild left an 8,000 default, which the
#   first's 6,000-character example allowed, and the file-name preference
#   still across modules; both fixed by hand, the example now 14,000):
#     "The default budget is 16,000 characters"
#     "The budget counts the whole section"
#     "Each module ranks its files by its own names"
#   Pass 2 built 3 of 3 (2026-11-15, $0.07), but GREEN wrote its own
#   test_setup_context in factory.py: this spec did not say where the
#   function lives, so its signature never reached the prompt. Replaced by
#   hand with the pass 1 import; the import line below now names it.
#   Pass 2, the wiring ([R7], [R8]):
#   ace tdd --feature features/test_setup_context.feature
#     --impl acezero/cli/factory.py
#     --test tests/test_factory_collaborator_context.py
#     --scenario "RED's context gets the setup code of the target's tests"
#     --scenario "The --edit files' tests are included after the target's"
#     --scenario "Without tests for the touched modules the context is unchanged"
#     --model openrouter/openai/gpt-6-luna-pro
#
# RED is shown how existing tests already build the objects a build
# touches, so it reuses those shapes instead of inventing test doubles.
#
# Today (checked 2026-11-15): RED gets one prompt with no tools. It holds
# the scenario, signature summaries of the modules the build touches
# (TDDRunHandle.collaborator_context in acezero/cli/factory.py, #83) and the
# test file it appends to. It does not see the helpers and fixtures in
# other test files. In #111 pass 2 (2026-11-14) the new tests/test_config.py
# never saw make_pod (tests/test_python_language_pod.py) or _patch_deps
# (tests/test_cli_project.py). RED invented doubles such as
# SimpleNamespace(llm_client=object()); 4 of 5 failures were those doubles,
# and GREEN added a guard to PythonLanguagePod.__init__ to fit one.
# A hand-tagged log of build failures has 8 more such cycles.
#
# A prototype of these rules on #111 pass 2's five modules, against the
# spec before its helpers were named, picks within 16,000 characters
# tests/test_python_language_pod.py, tests/test_project_builder.py and
# tests/test_cli_project.py (the three it needed) and
# tests/test_build_paths_wiring.py, whose _stub_handle is the shape the
# features/pre_build_check.feature failures got wrong.
#
# acezero/utils/test_setup_context.py (new), pure and stdlib only (ast, re),
# one public function:
#   test_setup_context(modules: list[str], test_files: dict[str, str],
#                      feature_text: str, budget: int = 16_000) -> str
# modules are dotted module names in priority order (the build target
# first); test_files maps each test file's path (as given, e.g.
# "tests/test_widget.py") to its source; feature_text is the .feature
# file's text.
#
#   [R1] A test file belongs to a module when its source parses with
#        ast.parse and imports the module in one of the ways
#        acezero/utils/spec_lint.py's pinned_text_findings accepts (its
#        rule R2): `import <module>` or a submodule, `from <module> import
#        ...` or from a submodule, or `from <parent package> import <last
#        part>`. A file that does not parse is skipped.
#   [R2] A file's section is its path, its top-level import statements and
#        its helpers. Helpers are the top-level def and async def statements
#        whose name does not start with "test", in file order, each as its
#        source lines from its first decorator line (or its def line) to
#        its last line. Defs inside classes are not helpers. A file with no
#        helpers has no section. The section's text is exactly
#          "\n".join([f"# {path}", *imports]) + "\n"
#          + "".join("\n" + helper + "\n" for helper in helpers)
#        where each import is that statement's source text.
#   [R3] For each module, its files are ranked by, in order:
#        - score, highest first: how many distinct names the file imports
#          from the module appear as whole words (regex \b) in feature_text
#          from its "Feature:" line on (the whole text if it has none). The
#          names are those after `import` in `from <module or submodule>
#          import ...`, and the last part of the module name for the other
#          two import forms;
#        - the file whose name (after the last "/") is f"test_{last part}.py"
#          before the others;
#        - path, ascending.
#   [R4] Sections are taken in turns: first the top-ranked file of each
#        module, in the order of modules, then each module's second file,
#        and so on. A file already taken is not taken again. A section that
#        would take the total length of the taken sections over budget is
#        skipped, and later ones may still fit.
#   [R5] With no section taken it returns "". Otherwise it returns exactly
#          "Setup code from existing tests of the modules this build "
#          "touches. Build objects and test doubles the way these helpers "
#          "and fixtures do; don't invent other shapes for them:\n"
#          "```python\n" + "\n".join(sections) + "```"
#        with the sections in the order they were taken.
#   [R6] It reads no files and changes nothing else.
#
# acezero/cli/factory.py, TDDRunHandle.collaborator_context, calling the
# pass 1 function (not a copy of it):
#   from acezero.utils.test_setup_context import test_setup_context
#   [R7] After its two blocks (the signature summary and the callers), it
#        adds test_setup_context(modules, test_files, feature_text) as one
#        more block, when that is not "". modules are self._module_name of
#        impl_file and then of each self.edit_files entry, for those files
#        that exist, skipping None and repeats. test_files maps every *.py
#        under self.test_dir, in sorted order, to its text, keyed by its
#        path relative to self.project_root (self.test_dir.parent when
#        project_root is None) in POSIX form; a file that cannot be read as
#        UTF-8 is skipped. Blocks are still joined with "\n\n", and the
#        method returns None only when no block has text.
#   [R8] Nothing else changes: the signature and caller blocks, their
#        budget (_COLLABORATOR_CONTEXT_BUDGET), caller_modules and every
#        prompt are as today; the setup block has its own 16,000-character
#        budget.
#
# Tests for [R1]-[R6] call test_setup_context directly with test_files
# written out in the test as Python strings; no files, no doubles. The
# examples use module "acezero.utils.widget" and this file, "tests/test_widget.py":
#   "import pytest\nfrom acezero.utils.widget import Widget\n\n\n"
#   "def make_widget(size=1):\n    return Widget(size=size)\n\n\n"
#   "@pytest.fixture\ndef widget():\n    return make_widget()\n\n\n"
#   "def test_size(widget):\n    assert widget.size == 1\n"
# whose section is exactly
#   "# tests/test_widget.py\nimport pytest\nfrom acezero.utils.widget import Widget\n"
#   "\ndef make_widget(size=1):\n    return Widget(size=size)\n"
#   "\n@pytest.fixture\ndef widget():\n    return make_widget()\n"
# Tests for [R7] and [R8] go in tests/test_factory_collaborator_context.py
# and use its _write(root, rel, text) and _handle(root, edit_files=...)
# helpers (package layout, project_root=root, test_dir=root / "tests").
#
# Not in scope: GREEN's and REFACTOR's prompts (they already get the same
# dependency_context), conftest.py fixtures used by name only, and ace
# project's batch path.

Feature: RED sees how existing tests build the objects a build touches
  As someone running ace tdd on modules that already have tests
  I want RED to see the helpers and fixtures those tests use
  So that new tests reuse real shapes instead of inventing doubles the code then bends to fit

  @rule-R1 @rule-R2 @rule-R5
  Scenario: Helpers and fixtures of a test file that imports the module are shown
    Given test_files holding only tests/test_widget.py as in the header
    When test_setup_context runs for ["acezero.utils.widget"] with an empty feature_text
    Then it returns exactly the [R5] text with that file's section from the header as the only section

  @rule-R1 @rule-R2
  Scenario: Files that do not import the module, do not parse, or have no helpers give nothing
    Given tests/test_other.py, which imports acezero.utils.gadget and has a helper make_gadget
    And tests/test_broken.py, whose source is "def broken(:\n"
    And tests/test_plain.py, which imports acezero.utils.widget and defines only test_plain
    When test_setup_context runs for ["acezero.utils.widget"]
    Then it returns ""

  @rule-R2
  Scenario: Only top-level helpers are shown
    Given tests/test_widget.py importing acezero.utils.widget, with a top-level async def make_async_widget, and a class TestWidget whose method _build is not top-level
    When test_setup_context runs for ["acezero.utils.widget"]
    Then the result contains "async def make_async_widget" and does not contain "def _build"

  @rule-R3
  Scenario: A file importing a name the scenarios mention comes first
    Given tests/test_aaa.py, importing helper_fn from acezero.utils.widget, with a helper make_a
    And tests/test_zzz.py, importing Widget from acezero.utils.widget, with a helper make_z
    And a feature_text whose step says "Given a Widget of size 2"
    When test_setup_context runs for ["acezero.utils.widget"]
    Then the section for tests/test_zzz.py comes before the section for tests/test_aaa.py

  @rule-R3
  Scenario: A name mentioned only in the header does not count
    Given tests/test_aaa.py, importing helper_fn from acezero.utils.widget, with a helper make_a
    And tests/test_zzz.py, importing Widget from acezero.utils.widget, with a helper make_z
    And a feature_text that mentions Widget only in a comment line before "Feature:"
    When test_setup_context runs for ["acezero.utils.widget"]
    Then the section for tests/test_aaa.py comes before the section for tests/test_zzz.py

  @rule-R3
  Scenario: With equal scores the module's own test file comes first
    Given tests/test_alpha.py and tests/unit/test_widget.py, both importing Widget from acezero.utils.widget and each with one helper
    When test_setup_context runs for ["acezero.utils.widget"] with an empty feature_text
    Then the section for tests/unit/test_widget.py comes before the section for tests/test_alpha.py

  @rule-R4
  Scenario: Modules take turns and the budget skips what does not fit
    Given module "acezero.a" with files tests/test_a.py and tests/test_a2.py, and module "acezero.b" with file tests/test_b.py, each with one helper
    When test_setup_context runs for ["acezero.a", "acezero.b"] with a budget larger than all three sections
    Then the sections come in the order tests/test_a.py, tests/test_b.py, tests/test_a2.py
    And with a budget that fits tests/test_a.py and tests/test_a2.py but not also tests/test_b.py, whose helper is longest, the sections are tests/test_a.py then tests/test_a2.py

  @rule-R4
  Scenario: The default budget is 16,000 characters
    Given tests/test_widget.py as in the header plus a helper make_big whose body is a string literal of 14,000 "x" characters
    When test_setup_context runs for ["acezero.utils.widget"] without a budget argument
    Then the result contains "def make_big"
    And with budget=13000 it returns ""

  @rule-R4
  Scenario: The budget counts the whole section
    Given test_files holding only tests/test_widget.py as in the header
    When test_setup_context runs for ["acezero.utils.widget"] with budget equal to the length of that file's section from the header
    Then it returns that section
    And with a budget one character smaller it returns ""

  @rule-R3 @rule-R4
  Scenario: Each module ranks its files by its own names
    Given tests/test_x.py, importing thing from acezero.a and Bee from acezero.b, with a helper make_x
    And tests/test_w.py, importing Ant from acezero.a, with a helper make_w
    And a feature_text whose step says "Given a Bee"
    When test_setup_context runs for ["acezero.a", "acezero.b"]
    Then the section for tests/test_w.py comes before the section for tests/test_x.py

  @rule-R5
  Scenario: Nothing to show gives an empty string
    When test_setup_context runs for [] with test_files holding tests/test_widget.py as in the header
    Then it returns ""

  @rule-R6
  Scenario: The function reads no files
    Given test_files naming paths that do not exist on disk, holding the tests/test_widget.py source
    When test_setup_context runs for ["acezero.utils.widget"]
    Then it returns one section, without opening any file

  @rule-R7
  Scenario: RED's context gets the setup code of the target's tests
    Given a package-layout project with acezero/utils/widget.py defining class Widget and tests/test_widget.py as in the header
    When collaborator_context runs for impl_file acezero/utils/widget.py with an empty feature text
    Then the context contains "Setup code from existing tests of the modules this build touches." and "# tests/test_widget.py" and "def make_widget(size=1):"
    And that setup block comes after the "Real API of the project modules this build touches" block

  @rule-R7
  Scenario: The --edit files' tests are included after the target's
    Given a package-layout project with acezero/utils/widget.py, acezero/utils/gadget.py, tests/test_widget.py as in the header, and tests/test_gadget.py importing Gadget from acezero.utils.gadget with a helper make_gadget
    When collaborator_context runs for impl_file acezero/utils/widget.py on a handle with edit_files [acezero/utils/gadget.py]
    Then "# tests/test_widget.py" comes before "# tests/test_gadget.py" in the context

  @rule-R8
  Scenario: Without tests for the touched modules the context is unchanged
    Given a package-layout project with acezero/utils/widget.py and an empty tests directory
    When collaborator_context runs for impl_file acezero/utils/widget.py
    Then the context does not contain "Setup code from existing tests"
    And it still starts with "Real API of the project modules this build touches"
