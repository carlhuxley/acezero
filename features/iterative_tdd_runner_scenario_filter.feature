# Built via:
#   ace tdd --feature features/iterative_tdd_runner_scenario_filter.feature \
#           --impl acezero/agents/iterative_tdd_runner.py \
#           --edit acezero/cli/factory.py --edit acezero/cli/main.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: `ace tdd` reruns every scenario in a
# .feature on every run (_run_gherkin_driven loops over all of them), and
# nothing records which scenarios passed. After an incomplete run the only
# way to finish is to rerun everything -- which re-touched passing code
# and let a cycle drift out of scope in sample-backend -- or to split the
# remaining work into a new feature file. This is items 1-3 of the
# follow-ups in features/scenario_retry_loop.feature, and the prerequisite
# for keeping one feature file per module: add scenarios to the module's
# file, then run only those.
#
# 1. Scenario filter (acezero/agents/iterative_tdd_runner.py)
#    - IterativeTDDRunner.run(...) and run_from_feature(...) gain a keyword
#      `only_scenarios: Collection[str] | None = None`, passed through to
#      _run_gherkin_driven. None runs every scenario, exactly as today.
#    - Otherwise only scenarios whose name is in only_scenarios run, in the
#      feature file's order. Before any cycle runs, a name that matches no
#      scenario raises ValueError naming it and listing the scenario names.
#    - A filtered scenario keeps its position in the file as its cycle
#      number (the third scenario is cycle 3 even when it runs alone), so
#      attempt and reflection files (`<stem>_cycleN`) never collide with
#      another scenario's.
#    - IterativeResult gains `scenario_outcomes: dict[str, bool]`
#      (default empty), one entry per scenario that this run attempted:
#      True when its cycle succeeded or it was skipped as redundant; False
#      when the cycle failed, the planner raised, or the planner returned
#      no increment. Scenarios filtered out get no entry.
#
# 2. Run record (acezero/cli/main.py)
#    - After each feature build, cmd_tdd writes
#      <project>/.ace/runs/<feature stem>.json:
#        {"feature": "<feature path relative to the project>",
#         "scenarios": {"<name>": "passed" | "failed", ...}}
#      with json.dumps(..., indent=2, sort_keys=True) and a trailing newline.
#    - It merges into an existing record: names in this run's
#      scenario_outcomes are overwritten; every other name keeps its old
#      status. Create .ace/runs/ if it is missing.
#    - Write no record when result.scenario_outcomes is not a dict (the
#      MagicMock results in tests/test_cli_main_tdd.py must keep working).
#
# 3. CLI flags (acezero/cli/main.py, passed through acezero/cli/factory.py)
#    - `--scenario NAME` (repeatable, argparse action="append"): run only
#      the named scenarios.
#    - `--skip-passed`: run every scenario not recorded as "passed" in the
#      feature's run record -- failed ones and ones added since. With no
#      record, run all. Names in the record that are no longer in the
#      feature are ignored.
#    - When --skip-passed leaves nothing to run, print
#      "Nothing to run: all N scenario(s) passed last run" and move on
#      without calling build_agent; the feature counts as a success.
#    - --scenario and --skip-passed together: print an error to stderr and
#      return 1 before building anything. So does a --scenario name that
#      matches no scenario in the feature (checked in cmd_tdd from the
#      parsed feature, before build_agent).
#    - AgentHandle.build_from_feature(feature_path, requirement=None,
#      only_scenarios=None) passes only_scenarios to runner.run.
#    - Read the new args with getattr(args, "scenario", None) and
#      getattr(args, "skip_passed", False): existing tests build
#      argparse.Namespace objects without them.
#
# Testing strategy:
# - Runner scenarios: use stub pods and planners like
#   tests/test_iterative_tdd_runner.py (a planner whose
#   next_increment_for_scenario records cycle_number and returns a stub
#   increment), never a real sandbox or LLM.
# - CLI scenarios: patch acezero.cli.factory.build_agent with a stub handle,
#   as tests/test_cli_main_tdd.py does, and set its build_from_feature
#   return value to a real IterativeResult with scenario_outcomes filled in.
#   Use a tmp_path project with a features/ dir; never the real repo.
#
# Out of scope (follow-up): the retry loop itself
# (features/scenario_retry_loop.feature) and checkpointing after each
# passing scenario.
#
# Import as:
#   from acezero.agents.iterative_tdd_runner import IterativeResult, IterativeTDDRunner
#   from acezero.cli.main import cmd_tdd

Feature: Run only chosen or unfinished scenarios of a feature
  As a developer finishing an incomplete ace tdd run
  I want to rerun only the scenarios that haven't passed
  So that passing code isn't touched again and new scenarios can join the module's own feature file

  Background:
    Given a feature with scenarios "A", "B" and "C" in that order

  Scenario: Without a filter every scenario runs
    When the runner runs the feature with only_scenarios=None
    Then the planner is asked for scenarios "A", "B" and "C" with cycle numbers 1, 2 and 3

  Scenario: A filter runs only the named scenarios, in file order
    When the runner runs the feature with only_scenarios={"C", "A"}
    Then the planner is asked for scenario "A" with cycle number 1 and scenario "C" with cycle number 3
    And it is never asked for "B"

  Scenario: An unknown scenario name is rejected before any cycle runs
    When the runner runs the feature with only_scenarios={"A", "Z"}
    Then a ValueError is raised mentioning "Z" and listing "A", "B" and "C"
    And the planner was never called

  Scenario: The result records each attempted scenario's outcome
    Given "A" passes, the cycle for "B" fails and the planner raises for "C"
    When the runner runs the feature with only_scenarios=None
    Then the result's scenario_outcomes is {"A": True, "B": False, "C": False}

  Scenario: Filtered-out scenarios have no outcome
    When the runner runs the feature with only_scenarios={"B"} and "B" passes
    Then the result's scenario_outcomes is {"B": True}

  Scenario: A redundant scenario counts as passed
    Given scenario "C" has exactly the same steps as "A"
    When the runner runs the feature with only_scenarios=None
    Then the result's scenario_outcomes["C"] is True

  Scenario: ace tdd writes a run record after a build
    Given the stub build returns scenario_outcomes {"A": True, "B": False, "C": True}
    When cmd_tdd builds the feature
    Then <project>/.ace/runs/<stem>.json has scenarios {"A": "passed", "B": "failed", "C": "passed"}
    And its "feature" is the feature path relative to the project

  Scenario: A partial run merges into the existing record
    Given a run record with scenarios {"A": "passed", "B": "failed", "C": "passed"}
    And the stub build returns scenario_outcomes {"B": True}
    When cmd_tdd builds the feature with --scenario "B"
    Then the run record has scenarios {"A": "passed", "B": "passed", "C": "passed"}

  Scenario: --skip-passed runs failed and newly added scenarios only
    Given a run record with scenarios {"A": "passed", "B": "failed", "Old": "failed"}
    When cmd_tdd builds the feature with --skip-passed
    Then build_from_feature is called with only_scenarios containing exactly "B" and "C"

  Scenario: --skip-passed with no run record runs everything
    When cmd_tdd builds the feature with --skip-passed and no run record exists
    Then build_from_feature is called with only_scenarios=None

  Scenario: --skip-passed with nothing left to run does not build
    Given a run record with scenarios {"A": "passed", "B": "passed", "C": "passed"}
    When cmd_tdd builds the feature with --skip-passed
    Then it prints "Nothing to run: all 3 scenario(s) passed last run"
    And build_agent is never called
    And cmd_tdd returns 0

  Scenario: --scenario passes the named scenarios through
    When cmd_tdd builds the feature with --scenario "A" --scenario "C"
    Then build_from_feature is called with only_scenarios containing exactly "A" and "C"

  Scenario: --scenario with an unknown name fails before building
    When cmd_tdd builds the feature with --scenario "Z"
    Then cmd_tdd returns 1 and stderr mentions "Z"
    And build_agent is never called

  Scenario: --scenario and --skip-passed cannot be combined
    When cmd_tdd builds the feature with --scenario "A" and --skip-passed
    Then cmd_tdd returns 1 and stderr mentions both "--scenario" and "--skip-passed"
    And build_agent is never called

  Scenario: Results without scenario_outcomes write no record
    Given the stub build returns a MagicMock result
    When cmd_tdd builds the feature
    Then no file exists under <project>/.ace/runs/
