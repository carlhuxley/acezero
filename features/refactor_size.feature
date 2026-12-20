# Built 2026-12-20 with:
#   ace tdd --feature features/refactor_size.feature \
#           --impl acezero/utils/refactor_size.py \
#           --edit acezero/agents/python_language_pod.py \
#           --test tests/test_refactor_size.py \
#           --model openrouter/openai/gpt-6-luna-pro
# The glue below the rules (config key, factory, REFACTOR prompts) is
# written by hand: WorkerAgent's prompts and the CLI can't be built or
# tested in ACE's sandbox.
#
# Real failure this addresses: REFACTOR is told to refactor "for clarity"
# and nothing checks what it returns except the tests, so it splits code
# into one-line helpers, names constants used once and repeats checks. On
# a downstream build on 2026-12-20 (51 cycles, trace off, GREEN on
# gpt-6-luna-pro, REFACTOR on qwen4-35b-a3b and gpt-6-luna-pro), 22
# refactors were kept, and replaying them through code_size (R1) shows 21
# made the code bigger. The one that shrank it took 67 nodes off; the
# others added 822. REFACTOR wrote a quarter of the final module's 2,982
# nodes (735 lines). A hand-written replacement that passes the same
# generated tests is 1,395 nodes over two files. The replay is an estimate:
# with those refactors dropped, later GREEN cycles would have started from
# different code. GREEN's own wordiness is a separate problem.
#
# Rules:
#   [R1] code_size(source: str) -> int: the number of nodes ast.walk
#        yields for ast.parse(source), leaving out each docstring: the
#        first statement of a module, class or function body when it is an
#        expression whose value is a str constant, and every node under it.
#        Comments, blank lines and line breaks change nothing; so does
#        renaming. A str expression that is not a body's first statement
#        counts. Raises SyntaxError when source does not parse. Stdlib
#        only.
#   [R2] refactor_growth(green: str, refactored: str) -> tuple[int, int]
#        | None: (code_size(green), code_size(refactored)) when the
#        refactor makes the code bigger, else None (same size or smaller).
#        None when either source does not parse: the sandbox run reports
#        the real error.
#   [R3] PythonLanguagePod.run_refactor, after the "refactor scope" gate
#        and before the sandbox run: with the check on (R4), record the gate
#        "refactor size". If refactor_growth(current_code, refactored_code)
#        is (before, after), the gate fails with detail
#        "made the code bigger: {before} to {after} code nodes", and the
#        refactor is dropped through _refactor_skipped with that detail,
#        so GREEN's code stays and the cycle stands; the sandbox is not
#        run. Otherwise the gate passes with no detail and REFACTOR goes on
#        as today. A "no changes" reply records no such gate.
#   [R4] PythonLanguagePod takes refactor_size_check: bool = False, and
#        the check is on only when it is True. With False the gate is not
#        recorded and REFACTOR behaves as today, so the many existing pod
#        tests whose scripted refactors grow the code are unchanged. Real
#        builds get True from the config key below, which defaults to on.
#
# Glue, by hand, with its own tests:
#   - The config key refactor_size_check (default true) reaches
#     the pod through build_agent, like mutation_advice, so the check is
#     on in real builds unless the config turns it off.
#   - With the check on, both REFACTOR prompts (whole-file and
#     patch) end their instructions with:
#     "A refactor that makes the code bigger is dropped. Size is counted
#     in syntax nodes, so comments, docstrings and line breaks are free.
#     Shrink the code or leave it: remove duplication and dead code, and
#     inline a helper or constant used once. Do not split code into more
#     functions or name a value used once."
#     The patch prompt adds: "If nothing makes it smaller, output
#     NO_CHANGES." With the check off the prompts are as today.
#
# Out of scope: GREEN's wordiness (see features/helper_index.feature), and
# other languages' pods.
#
# Acceptance check (after the build): rebuild the downstream project's
# evidence report module in a scratch copy, as in the replay above, and
# compare the module's code_size and the REFACTOR gate results.
#
# Testing strategy:
# - code_size and refactor_growth are pure string-in, value-out tests.
# - Pod scenarios use tests/test_python_language_pod.py's make_pod helper
#   (MagicMock worker and orchestrator, tmp_path project): write the impl
#   file, turn patch mode off so the worker's generate_refactor return
#   value is the refactored code, run run_refactor, and check orchestrator.pulse calls, last_gates and the
#   file on disk.
#
# Import as:
#   from acezero.utils.refactor_size import code_size, refactor_growth
#   from acezero.agents.python_language_pod import PythonLanguagePod

Feature: REFACTOR may not make the code bigger
  As the TDD cycle
  I want a refactor that grows the code dropped
  So that REFACTOR removes duplication instead of adding helpers and names

  @rule-R1
  Scenario: Docstrings, comments, blank lines and line breaks are not counted
    Given plain is "def f(x):\n    return x + 1\n"
    When code_size is called on plain, on "def f(x):\n    \"\"\"Add one.\"\"\"\n    # one more\n\n    return x + 1\n", on "\"\"\"Adds.\"\"\"\n\ndef f(x):\n    return x + 1\n" and on "def f(x):\n    return (\n        x\n        + 1\n    )\n"
    Then each result is 10

  @rule-R1
  Scenario: Renaming does not change the size
    When code_size("def f(value):\n    return value + 1\n") is called
    Then the result is 10

  @rule-R1
  Scenario: A string that is not a docstring is counted
    When code_size("def f(x):\n    x = 1\n    'note'\n    return x\n") is called
    Then the result is 13

  @rule-R1
  Scenario: Source that does not parse raises SyntaxError
    When code_size("def f(:\n") is called
    Then SyntaxError is raised

  @rule-R2
  Scenario Outline: A refactor that adds a helper or a name used once grows the code
    When refactor_growth("<green>", "<refactored>") is called
    Then the result is <result>

    Examples:
      | green                               | refactored                                                                    | result   |
      | def f(x):\n    return x * 2 + 1\n   | def _double(x):\n    return x * 2\n\n\ndef f(x):\n    return _double(x) + 1\n | (13, 22) |
      | def f(x):\n    return x > 10\n      | LIMIT = 10\n\n\ndef f(x):\n    return x > LIMIT\n                             | (10, 15) |

  @rule-R2
  Scenario: Removing duplication is not growth
    Given green is "def a(s):\n    return s.strip().lower().replace(' ', '-')\n\n\ndef b(s):\n    return 'x-' + s.strip().lower().replace(' ', '-')\n"
    And refactored is "def a(s):\n    return s.strip().lower().replace(' ', '-')\n\n\ndef b(s):\n    return 'x-' + a(s)\n"
    When refactor_growth(green, refactored) is called
    Then the result is None

  @rule-R2
  Scenario: The same size is not growth, and unparseable code is left to the sandbox
    When refactor_growth("def f(x):\n    return x + 1\n", "def f(value):\n    return value + 1\n") is called
    And refactor_growth("def f(x):\n    return x + 1\n", "def f(:\n") is called
    Then both results are None

  @rule-R3
  Scenario: A refactor that grows the code is dropped before the sandbox runs
    Given a pod made with refactor_size_check=True
    And the implementation file holds "def f(x):\n    return x * 2 + 1\n"
    And the worker's refactor returns "def _double(x):\n    return x * 2\n\n\ndef f(x):\n    return _double(x) + 1\n"
    When run_refactor is called
    Then the gate "refactor size" failed with detail "made the code bigger: 13 to 22 code nodes"
    And the orchestrator's pulse was not called
    And the implementation file still holds "def f(x):\n    return x * 2 + 1\n"
    And the result is the skipped result, whose output names "made the code bigger: 13 to 22 code nodes"

  @rule-R3
  Scenario: A refactor that shrinks the code goes on to the sandbox
    Given a pod made with refactor_size_check=True
    And the implementation file holds the green source of "Removing duplication is not growth"
    And the worker's refactor returns its refactored source
    And the pulse passes
    When run_refactor is called
    Then the gate "refactor size" passed with detail ""
    And the implementation file holds the refactored source

  @rule-R4
  Scenario: By default a growing refactor goes on to the sandbox
    Given a pod made without refactor_size_check
    And the implementation file holds "def f(x):\n    return x * 2 + 1\n"
    And the worker's refactor returns "def _double(x):\n    return x * 2\n\n\ndef f(x):\n    return _double(x) + 1\n"
    And the pulse passes
    When run_refactor is called
    Then no gate is named "refactor size"
    And the implementation file holds the refactored source
