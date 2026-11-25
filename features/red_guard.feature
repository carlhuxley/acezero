# Built via:
#   ace tdd --feature features/red_guard.feature \
#           --impl acezero/utils/red_guard.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# RED must add exactly one new test and leave every existing test as it was,
# or the cycle proves nothing.
#
# Today (checked 2026-10-31): in the curated_rules build, "A
# budget that fits exactly serves the bullet" and "No curated bullets gives
# empty lists" were recorded as passed with no test. Their RED replies
# returned the test file with nothing added; the existing tests passed, and
# TDDCycleRunner counted each cycle "already satisfied". The pod's one check
# on RED's rewrite (#82, _dropped_test_functions) only catches a dropped
# top-level test function. It misses:
#   - a reply that adds no test at all (the case above);
#   - an existing test edited to pass, e.g. its assertion weakened or a
#     @pytest.mark.skip added;
#   - a test name defined twice, so the second silently replaces the first;
#   - tests that are methods of a Test* class, which pytest collects too.
#
# 1. Pure functions (acezero/utils/red_guard.py, stdlib only)
#    test_functions(source) -> list[str] or None
#      The tests pytest would collect from source, by qualified name, in
#      file order: every top-level def or async def whose name starts with
#      "test_", and every such method of a top-level class whose name starts
#      with "Test", as "TestCart.test_total". Nothing else counts: nested
#      functions, methods of other classes, classes defined inside a
#      function, and names that only contain "test". A name defined more
#      than once is listed once for each definition. None when source does
#      not parse (ast.parse raises SyntaxError).
#    check_red(code, existing) -> dict
#      {"new": [str], "dropped": [str], "changed": [str],
#       "duplicates": [str], "errors": [str]}
#      code is RED's rewritten test file, existing is the file on disk ("" on
#      the first cycle). Every key is always present.
#        duplicates  names defined more than once in code, each once, in the
#                    order their second definition appears.
#        dropped     names in existing that code lacks, in existing's order.
#        changed     names in both whose definition differs, in existing's
#                    order. Definitions are compared by
#                    ast.dump(node, include_attributes=False) of the def
#                    node, decorators included, so formatting, comments and
#                    quote style never count as a change. For a name code
#                    defines twice, its last definition is the one compared
#                    (the one Python keeps).
#        new         names in code that existing lacks, once each, in code's
#                    order.
#      errors, every one that applies, in this order:
#        "duplicate tests: <names>"
#        "dropped existing tests: <names>"
#        "changed existing tests: <names>"
#        "no new test"                       new is []
#        "more than one new test: <names>"   new has two or more
#      <names> is the list joined with ", ". [] means RED's rewrite is
#      accepted. When code or existing does not parse, every list is [] and
#      errors is []: the pulse reports the syntax error, as it does today.
#      Names in existing that it defines twice are not an error here (a
#      person wrote that file); its last definition is compared.
#    red_rejection(errors) -> str
#      "RED_INVALID: " + "; ".join(errors) + " -- keep every existing test
#      unchanged and append exactly one new test". The runner retries RED
#      with any error that starts "RED_INVALID:".
#
# Hand-written after the build (glue). PythonLanguagePod imports the podman
# runner, which ACE's sandbox lacks.
#   - PythonLanguagePod.run_red: check_red(code, existing) after
#     _ensure_test_import and the import filter, before the pulse. When
#     errors is not [], nothing is pulsed or written; the phase fails with
#     output "" and error red_rejection(errors), which TDDCycleRunner
#     retries like today's RED_INVALID. A rejection counts as a RED attempt.
#   - It replaces _dropped_test_functions, and _reject_broken_red takes the
#     new test from check_red's "new" instead of _new_test_functions; both
#     helpers are deleted.
#   - A genuinely new test that passes at once is still "already satisfied":
#     that path is unchanged.
#   - Tests for this glue: tests/test_red_guard_wiring.py, by hand.
#
# Not here:
# - Whether the new test asserts the scenario. That is the RED failure
#   classifier's job (red_failure_classifier) and review's.
# - Helpers, fixtures and imports RED adds or changes: only tests are
#   checked.
# - Other languages' pods.
#
# Testing strategy:
# - tests/test_red_guard.py holds every scenario here and imports only
#   acezero.utils.red_guard (stdlib), with one plain from-import. It must never
#   import acezero.agents.*.
# - EXISTING below is a module-level constant; build each case from it by
#   the one edit its row names, so each test fails for exactly that reason.
#   Every row of an outline is its own test (or its own parametrize case).
# - Assert the exact result dict, not substrings or "any error".
#
# EXISTING:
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
# Import as:
#   from acezero.utils.red_guard import check_red, red_rejection, test_functions

Feature: RED adds exactly one new test and keeps the others
  As ACE
  I want RED's rewritten test file checked against the file on disk
  So that a cycle is never counted as passed on a test that was never written, or on an existing test weakened to pass

  Scenario: The tests pytest would collect are listed in file order
    When test_functions is called on EXISTING
    Then the result is ["test_a", "TestCart.test_total"]

  Scenario Outline: Only collectable tests count
    When test_functions is called on EXISTING with <addition> appended
    Then the result is ["test_a", "TestCart.test_total"<extra>]

    Examples:
      | addition                                                             | extra                     |
      | an async def test_b that asserts add(2, 2) == 4                      | , "test_b"                |
      | a class TestOrder with a method test_count                           | , "TestOrder.test_count"  |
      | a def test_a that asserts add(0, 0) == 0                             | , "test_a"                |
      | a helper def make_cart() returning []                                |                           |
      | a def check_test_total() that asserts True                           |                           |
      | a class Helper with a method test_x                                  |                           |
      | a def test_outer whose body defines def test_inner                   | , "test_outer"            |
      | a def build() whose body defines class TestInner with method test_y  |                           |

  Scenario: Source that does not parse has no test list
    When test_functions is called on "def test_a(:\n    pass"
    Then the result is None

  Scenario Outline: check_red accepts exactly one new test and nothing else changed
    When check_red is called with code = EXISTING <edit> and existing = EXISTING
    Then new is <new> and errors is []
    And dropped, changed and duplicates are []

    Examples:
      | edit                                                                 | new                        |
      | with a def test_b that asserts add(2, 2) == 4 appended               | ["test_b"]                 |
      | with an async def test_c that asserts add(3, 3) == 6 appended        | ["test_c"]                 |
      | with a method test_empty added to TestCart                           | ["TestCart.test_empty"]    |
      | with test_b appended and test_a reformatted onto one line with a comment | ["test_b"]             |
      | with test_b appended and a helper def make_cart() added              | ["test_b"]                 |

  Scenario Outline: check_red rejects a rewrite that proves nothing or weakens a test
    When check_red is called with code = EXISTING <edit> and existing = EXISTING
    Then the result is exactly {"new": <new>, "dropped": <dropped>, "changed": <changed>, "duplicates": <duplicates>, "errors": <errors>}

    Examples:
      | edit                                                         | new                        | dropped                     | changed       | duplicates  | errors |
      | unchanged                                                    | []                         | []                          | []            | []          | ["no new test"] |
      | with only a comment added inside test_a                      | []                         | []                          | []            | []          | ["no new test"] |
      | with a helper def make_cart() added                          | []                         | []                          | []            | []          | ["no new test"] |
      | with a class Helper with a method test_x added               | []                         | []                          | []            | []          | ["no new test"] |
      | with test_a's assertion changed to add(1, 2) == 4, and test_b appended | ["test_b"]       | []                          | ["test_a"]    | []          | ["changed existing tests: test_a"] |
      | with @pytest.mark.skip added to TestCart.test_total, and test_b appended | ["test_b"]     | []                          | ["TestCart.test_total"] | [] | ["changed existing tests: TestCart.test_total"] |
      | with test_a removed and test_b appended                      | ["test_b"]                 | ["test_a"]                  | []            | []          | ["dropped existing tests: test_a"] |
      | with TestCart renamed to TestBasket                          | ["TestBasket.test_total"]  | ["TestCart.test_total"]     | []            | []          | ["dropped existing tests: TestCart.test_total"] |
      | with test_b and test_c appended                              | ["test_b", "test_c"]       | []                          | []            | []          | ["more than one new test: test_b, test_c"] |
      | with a second def test_a that asserts True appended          | []                         | []                          | ["test_a"]    | ["test_a"]  | ["duplicate tests: test_a", "changed existing tests: test_a", "no new test"] |
      | with every test removed                                      | []                         | ["test_a", "TestCart.test_total"] | []      | []          | ["dropped existing tests: test_a, TestCart.test_total", "no new test"] |

  Scenario: The first cycle starts from an empty file
    When check_red is called with code holding only def test_a and existing ""
    Then new is ["test_a"] and errors is []
    And with code holding only the import line and existing "" errors is ["no new test"]

  Scenario: A file that does not parse is left to the pulse
    When check_red is called with code "def test_a(:\n    pass" and existing EXISTING
    Then the result is {"new": [], "dropped": [], "changed": [], "duplicates": [], "errors": []}
    And the same holds with code EXISTING and existing "def test_a(:\n    pass"

  Scenario: The rejection names every error and how to fix it
    When red_rejection is called with ["changed existing tests: test_a", "no new test"]
    Then the result is "RED_INVALID: changed existing tests: test_a; no new test -- keep every existing test unchanged and append exactly one new test"
