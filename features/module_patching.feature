# Written by hand (2026-12-23), after two builds were discarded:
#   ace tdd --feature features/module_patching.feature \
#           --impl acezero/utils/module_patching.py \
#           --edit acezero/agents/python_language_pod.py \
#           --test tests/test_module_patching.py \
#           --model openrouter/openai/gpt-6-luna-pro
# The first missed an import made inside the function that patches the
# module, which R1's examples didn't cover then. The second found every
# example, but its pod change pushed _run_green_impl past the size and
# branch limits that tests/test_pod_phase_events.py and
# tests/test_green_retry_attempts.py set, so it moved unrelated code to
# get under them, and two scenarios failed. Its GREEN also changed the
# pod's gate records to satisfy a test that read the wrong key. The
# detector came out at 232 and 152 lines; it is 90 by hand.
#
# Issue #63. In a downstream build on 2026-12-23, RED's test asserted
# something untrue about an existing parser before it called the function
# under test. No change to the target module could make that pass, so
# GREEN's second attempt replaced the parser's function from inside the
# target module:
#   from src.pkg import parser as _parser
#   _parser.parse = _parse_with_extras
# Importing the new module then changes the parser for all other code.
# Every gate passed and nothing in the build's output mentioned it.
#
# This adds a gate that rejects such code. A prototype run over 286 files
# in several projects flagged that assignment and, wrongly, five of the form
# "st.session_state.stream = ..." (Streamlit's normal use). R1 therefore
# looks only at attributes set directly on an imported name, not on an
# object further inside it.
#
# Rules:
#   [R1] module_patches(source: str) -> list[str]: the attributes source
#        sets or deletes directly on something it imported, as dotted
#        text ("_parser.parse"), each once, in order of first appearance
#        by line. An imported name is what an import statement binds: "x"
#        for "import x" and "from p import x", the alias for "as", and the
#        full dotted path for "import a.b.c", which binds "a.b.c" as well
#        as "a". An import inside a function binds its names in that
#        function and the functions nested in it, and nowhere else; any
#        other import binds them in the whole file. Counted: an attribute
#        that is the target of an assignment (plain, augmented, annotated,
#        or inside a tuple), a loop or a "with", or of "del"; and a call to
#        setattr or delattr whose first argument is an imported name, as
#        "<name>.<attribute>" when the second argument is a string
#        constant and "<name>.*" when it is not. Code inside functions
#        counts too. Not counted: "st.session_state.stream = 1" after
#        "import streamlit as st", since "st.session_state" is not an
#        imported name; item assignment (os.environ["A"] = "1"); and
#        reading or calling an attribute.
#   [R2] A name that a function takes as a parameter, or binds in its own
#        body by assignment, loop or "with", is not an imported name
#        inside that function or the functions nested in it, unless the
#        function also imports that name itself.
#   [R3] new_module_patches(baseline: str, source: str) -> list[str]: the
#        entries of module_patches(source) that module_patches(baseline)
#        does not have, so code that already does this can still be
#        edited. A baseline that does not parse counts as having none.
#        [] when source does not parse: the sandbox run reports the real
#        error.
#   [R4] PythonLanguagePod.run_green, with the check on (R6), after the
#        "import filter" gate and before the sandbox run, records the gate
#        "module patching". When new_module_patches(existing_impl,
#        impl_code) is not empty, the attempt fails through
#        _failed_attempt with the error
#        "MODULE_PATCHED: this code changes another module: <entries,
#        comma-separated>. Change only this file's own code. If the test
#        can't pass without this, the test is wrong."
#        The sandbox is not run and the file on disk does not change, and
#        the next attempt sees the error like any other. Otherwise the
#        gate passes with no detail. Multi-file GREEN checks each patched
#        file against its own existing text, and the first with an entry
#        fails the attempt.
#   [R5] PythonLanguagePod._finish_refactor, with the check on, records
#        the same gate after "import filter" and before "refactor scope".
#        When new_module_patches(current_code, refactored_code) is not
#        empty, the gate fails with detail "changes another module:
#        <entries, comma-separated>" and the refactor is dropped through
#        _refactor_skipped with that detail, so GREEN's code stays.
#   [R6] PythonLanguagePod takes module_patch_check: bool = False (already
#        there, kept as self._module_patch_check), and the check is on
#        only when it is True. With False the gate is not
#        recorded, so existing pod tests are unchanged.
#
# Glue, with its own tests:
#   - The config key module_patch_check (bool, default true) reaches the
#     pod through build_agent, like refactor_size_check. A project whose
#     code must patch modules sets it to false.
#
# What this does to a build whose RED test is wrong in this way: GREEN
# runs out of attempts and the scenario fails, where before it passed with
# harmful code. That is intended.
#
# Out of scope:
#   - Sending the wrong test back to RED (issue #63, fix 2).
#   - Patches this can't see: through a class or object inside a module
#     ("parser.Parser.parse = f"), a second name for the module
#     ("p = parser; p.parse = f"), or parser.__dict__ and vars().
#   - Test files: a test may patch modules, best through monkeypatch.
#   - The TypeScript pod.
#
# Testing strategy:
#   - R1 to R3 are pure string-in, list-out tests.
#   - Pod scenarios use tests/test_python_language_pod.py's make_pod helper
#     (MagicMock worker and orchestrator, tmp_path project), with
#     module_patch_check=True unless the scenario says otherwise. Turn
#     patch mode off, so the worker's generate_implementation or
#     generate_refactor return value is the whole new file. Check
#     orchestrator.pulse calls, last_gates, the result and the file on
#     disk.
#
# Import as:
#   from acezero.utils.module_patching import module_patches, new_module_patches
#   from acezero.agents.python_language_pod import PythonLanguagePod

Feature: Generated code may not change another module's attributes
  As someone reviewing a build
  I want code that replaces another module's functions rejected
  So that a build can't pass a wrong test by changing code outside its own file

  @rule-R1
  Scenario Outline: Setting or deleting an attribute on an imported name is found
    When module_patches("<source>") is called
    Then the result is <result>

    Examples:
      | source                                                                | result             |
      | from src.pkg import parser as _parser\n_parser.parse = len\n          | ["_parser.parse"]  |
      | import json\njson.dumps = str\n                                       | ["json.dumps"]     |
      | import a.b.c\na.b.c.run = None\n                                      | ["a.b.c.run"]      |
      | from src.pkg.parser import Parser\ndel Parser.parse\n                 | ["Parser.parse"]   |
      | import json\njson.count += 1\n                                        | ["json.count"]     |
      | import json\nx, json.dumps = 1, str\n                                 | ["json.dumps"]     |
      | import json\nsetattr(json, 'dumps', str)\n                            | ["json.dumps"]     |
      | import json\ndef f(name):\n    setattr(json, name, str)\n             | ["json.*"]         |
      | import json\ndef f():\n    json.dumps = str\n                         | ["json.dumps"]     |
      | def f():\n    import json\n    json.dumps = str\n                     | ["json.dumps"]     |
      | def f():\n    from src.pkg import parser as p\n    p.parse = str\n     | ["p.parse"]        |
      | import json\nfor json.x in [1]:\n    pass\n                           | ["json.x"]         |

  @rule-R1
  Scenario Outline: An import inside a function counts only in that function
    When module_patches("<source>") is called
    Then the result is <result>

    Examples:
      | source                                                                                        | result          |
      | def f():\n    import json\n\n\njson = make()\njson.dumps = str\n                             | []              |
      | def f():\n    import json\n\n\ndef g():\n    json.dumps = str\n                          | []              |
      | def f(json):\n    import json\n    json.dumps = str\n                                         | ["json.dumps"]  |
      | def f():\n    import json\n    def g():\n        json.dumps = str\n    return g\n             | ["json.dumps"]  |

  @rule-R1
  Scenario: Each attribute is listed once, in the order it first appears
    When module_patches("import json\nimport math\nmath.pi = 3\njson.dumps = str\nmath.pi = 4\n") is called
    Then the result is ["math.pi", "json.dumps"]

  @rule-R1
  Scenario Outline: Ordinary code is not reported
    When module_patches("<source>") is called
    Then the result is []

    Examples:
      | source                                                                |
      | import json\nx = json.dumps({})\n                                     |
      | import streamlit as st\nst.session_state.stream = 1\n                 |
      | import os\nos.environ['A'] = '1'\n                                    |
      | class A:\n    pass\n\n\nA.size = 1\n                                  |
      | class A:\n    def __init__(self):\n        self.size = 1\n            |

  @rule-R2
  Scenario Outline: A function's own name hides the import
    When module_patches("<source>") is called
    Then the result is <result>

    Examples:
      | source                                                                                                        | result            |
      | from app import config\ndef f(config):\n    config.debug = True\n                                             | []                |
      | from app import config\ndef f():\n    config = make()\n    config.debug = True\n                              | []                |
      | from app import config\ndef f(config):\n    def g():\n        config.debug = True\n    return g\n             | []                |
      | from app import config\ndef f(config):\n    return config\n\n\ndef g():\n    config.debug = True\n            | ["config.debug"]  |

  @rule-R3
  Scenario Outline: Only what the baseline did not already do is new
    When new_module_patches("<baseline>", "<source>") is called
    Then the result is <result>

    Examples:
      | baseline                             | source                                                | result          |
      | import json\njson.dumps = str\n      | import json\njson.dumps = repr\njson.loads = str\n    | ["json.loads"]  |
      | def f(:\n                            | import json\njson.dumps = str\n                       | ["json.dumps"]  |
      | import json\n                        | import json\njson.dumps = (\n                         | []              |

  @rule-R4
  Scenario: GREEN code that replaces another module's function is rejected before the sandbox
    Given a pod with module_patch_check on, and an implementation file "def f():\n    return 1\n"
    And the worker's implementation is "import json\n\njson.dumps = str\n\n\ndef f():\n    return 2\n"
    When run_green is called
    Then the result has not passed, and its error is "MODULE_PATCHED: this code changes another module: json.dumps. Change only this file's own code. If the test can't pass without this, the test is wrong."
    And the sandbox is not run
    And the file on disk is unchanged
    And the last gate is "module patching", not passed

  @rule-R4
  Scenario: GREEN code that leaves other modules alone goes on to the sandbox
    Given a pod with module_patch_check on, and an implementation file "def f():\n    return 1\n"
    And the worker's implementation is "import json\n\n\ndef f():\n    return json.dumps(2)\n"
    And the sandbox run passes
    When run_green is called
    Then the result has passed
    And the gate "module patching" is recorded as passed, with no detail

  @rule-R4
  Scenario: Multi-file GREEN rejects a patch to either file that changes another module
    Given a pod with module_patch_check on, and a spec whose extra target file "helper.py" holds "import json\n\n\ndef g():\n    return 1\n"
    And the worker's multi-file patch replaces "    return 1" in "helper.py" with "    json.dumps = str\n    return 1"
    When run_green is called
    Then the result has not passed, and its error starts "MODULE_PATCHED: this code changes another module: json.dumps."
    And the sandbox is not run
    And "helper.py" on disk is unchanged

  @rule-R5
  Scenario: A refactor that starts changing another module is dropped
    Given a pod with module_patch_check on, and an implementation file "import json\n\n\ndef f():\n    return 1\n"
    And the worker's refactor is "import json\n\njson.dumps = str\n\n\ndef f():\n    return 1\n"
    When run_refactor is called
    Then the result has passed, and its output says the refactor was skipped
    And the gate "module patching" is recorded as failed with detail "changes another module: json.dumps"
    And the sandbox is not run
    And the file on disk is unchanged

  @rule-R6
  Scenario: With the check off nothing is recorded or rejected
    Given a pod built without module_patch_check, and an implementation file "def f():\n    return 1\n"
    And the worker's implementation is "import json\n\njson.dumps = str\n\n\ndef f():\n    return 2\n"
    And the sandbox run passes
    When run_green is called
    Then the result has passed
    And no gate named "module patching" is recorded
