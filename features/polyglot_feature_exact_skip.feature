# STATUS (2026-10-17): BUILT. One ace tdd run (openrouter/openai/gpt-6-luna), 3/3
# scenarios GREEN first try, first live run with cgr3_retrieval on (#98).
# Generated tests kept; the generated implementation was replaced on host
# review (it bypassed the checker, added its own name-overlap skip that fires
# with no checker configured, made implementation_file optional, and stripped
# docstrings) with the #87-shaped exact_only change.
#
# Issue #99, follow-up to #87. Built via `ace tdd --impl
# acezero/agents/polyglot_tdd_runner.py` in the package sandbox layout.
#
# PolyglotTDDRunner.run_from_feature folds a whole .feature into one
# requirement, and _redundancy_skip applies RedundancyPreChecker's full
# heuristic (one shared operation verb + one shared word, confidence 0.8).
# So an existing test that merely overlaps the feature's text silently skips
# a whole Go/TS/Python feature the author asked for. IterativeTDDRunner's
# Gherkin mode already skips only on a certain duplicate (confidence 1.0);
# do the same here. Plain run() (requirement text, no .feature) keeps the
# full heuristic.
#
# Real collaborators (import them by full path; do not fake them):
#   from acezero.agents.polyglot_tdd_runner import PolyglotTDDRunner
#   from acezero.agents.redundancy_checker import RedundancyPreChecker
#   from acezero.agents.language_pod import PhaseResult, TokenUsage
# PolyglotTDDRunner(pod_factory, redundancy_checker=RedundancyPreChecker())
#   .run_from_feature(feature_path, languages=["python"], test_file=..., implementation_file=...)
#   .run(feature_requirement=..., test_file=..., implementation_file=..., languages=["python"])
# Both return PolyglotRunResult; .language_results["python"] is a
# LanguageRunResult with .red/.green/.refactor (PhaseResult) and
# .cycles_to_green (0 when skipped). A skipped language never calls the pod.
# pod_factory.create(language, **kwargs) returns the pod. A pod double needs
# run_red -> PhaseResult(passed=False, output="1 failed"), run_green and
# run_refactor -> PhaseResult(passed=True, output="1 passed"), and
# token_usage() -> [TokenUsage(cycle_number=1, input_tokens=1, output_tokens=0)].
# RedundancyPreChecker().check(...) returns RedundancyResult(is_redundant,
# reason, confidence); the proposed test's name is test_file.stem.
#
# Fixture used below: features file calc.feature containing
#   Feature: Add numbers
#     Scenario: Adds two numbers
#       Given the numbers 2 and 3
#       When they are added
#       Then the result is 5
# Against a test file holding `def test_add_numbers(): assert add(2, 3) == 5`
# the real checker says redundant at confidence 0.8 (shared verb "add").

Feature: PolyglotTDDRunner skips a .feature only on a certain duplicate

  Scenario: A word-overlap match does not skip a feature run from a .feature file
    Given test_calc.py contains "def test_add_numbers(): assert add(2, 3) == 5"
    And calc.feature describes "Add numbers" with the scenario "Adds two numbers"
    When run_from_feature runs calc.feature for python with test_file test_calc.py
    Then the python pod's run_red is called
    And cycles_to_green for python is 1

  Scenario: An existing test with the same name still skips a feature run from a .feature file
    Given test_calc.py contains "def test_calc(): assert True"
    When run_from_feature runs calc.feature for python with test_file test_calc.py
    Then the python pod's run_red is never called
    And cycles_to_green for python is 0

  Scenario: A plain run without a .feature file keeps the word-overlap skip
    Given test_calc.py contains "def test_add_numbers(): assert add(2, 3) == 5"
    When run is called with the requirement "Add numbers. Scenarios: Adds two numbers (3 steps)" for python with test_file test_calc.py
    Then the python pod's run_red is never called
    And cycles_to_green for python is 0
