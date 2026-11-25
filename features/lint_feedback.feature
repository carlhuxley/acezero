# Built via:
#   ace tdd --feature features/lint_feedback.feature \
#           --impl acezero/utils/lint_feedback.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Spec lint (#112): tests/test_lint_feedback.py::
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

Feature: Lint feedback during the build and safe fixes at its end
  As ACE
  I want ruff's findings shown to REFACTOR and its safe fixes applied when a build ends
  So that a build's output passes the project's lint, rather than failing it at commit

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
