# Built via:
#   ace tdd --feature features/lint_feedback.feature \
#           --impl acezero/utils/lint_feedback.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Spec lint: tests/test_lint_feedback.py::
# test_lint_prompt_caps_findings_and_reports_remaining_count and
# test_lint_prompt_lists_mixed_ruff_findings_in_order pin prompts that share
# their header line with this spec's examples but list other findings; the
# tests and spec agree, nothing to update.
#
# Lint problems in ACE's output are found while the build runs, as advice,
# and the safe ones are fixed when it ends, instead of surfacing when the
# person tries to commit.
#
# Today (checked 2026-11-02): ACE never lints what it writes; ruff runs only
# in the pre-commit hook. Three builds' test files failed it on the same
# line, `from <module> import *` (F403): red_append,
# state_tracer and lesson_memory, and lesson_memory's
# module also failed B905 (zip without strict=). Each was fixed by hand.
# The star import itself is the pod's doing, not the model's:
# _ensure_test_import prepends it when a test file does not import the
# target module, and it is load-bearing during the build: later cycles'
# tests use names GREEN has not written yet, which a star import picks up
# and a fixed name list would not (NameError, which GREEN cannot fix).
#
# Ruff only parses source; it never runs it. So it runs on the host, not in
# the sandbox, reading the code on stdin with --stdin-filename, from the
# project root so the project's own ruff configuration applies.
#
# 1. Pure functions (acezero/utils/lint_feedback.py, stdlib only: ast, re)
#    parse_ruff_concise(output) -> list[dict]
#      One dict per finding line of `ruff check --output-format concise`,
#      in output order: {"path": str, "line": int, "col": int, "code": str,
#      "message": str, "fixable": bool}. A finding line is
#      "<path>:<line>:<col>: <code> <message>", where code is capital
#      letters then digits; fixable is True when the message starts with
#      "[*] ", which is removed from it. Every other line (the "Found N
#      errors." summary, the "[*] N fixable ..." hint, blank lines) is
#      ignored.
#    lint_prompt(findings, max_items=20) -> str
#      The REFACTOR prompt's lint section:
#        "Lint findings (ruff) in the module; fix each one without changing
#         behaviour:"
#      then one line per finding, in order, "- line <line>: <code> <message>",
#      at most max_items of them; when more were found, a last line
#      "- ... and <n> more". Joined with "\n". "" when findings is [].
#    explicit_imports(test_code, module_name, module_source) -> str
#      The end-of-build replacement for _ensure_test_import's star import:
#      the first top-level line of test_code that is exactly
#      "from <module_name> import *" becomes
#      "from <module_name> import <names>", where names are, sorted and
#      joined with ", ", the names test_code reads but never binds (any
#      scope; parameters, imports, defs, classes, assignments, except/with
#      targets, comprehension targets and match captures all bind) that
#      module_source defines at its top level (def, async def, class, a
#      plain or annotated assignment target, or an import alias). When no
#      such name is used, the line is removed with its newline. test_code
#      is returned unchanged when it has no such line, or when test_code or
#      module_source does not parse. Every other line is kept exactly.
#
# Hand-written after the build (glue). subprocess is blocked in ACE's
# sandbox, and the pod and _build_feature cannot be imported there.
#   - acezero/utils/ruff_runner.py: run_ruff(project_root, rel_path, code, *,
#     fix=False) -> (findings, fixed_code) | None. Runs the project's ruff
#     (<project_root>/.venv/bin/ruff, else ruff on PATH; None when neither
#     exists or it fails to run) as `ruff check --output-format concise
#     --no-cache [--fix] --stdin-filename <rel_path> -`, with cwd
#     project_root and code on stdin; findings come from parse_ruff_concise.
#   - ProjectConfig.lint_in_cycle (.ace/config.yaml `lint_in_cycle: true`,
#     default false): when true, PythonLanguagePod.run_refactor lints the
#     current module with run_ruff and, when there are findings, adds
#     lint_prompt(findings) to both REFACTOR prompts. Advice only: findings
#     never fail a phase, and REFACTOR's own checks are unchanged.
#   - End of every build, in _build_feature after the build and before the
#     snapshot is written, so the snapshot holds the cleaned files: the
#     test file's star import goes through explicit_imports (module_source
#     is the implementation file); then each of the build's existing files
#     goes through run_ruff(..., fix=True), safe fixes only, written back
#     when they change it. The remaining findings are printed as
#     "  Lint: <n> finding(s) left" plus one line each, and stored in the
#     run record as "lint": [{"path", "line", "code", "message"}].
#     Skipped, with no message, when run_ruff returns None.
#   - Tests: tests/test_lint_feedback_wiring.py, by hand.
#
# Not here:
# - Failing a cycle on lint, or linting tests during the build: the star
#   import would fail every cycle.
# - Unsafe fixes (--unsafe-fixes), and formatting (ruff format).
# - Other languages' pods.
#
# Testing strategy:
# - tests/test_lint_feedback.py holds every
#   scenario here and imports only acezero.utils.lint_feedback, with one plain
#   from-import. It never runs ruff or imports subprocess.
# - Call the functions with keyword arguments named exactly as above.
# - Assert exact strings and exact lists of dicts.
#
# Import as:
#   from acezero.utils.lint_feedback import explicit_imports, lint_prompt, parse_ruff_concise

#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-12-08): the end of a build reports the docstrings it
# left missing.
# Build only its scenarios with:
#   ace tdd --feature features/lint_feedback.feature
#     --impl acezero/utils/lint_feedback.py
#     --test tests/test_docstring_lint.py
#     --scenario "The docstring rules"
#     --scenario "Lines the build touched [example 1]"
#     --scenario "Lines the build touched [example 2]"
#     --scenario "Lines the build touched [example 3]"
#     --scenario "Lines the build touched [example 4]"
#     --scenario "Lines the build touched [example 5]"
#     --scenario "A new file reports every missing docstring"
#     --scenario "An existing file reports only what the build touched"
#     --scenario "A docstring the build removed is reported"
#     --scenario "An untouched file reports nothing"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-12-08): GREEN can drop docstrings when it rewrites
# code, and nothing in a build notices. The end-of-build lint pass runs the
# project's own ruff selection, and ACEZero's has no pydocstyle rules, so
# a missing docstring is never reported. Enabling the D rules for the whole
# project isn't an option: `ruff check acezero --select D100,D101,D102,D103`
# finds 208, and all of D100-D107 find 286. A rebuilt rust_language_pod.py had 8 gaps (D100-D107) that
# its first build hadn't; go_language_pod.py has 6.
#
# ruff reports D100 on line 1 and D101-D107 on the line of the class or
# def. So a missing docstring the build is responsible for is one on a line
# the build changed, or on the line just before lines it removed (a
# stripped docstring leaves its def line unchanged).
#
# 2. Pure functions, also in acezero/utils/lint_feedback.py (stdlib only;
#    difflib joins ast and re):
#   [R1] DOCSTRING_CODES = ("D100", "D101", "D102", "D103", "D104",
#        "D105", "D106", "D107").
#   [R2] touched_lines(before, after) -> set[int]: the 1-based line numbers
#        of after that differ from before. Both are split with splitlines()
#        and compared with difflib.SequenceMatcher(None, before_lines,
#        after_lines, autojunk=False).get_opcodes(): "replace" and "insert"
#        give lines j1 + 1 through j2; "delete" gives line j1 (the line just
#        before the removed ones), or 1 when j1 is 0; "equal" gives none.
#   [R3] new_docstring_findings(findings, before, after) -> list[dict]: the
#        findings (parse_ruff_concise dicts, returned unchanged and in
#        order) whose "code" is in DOCSTRING_CODES and, when before is not
#        None, whose "line" is in touched_lines(before, after). With before
#        None (a file the build created) every docstring finding is kept.
#
# Glue, by hand after the build:
#   - acezero/utils/ruff_runner.py: run_ruff gains a keyword select:
#     Sequence[str] = (); when given it adds `--select <codes joined with
#     ",">` (replacing the project's selection for that run).
#   - ProjectConfig.lint_docstrings (.ace/config.yaml `lint_docstrings:
#     true`, default false).
#   - _finish_build_files, when config.lint_docstrings: after the safe
#     fixes, each of the build's .py files that exists and is not a test
#     file (not under config.test_dir, and not named test_*.py or
#     *_test.py) is checked with run_ruff(..., select=DOCSTRING_CODES), and
#     new_docstring_findings(findings, before.get(key) when before is not
#     None, else None, its text) joins the findings left, printed and
#     recorded like the rest.
#   - ACEZero's own .ace/config.yaml sets lint_docstrings: true.
#   - Tests: tests/test_lint_feedback_wiring.py, by hand.
#
# Answers to the issue's open questions: off by default, turned on per
# project (a project may not want docstrings); implementation files only
# (tests don't need D103).
#
# Not here: showing these findings to REFACTOR during the build (the
# lint_in_cycle advice); failing a build on them; other languages.
#
# Testing strategy for part 2: tests/test_docstring_lint.py, importing
#   from acezero.utils.lint_feedback import DOCSTRING_CODES, new_docstring_findings, touched_lines
# Findings are dicts {"path": "m.py", "line": <n>, "col": 1, "code":
# <code>, "message": <message>, "fixable": False}. Assert exact sets and
# exact lists of dicts. Never runs ruff.

#
# ---------------------------------------------------------------------------
# Part 3 (spec 2026-12-08): REFACTOR is shown the docstrings the build
# would leave missing, so it adds them.
# Build only its scenarios, into the pod, with:
#   ace tdd --feature features/lint_feedback.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_docstring_advice.py
#     --scenario "REFACTOR is told about a new file's missing docstrings"
#     --scenario "A file the build left alone gives REFACTOR no docstring advice"
#     --scenario "Docstring advice is off by default"
#     --scenario "Docstring advice follows the lint_in_cycle findings"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-12-08): part 2 reports a build's missing docstrings
# when the build ends, and nothing writes them. REFACTOR's lint advice
# (PythonLanguagePod._lint_feedback, lint_prompt) carries ruff's findings
# with the project's own rule selection, only when lint_in_cycle is on,
# and that selection has no D rules.
#
# 3. PythonLanguagePod (acezero/agents/python_language_pod.py):
#   [R4] It takes a keyword lint_docstrings: bool = False.
#   [R5] At the start of run_red, run_green and run_refactor, the pod
#        records the implementation file's text (None when the file does
#        not exist) under self._key(spec.implementation_file), unless that
#        key is already recorded. So the record is the file as it was when
#        the build's first phase ran.
#   [R6] _lint_feedback(spec, current_code) gives REFACTOR
#        lint_prompt(findings), where findings are, in this order: when
#        lint_in_cycle is on, run_ruff(project_root, rel, current_code)'s
#        findings (today's), less those whose code is in DOCSTRING_CODES
#        when lint_docstrings is also on; then, when lint_docstrings is on,
#        new_docstring_findings(run_ruff(project_root, rel, current_code,
#        select=DOCSTRING_CODES)'s findings, baseline, current_code), where
#        baseline is the text this cycle's GREEN started from
#        (self._cycle_start_impl[(str(implementation_file), cycle_number)])
#        when GREEN ran this cycle, else the recorded text. The refactor
#        scope gate rejects edits to units this cycle's GREEN did not
#        change, so advice on an earlier cycle's code would cost REFACTOR
#        its whole change. A run_ruff that returns None adds nothing; "" when
#        there are no findings or current_code is "". rel is today's
#        (the implementation file relative to the project root, else its
#        name). Both REFACTOR prompts carry it, as today; it stays advice
#        and never fails a phase.
#
# Glue, by hand after the build: acezero/cli/factory.py passes
# lint_docstrings=config.lint_docstrings to PythonLanguagePod.
#
# lint_docstrings alone turns this on, not lint_in_cycle: a project can
# want docstring advice without the rest of ruff's findings (ACEZero leaves
# lint_in_cycle off).
#
# Not here: --edit files' docstrings during the build (part 2 reports
# them at the end); GREEN's prompt; failing a phase on a missing docstring.
#
# Testing strategy for part 3: tests/test_docstring_advice.py. A
# package-layout project under tmp_path: src/__init__.py "", tests/, and
# src/calc.py written per scenario. worker = MagicMock() with
# worker.llm_client = MagicMock(); worker.generate_test returns
# "def test_add():\n    assert True\n"; worker.generate_refactor returns
# the implementation's text unchanged (side_effect=lambda spec,
# current_code, lint: current_code). orchestrator = MagicMock() whose pulse
# returns PhaseResult(passed=False, output="1 failed") for RED and
# PhaseResult(passed=True, output="1 passed") after. The pod is
# PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True,
# use_patch_mode=False, src_dir=tmp_path / "src", ...); the spec is
# PodSpec(feature_requirement="Add", test_file=tmp_path / "tests" /
# "test_calc.py", implementation_file=tmp_path / "src" / "calc.py",
# cycle_number=1). "acezero.utils.ruff_runner.run_ruff" is patched (by
# that string) with fake(project_root, rel_path, code, *, fix=False,
# select=()) returning (DOCS if select else OTHER, code) and recording
# select. DOCS is [{"path": "src/calc.py", "line": 1, "col": 1, "code":
# "D103", "message": "Missing docstring in public function", "fixable":
# False}]; OTHER is [{"path": "src/calc.py", "line": 1, "col": 1, "code":
# "F401", "message": "`os` imported but unused", "fixable": True}]. The
# advice is worker.generate_refactor.call_args.kwargs["lint"].

Feature: Lint feedback during the build and safe fixes at its end
  As ACE
  I want ruff's findings shown to REFACTOR and its safe fixes applied when a build ends
  So that a build's output passes the project's lint, rather than failing it at commit, and its missing docstrings are reported and added

  Scenario: ruff's concise output is parsed into findings
    When parse_ruff_concise is called with output="acezero/utils/x.py:1:8: F401 [*] `os` imported but unused\nsrc/utils/x.py:2:1: F403 `from m import *` used; unable to detect undefined names\nsrc/utils/x.py:5:17: B905 `zip()` without an explicit `strict=` parameter\nFound 3 errors.\n[*] 1 fixable with the `--fix` option.\n"
    Then the result is [{"path": "acezero/utils/x.py", "line": 1, "col": 8, "code": "F401", "message": "`os` imported but unused", "fixable": True}, {"path": "acezero/utils/x.py", "line": 2, "col": 1, "code": "F403", "message": "`from m import *` used; unable to detect undefined names", "fixable": False}, {"path": "acezero/utils/x.py", "line": 5, "col": 17, "code": "B905", "message": "`zip()` without an explicit `strict=` parameter", "fixable": False}]

  Scenario Outline: Output without findings parses to nothing
    When parse_ruff_concise is called with output=<output>
    Then the result is []

    Examples:
      | output                   |
      | ""                       |
      | "All checks passed!\n"   |
      | "Found 0 errors.\n"      |

  Scenario: The lint prompt lists each finding
    When lint_prompt is called with findings=the result of "ruff's concise output is parsed into findings"
    Then the result is "Lint findings (ruff) in the module; fix each one without changing behaviour:\n- line 1: F401 `os` imported but unused\n- line 2: F403 `from m import *` used; unable to detect undefined names\n- line 5: B905 `zip()` without an explicit `strict=` parameter"

  Scenario: The lint prompt is capped
    When lint_prompt is called with those findings and max_items=2
    Then the result is "Lint findings (ruff) in the module; fix each one without changing behaviour:\n- line 1: F401 `os` imported but unused\n- line 2: F403 `from m import *` used; unable to detect undefined names\n- ... and 1 more"

  Scenario: No findings give no lint prompt
    When lint_prompt is called with findings=[]
    Then the result is ""

  Scenario Outline: The star import becomes the names the test uses from the module
    Given MODULE is "import os\nfrom pathlib import Path\n\nLIMIT = 3\nsize: int = 0\n\n\ndef add(a, b):\n    return a + b\n\n\nclass Cart:\n    pass\n"
    When explicit_imports is called with test_code=<test_code>, module_name="src.calc" and module_source=MODULE
    Then the result is <result>

    Examples:
      | test_code | result |
      | "from src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n    assert Cart()\n" | "from src.calc import Cart, add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n    assert Cart()\n" |
      | "import pytest\nfrom src.calc import *\n\n\ndef test_a(tmp_path):\n    with pytest.raises(TypeError):\n        add(LIMIT)\n" | "import pytest\nfrom src.calc import LIMIT, add\n\n\ndef test_a(tmp_path):\n    with pytest.raises(TypeError):\n        add(LIMIT)\n" |
      | "from src.calc import *\n\n\ndef test_a():\n    add = lambda a, b: 0\n    assert add(1, 2) == 0\n" | "\n\ndef test_a():\n    add = lambda a, b: 0\n    assert add(1, 2) == 0\n" |
      | "from src.calc import *\n\n\ndef test_a():\n    assert Path('x') and os.sep and size == 0\n" | "from src.calc import Path, os, size\n\n\ndef test_a():\n    assert Path('x') and os.sep and size == 0\n" |
      | "from src.calc import *\n\n\ndef test_a():\n    assert missing() == 1\n" | "\n\ndef test_a():\n    assert missing() == 1\n" |

  Scenario Outline: Files without the star import, or that do not parse, are left alone
    When explicit_imports is called with test_code=<test_code>, module_name="src.calc" and module_source=<module_source>
    Then the result is <test_code>

    Examples:
      | test_code | module_source |
      | "from src.calc import add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n" | "def add(a, b):\n    return a + b\n" |
      | "from src.other import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n" | "def add(a, b):\n    return a + b\n" |
      | "if True:\n    from src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n" | "def add(a, b):\n    return a + b\n" |
      | "from src.calc import *\n\n\ndef test_a(:\n" | "def add(a, b):\n    return a + b\n" |
      | "from src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n" | "def add(a, b:\n" |

  @rule-R1
  Scenario: The docstring rules
    Then DOCSTRING_CODES == ("D100", "D101", "D102", "D103", "D104", "D105", "D106", "D107")

  @rule-R2
  Scenario Outline: Lines the build touched
    When touched_lines is called with before=<before> and after=<after>
    Then the result is <lines>

    Examples:
      | before | after | lines |
      | "class A:\n    \"\"\"A.\"\"\"\n\n    def old(self):\n        return 1\n" | "class A:\n    \"\"\"A.\"\"\"\n\n    def old(self):\n        return 1\n\n    def new(self):\n        return 2\n" | {6, 7, 8} |
      | "def f():\n    \"\"\"Doc.\"\"\"\n    return 1\n" | "def f():\n    return 1\n" | {1} |
      | "\"\"\"Mod.\"\"\"\nX = 1\n" | "X = 1\n" | {1} |
      | "def f():\n    return 1\n" | "def f():\n    return 1\n" | set() |
      | "" | "a = 1\nb = 2\n" | {1, 2} |

  @rule-R3
  Scenario: A new file reports every missing docstring
    Given findings [{"path": "m.py", "line": 3, "col": 1, "code": "E501", "message": "Line too long (99 > 88)", "fixable": False}, {"path": "m.py", "line": 1, "col": 1, "code": "D103", "message": "Missing docstring in public function", "fixable": False}, {"path": "m.py", "line": 7, "col": 1, "code": "D102", "message": "Missing docstring in public method", "fixable": False}]
    When new_docstring_findings is called with those findings, before=None and after="x = 1\n"
    Then the result is [{"path": "m.py", "line": 1, "col": 1, "code": "D103", "message": "Missing docstring in public function", "fixable": False}, {"path": "m.py", "line": 7, "col": 1, "code": "D102", "message": "Missing docstring in public method", "fixable": False}]

  @rule-R3
  Scenario: An existing file reports only what the build touched
    Given findings [{"path": "m.py", "line": 4, "col": 1, "code": "D102", "message": "Missing docstring in public method", "fixable": False}, {"path": "m.py", "line": 7, "col": 1, "code": "D102", "message": "Missing docstring in public method", "fixable": False}]
    When new_docstring_findings is called with those findings, before="class A:\n    \"\"\"A.\"\"\"\n\n    def old(self):\n        return 1\n" and after="class A:\n    \"\"\"A.\"\"\"\n\n    def old(self):\n        return 1\n\n    def new(self):\n        return 2\n"
    Then the result is [{"path": "m.py", "line": 7, "col": 1, "code": "D102", "message": "Missing docstring in public method", "fixable": False}]

  @rule-R3
  Scenario: A docstring the build removed is reported
    Given findings [{"path": "m.py", "line": 1, "col": 1, "code": "D103", "message": "Missing docstring in public function", "fixable": False}]
    When new_docstring_findings is called with those findings, before="def f():\n    \"\"\"Doc.\"\"\"\n    return 1\n" and after="def f():\n    return 1\n"
    Then the result is [{"path": "m.py", "line": 1, "col": 1, "code": "D103", "message": "Missing docstring in public function", "fixable": False}]

  @rule-R3
  Scenario: An untouched file reports nothing
    Given findings [{"path": "m.py", "line": 1, "col": 1, "code": "D103", "message": "Missing docstring in public function", "fixable": False}]
    When new_docstring_findings is called with those findings, before="def f():\n    return 1\n" and after="def f():\n    return 1\n"
    Then the result is []

  @rule-R4
  @rule-R5
  @rule-R6
  Scenario: REFACTOR is told about a new file's missing docstrings
    Given src/calc.py does not exist and the pod has lint_docstrings=True
    When run_red runs, then src/calc.py is written as "def add(a, b):\n    return a + b\n", then run_refactor runs
    Then the advice is "Lint findings (ruff) in the module; fix each one without changing behaviour:\n- line 1: D103 Missing docstring in public function"

  @rule-R5
  @rule-R6
  Scenario: A file the build left alone gives REFACTOR no docstring advice
    Given src/calc.py is "def add(a, b):\n    return a + b\n" and the pod has lint_docstrings=True
    When run_red runs, then run_refactor runs with src/calc.py unchanged
    Then the advice is ""

  @rule-R4
  Scenario: Docstring advice is off by default
    Given src/calc.py does not exist and the pod is built without lint_docstrings or lint_in_cycle
    When run_red runs, then src/calc.py is written as "def add(a, b):\n    return a + b\n", then run_refactor runs
    Then the advice is "" and run_ruff was never called

  @rule-R6
  Scenario: Docstring advice follows the lint_in_cycle findings
    Given src/calc.py does not exist and the pod has lint_docstrings=True and lint_in_cycle=True
    When run_red runs, then src/calc.py is written as "def add(a, b):\n    return a + b\n", then run_refactor runs
    Then the advice is "Lint findings (ruff) in the module; fix each one without changing behaviour:\n- line 1: F401 `os` imported but unused\n- line 1: D103 Missing docstring in public function"

  @rule-R6
  Scenario: Docstring advice covers only this cycle's GREEN change
    Given src/calc.py does not exist and the pod has lint_docstrings=True
    When run_red runs for cycle 1, then src/calc.py is written as "def add(a, b):\n    return a + b\n", then run_red and run_green run for cycle 2 with GREEN writing "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n", then run_refactor runs for cycle 2, and ruff reports D103 on lines 1 and 5
    Then the advice is "Lint findings (ruff) in the module; fix each one without changing behaviour:\n- line 5: D103 Missing docstring in public function"

  @rule-R6
  Scenario: A project that selects D rules sees each docstring finding once
    Given src/calc.py is "def old():\n    return 0\n" and the pod has lint_docstrings=True and lint_in_cycle=True
    When run_red runs, then src/calc.py is written as "def old():\n    return 0\n\n\ndef new():\n    return 1\n", then run_refactor runs, and the project's own selection reports F401 on line 1 and D103 on lines 1 and 5
    Then the advice is "Lint findings (ruff) in the module; fix each one without changing behaviour:\n- line 1: F401 `os` imported but unused\n- line 5: D103 Missing docstring in public function"
