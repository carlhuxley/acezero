# Built via:
#   ace tdd --feature features/red_append.feature \
#           --impl acezero/utils/red_append.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# RED replies with only what it adds; the pod appends it to the test file on
# disk, so existing tests are never retyped.
#
# Today (checked 2026-11-01): RED must return the COMPLETE test file, and
# red_guard's check_red rejects any reply that drops or edits an existing
# test. In build 3 of curation_directive (based on an earlier commit), the test file was
# about 1,900 lines. Cycles 18-22 each failed RED on every attempt with
# "RED_INVALID: dropped existing tests" (30 tests in one reply, all of them
# in another): the model rewrote or shortened the file instead of copying
# it. No GREEN ran and no implementation was built. The guard is right to
# refuse those replies; the fix is not to ask for the whole file.
#
# 1. Pure function (acezero/utils/red_append.py, stdlib only; it may import
#    acezero.utils.red_guard, which is stdlib only too)
#    merge_red_reply(existing, reply) -> str
#      existing is the test file on disk ("" on the first cycle); reply is
#      RED's code. Returns the test file to check and pulse. The first rule
#      that applies wins:
#        1. existing is "" -> reply unchanged.
#        2. existing or reply does not parse (ast.parse raises SyntaxError)
#           -> the plain append below, with no import handling. The pulse
#           reports the syntax error, as today.
#        3. existing has at least one test (red_guard.test_functions) and
#           every one of them is also in reply's test_functions -> reply
#           unchanged. The model sent the whole file anyway; check_red
#           judges it exactly as today.
#        4. Otherwise the reply is an addition:
#           - Each top-level import or from-import statement of reply is
#             dropped when existing has a top-level statement equal to it
#             (ast.dump(node, include_attributes=False)); every other one
#             is inserted into existing, in reply's order, each as its
#             source lines, on the line after existing's header. The header
#             is the module docstring, if any, and the import statements
#             that directly follow it (or start the file), up to the first
#             other statement. With no header they go at line 1.
#           - The rest of reply (its text with the lines of every top-level
#             import removed, comments and helpers kept) is the body.
#           - The result is the plain append of that body to existing with
#             its new imports.
#      The plain append of body to text:
#        text.rstrip("\n") + "\n\n\n" + body.strip("\n") + "\n"
#      or text.rstrip("\n") + "\n" when body.strip("\n") is "".
#      existing's own lines are never changed or reordered.
#
# Hand-written after the build (glue). PythonLanguagePod imports the podman
# runner, which ACE's sandbox lacks.
#   - PythonLanguagePod.run_red: code = merge_red_reply(existing, code)
#     right after the _unparseable_reply check, before _ensure_test_import.
#     The import filter (baseline=existing), check_red(code, existing), the
#     pulse and commit_to_disk all see the merged file, unchanged.
#   - WorkerAgent._test_prompt, when existing_code is not "": the existing
#     tests are shown as "already in the file", and the reply is to be ONLY
#     what to append: the one new test plus any import or helper it needs
#     that the file lacks, never the existing tests. A test for a method of
#     an existing Test* class is written as a top-level test instead. The
#     first-cycle prompt (existing_code "") is unchanged.
#   - Tests for this glue: tests/test_red_guard_wiring.py, by hand.
#
# Not here:
# - check_red's rules and red_rejection's text: unchanged. A reply that
#   repeats some existing tests is appended as it is, and check_red then
#   reports them as duplicates (or changed).
# - Adding a method inside an existing Test* class: an addition cannot do
#   that; only a whole-file reply (rule 3) can.
# - GREEN and REFACTOR, which already edit with SEARCH/REPLACE blocks.
# - Other languages' pods.
#
# Testing strategy:
# - tests/test_red_append.py holds every scenario here and imports only
#   acezero.utils.red_append and acezero.utils.red_guard, with plain from-imports.
#   It must never import acezero.agents.*.
# - EXISTING below is a module-level constant. Each expected result is an
#   exact string built from EXISTING by the one edit its scenario names;
#   assert ==, never substrings.
#   Every row of an outline is its own test (or its own parametrize case).
#
# EXISTING (ends with one "\n"):
#   from src.calc import add, total
#
#
#   def test_a():
#       assert add(1, 2) == 3
#
#
#   class TestCart:
#       def test_total(self):
#           assert total([]) == 0
#
# TEST_B (no trailing newline):
#   def test_b():
#       assert add(2, 2) == 4
#
# Import as:
#   from acezero.utils.red_append import merge_red_reply
#   from acezero.utils.red_guard import check_red

Feature: RED replies with only what it adds
  As ACE
  I want RED's reply appended to the test file on disk
  So that a large test file never has to be retyped, and an existing test is never dropped by a model copying it

  Scenario: A new test is appended after the existing tests
    When merge_red_reply is called with EXISTING and TEST_B
    Then the result is EXISTING + "\n\n" + TEST_B + "\n"
    And check_red(result, EXISTING) has new ["test_b"] and errors []

  Scenario Outline: The reply's imports go in the header unless the file already has them
    When merge_red_reply is called with EXISTING and <reply>
    Then the result is <result>

    Examples:
      | reply                                                          | result |
      | "from src.calc import add, total\n\n\n" + TEST_B               | EXISTING + "\n\n" + TEST_B + "\n" |
      | "import pytest\n\n\n" + TEST_B                                 | EXISTING with "import pytest\n" inserted after its first line, + "\n\n" + TEST_B + "\n" |
      | "import pytest\nfrom src.calc import add, total\nimport json\n\n\n" + TEST_B | EXISTING with "import pytest\nimport json\n" inserted after its first line, + "\n\n" + TEST_B + "\n" |
      | "from src.calc import add\n\n\n" + TEST_B                      | EXISTING with "from src.calc import add\n" inserted after its first line, + "\n\n" + TEST_B + "\n" |
      | "from src.calc import (\n    add,\n    total,\n)\n\n\n" + TEST_B | EXISTING + "\n\n" + TEST_B + "\n" |

  Scenario: Helpers and comments in the reply are kept, in order
    When merge_red_reply is called with EXISTING and "# Builds an empty cart.\ndef make_cart():\n    return []\n\n\ndef test_b():\n    assert total(make_cart()) == 0"
    Then the result is EXISTING + "\n\n# Builds an empty cart.\ndef make_cart():\n    return []\n\n\ndef test_b():\n    assert total(make_cart()) == 0\n"

  Scenario Outline: New imports go after the header, never between tests
    When merge_red_reply is called with <existing> and "import pytest\n\n\n" + TEST_B
    Then the result is <result>

    Examples:
      | existing                                                          | result |
      | "\"\"\"Calc tests.\"\"\"\nfrom src.calc import add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n" | "\"\"\"Calc tests.\"\"\"\nfrom src.calc import add\nimport pytest\n\n\ndef test_a():\n    assert add(1, 2) == 3\n\n\n" + TEST_B + "\n" |
      | "\"\"\"Calc tests.\"\"\"\n\n\ndef test_a():\n    assert True\n"  | "\"\"\"Calc tests.\"\"\"\nimport pytest\n\n\ndef test_a():\n    assert True\n\n\n" + TEST_B + "\n" |
      | "def test_a():\n    assert True\n"                                | "import pytest\ndef test_a():\n    assert True\n\n\n" + TEST_B + "\n" |
      | "from src.calc import add\n\n\ndef test_a():\n    assert True\n\n\nimport json\n" | "from src.calc import add\nimport pytest\n\n\ndef test_a():\n    assert True\n\n\nimport json\n\n\n" + TEST_B + "\n" |

  Scenario Outline: A reply holding every existing test is the whole file and is used as it is
    When merge_red_reply is called with EXISTING and <reply>
    Then the result is <reply>
    And check_red(result, EXISTING) has errors <errors>

    Examples:
      | reply                                                              | errors |
      | EXISTING + "\n\n" + TEST_B                                         | [] |
      | EXISTING with "add(1, 2) == 3" changed to "add(1, 2) == 4", + "\n\n" + TEST_B | ["changed existing tests: test_a"] |
      | EXISTING                                                           | ["no new test"] |

  Scenario: A reply that repeats some existing tests is still appended, and check_red refuses it
    When merge_red_reply is called with EXISTING and "def test_a():\n    assert add(1, 2) == 3\n\n\n" + TEST_B
    Then the result is EXISTING + "\n\ndef test_a():\n    assert add(1, 2) == 3\n\n\n" + TEST_B + "\n"
    And check_red(result, EXISTING) has errors ["duplicate tests: test_a"]

  Scenario Outline: The first cycle and files without tests
    When merge_red_reply is called with <existing> and <reply>
    Then the result is <result>

    Examples:
      | existing                              | reply                                    | result |
      | ""                                    | "from src.calc import add\n\n\n" + TEST_B | "from src.calc import add\n\n\n" + TEST_B |
      | "from src.calc import add\n"          | TEST_B                                   | "from src.calc import add\n\n\n" + TEST_B + "\n" |
      | "from src.calc import add\n"          | "from src.calc import add\n\n\n" + TEST_B | "from src.calc import add\n\n\n" + TEST_B + "\n" |

  Scenario Outline: A reply with nothing to append leaves the file as it was
    When merge_red_reply is called with EXISTING and <reply>
    Then the result is <result>
    And check_red(result, EXISTING) has errors ["no new test"]

    Examples:
      | reply                               | result |
      | ""                                  | EXISTING |
      | "from src.calc import add, total\n" | EXISTING |
      | "import pytest"                     | EXISTING with "import pytest\n" inserted after its first line |

  Scenario Outline: A file that does not parse is appended as text and left to the pulse
    When merge_red_reply is called with <existing> and <reply>
    Then the result is <result>

    Examples:
      | existing                        | reply                                  | result |
      | EXISTING                        | "import pytest\n\ndef test_b(:\n    pass" | EXISTING + "\n\nimport pytest\n\ndef test_b(:\n    pass\n" |
      | "def test_a(:\n    pass\n"      | "import pytest\n\n\n" + TEST_B         | "def test_a(:\n    pass\n\n\nimport pytest\n\n\n" + TEST_B + "\n" |
