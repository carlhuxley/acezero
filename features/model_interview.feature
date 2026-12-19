# Built 2026-12-18 with:
#   ace tdd --feature features/model_interview.feature \
#           --impl acezero/utils/interview.py
# Rebuild with --test tests/test_interview.py --skip-passed.
#
# Amended 2026-12-19 (second): R9, checks a role must pass in every run;
# task_result's "failed" (R2) and each skill's "failed_checks" (R3) carry
# what it needs. Found by the version 2 interviews: ministral-8b
# qualified for REFACTOR (refactor_scope 0.88, green_patch 0.83) though
# 2 of its 3 green-patch-1 runs changed code outside the unit to fix:
# its mean scores hid both scope failures.
#
# Amended 2026-12-19: R8 (a score from fewer runs than planned shows its
# count) and R6's column width, so the table no longer shows a score from
# two runs the same as one from three. Rebuild with --test
# tests/test_interview.py --skip-passed.
#
# Amended 2026-12-18 after the first build: R7's test read the module by
# its path on the build machine, which the sandbox doesn't have, so it
# failed and GREEN was never held to R7 (it imported decimal and added an
# unpriced, None, cost the spec never described). The binding now says how
# to read the source, and R3 says costs are always numbers.
#
# Which model should pick up which job? CycleRouter (acezero/agents/
# cycle_router.py) starts each cycle on the cheapest rung of the model
# ladder that has done well at that kind of task in this machine's real
# builds. It knows three coarse task types (new module, existing module,
# multi-file), and a model with fewer than ladder_min_samples real cycles
# has no history at all. A new model can only be trusted by building with
# it and watching.
#
# The failures seen in December's builds are finer than that, and they
# are per skill: ministral-8b failed every GREEN attempt on the
# <cognitive_trace> format (#38); RED tests used constants no test
# defined, or bent production code to match wrong text; patches lost
# their indentation or matched the wrong place; REFACTOR edited code
# outside the cycle's change; a small model's whole-file REFACTOR replies
# were cut off at the output limit; retries carried 100k+ characters of
# failure output (#39); Luna found the unit to change 67-88% of the time.
#
# `ace interview <model>` puts a model through a fixed set of small tasks,
# each one of those skills, through ACE's real phases in the sandbox, and
# saves what it can and can't do as a profile. Every score comes from a
# check ACE already makes (tests pass, the patch applies, the scope gate,
# the trace check, mutants killed, finish_reason); no model judges another.
# A whole interview costs under $1.
#
# This module is the pure part: scoring a task, building a profile,
# choosing a model for a role from profiles, the budget check, and the
# comparison table. Running the tasks is glue (below).
#
# Rules (acezero/utils/interview.py, standard library only):
#   [R1] SKILLS is the tuple ("red_exact", "red_self_contained",
#        "green_new", "green_patch", "green_retry", "locate",
#        "refactor_scope", "long_reply", "trace_format", "rule_following").
#        ROLE_SKILLS maps each role to the skills it needs:
#          "red":      ("red_exact", "red_self_contained", "rule_following")
#          "green":    ("green_new", "green_patch", "green_retry", "rule_following")
#          "refactor": ("refactor_scope", "green_patch", "long_reply")
#          "locate":   ("locate",)
#        ("locate" is finding the unit a failing test needs changed, the
#        first step of a GREEN planner. No task tests splitting a feature
#        into scenarios, so no role is named for it: route that to a
#        fixed default until a task does.)
#   [R2] task_result(task, checks, *, cost_usd, seconds) -> dict. task is
#        {"id": str, "skill": str, "checks": [check names]}; checks maps
#        check names to True, False or a number from 0 to 1. Returns
#        {"id", "skill", "score", "passed", "missing", "failed",
#        "cost_usd", "seconds"}: score is the mean of the task's checks, True as 1,
#        False as 0, a number as itself clamped to 0..1, a check missing
#        from checks as 0, rounded to 3 places; passed is True only when
#        every check scored 1; missing lists the task's checks absent from
#        checks, in the task's order; failed lists the task's checks that
#        scored under 1 (missing ones included), in the task's order. Checks not named by the task are
#        ignored. A skill not in SKILLS, or a task with no checks, raises
#        ValueError.
#   [R3] model_profile(model, version, results) -> dict, results being
#        task_result dicts. Returns {"model", "version", "skills",
#        "score", "cost_usd", "seconds", "strengths", "weaknesses"}:
#        skills maps each skill with at least one result to {"score": mean
#        of its results' scores, "tasks": count, "passed": count passed,
#        "cost_usd": sum, "seconds": sum, "failed_checks": {check: how many
#        of its results list it in failed}, only checks failed at least
#        once, {} when none}; score is the mean of the skill
#        scores; cost_usd and seconds are totals. Scores are rounded to 3
#        places, costs to 6, seconds to 1, each with round(). A cost is
#        always a number (int or float): there is no unpriced cost, and no
#        other numeric type is used. strengths are the skills scoring
#        at least 0.8, weaknesses those under 0.5, each sorted by name.
#        No results raises ValueError.
#   [R4] pick_model(profiles, role, *, min_score=0.8, require=()) -> str |
#        None. Only profiles of the highest version among profiles count
#        (an older interview is stale). A model qualifies when every skill
#        in ROLE_SKILLS[role] and in require is in its profile with a score
#        of at least min_score. Of those, the one whose cost_usd summed
#        over those skills is lowest wins; a tie goes to the model name
#        first in sort order. None when no model qualifies. An unknown
#        role raises ValueError. (require is for skills a project's config
#        adds: "trace_format" with cognitive_trace on.)
#   [R5] within_budget(spent, estimate, cap=1.0) -> bool: True when spent
#        plus estimate is at most cap. The glue asks it before each task
#        with that task's estimated cost, and stops when it says no.
#   [R6] compare_table(profiles) -> str. One header line, then one line
#        per skill of SKILLS that any profile has, in SKILLS order, then
#        "score" and "cost" lines. Columns are separated by two spaces; the
#        first column is the skill padded to the longest first-column
#        entry; each model column is padded to the longest of the model
#        name, 6 and the column's longest cell. A cell is the score with 2
#        decimals, "-" when the profile lacks the skill; the cost line is
#        "$" plus the cost with 2 decimals.
#   [R8] A profile may carry "planned", a dict of skill -> the runs the
#        interview planned for it. When a skill's "tasks" is below its
#        planned count, its cell is the score followed by " (<tasks>/
#        <planned>)", e.g. "0.50 (2/3)": a score from fewer runs than
#        planned (the cap skipped some) is shown as such. A skill with no
#        planned count, or with as many runs as planned, shows the score
#        alone. A profile without "planned" shows scores alone. Models are in the order given. Trailing spaces are
#        stripped from each line; every line ends in "\n".
#   [R9] ROLE_MUST_PASS == {"red": ("passes_reference",), "refactor":
#        ("in_scope",)}: checks a role can't afford to fail even once. A
#        RED test that fails on correct code, or a refactor the scope gate
#        throws away, wastes the call however well the model did
#        otherwise, and a task's mean score hides it (a scope failure costs
#        a quarter of refactor-scope-2's score). pick_model gains
#        must_pass=None: None means ROLE_MUST_PASS.get(role, ()), and () turns
#        the rule off. A model doesn't qualify when any skill in
#        ROLE_SKILLS[role] or require has one of the must_pass checks in its
#        failed_checks. A skill without "failed_checks" (a profile saved
#        before it existed) counts as {}.
#   [R7] It is pure and deterministic, reads and writes no file, and
#        imports nothing (no module at all).
#
# How the steps map onto the code:
#   from acezero.utils.interview import (SKILLS, ROLE_SKILLS, ROLE_MUST_PASS, task_result,
#       model_profile, pick_model, within_budget, compare_table)
#   "TASK" is {"id": "patch-1", "skill": "green_patch",
#   "checks": ["applied", "in_scope", "tests_pass"]}, a module-level
#   constant of the test file. "the profile of <model>" is built in the
#   scenario from the task results its table gives: each row is
#   task_result({"id": <id>, "skill": <skill>, "checks": ["ok"]},
#   {"ok": <score>}, cost_usd=<cost>, seconds=<seconds>), then
#   model_profile(<model>, <version>, those results). Each scenario builds
#   what it uses in the test itself.
#   "<model>["planned"] = {...}" sets that key on the profile built for
#   <model> in the scenario.
#   "the module's source" is inspect.getsource(acezero.utils.interview),
#   the imported module, parsed with ast.parse; "has no import statement"
#   means no ast.Import or ast.ImportFrom node anywhere in the tree. Never
#   open the module by a file path: the sandbox's paths are not the build
#   machine's.
#
# Pinned text: none (a new module).
#
# Hand-written after the build (glue: ACE's sandbox, the model clients and
# the CLI; the header of each file says so):
#   - acezero/interview/tasks/<id>/: one fixture per task, with task.json
#     ({"id", "skill", "phase", "checks", "estimate_usd", "from"}: "from"
#     names the build or issue whose failure the task reproduces), the
#     feature text, the starting files and a reference implementation.
#     Each task must be passed by gpt-6-luna-pro and by Claude before it
#     goes in, so a model failing it shows a weakness, not a broken task.
#     Fixtures are tiny: one scenario, one module under 300 lines.
#   - The checks, from gates ACE already has: tests_pass (the pulse);
#     first_attempt; applied (patch applied); in_scope
#     (refactor_scope.out_of_scope_changes is empty); trace_valid
#     (cognitive_trace.check_reply); kills (killed/mutants of the RED
#     test against the reference, through run_mutants); fails_on_stub (RED's
#     test fails on the starting files); no_undefined_names (no NameError
#     at collection); not_truncated (finish_reason is not "length");
#     overlap (locate: the share of the reference units named); the rule
#     check each rule_following task defines.
#   - `ace interview <model> [--cap 1.0]`: runs each task once (twice for
#     green_retry, the retry being the skill), in a throwaway project
#     under ACE_HOME, stopping when within_budget says no. Writes
#     ACE_HOME/model_profiles/<model>.json (the profile plus the task
#     results and the date) and prints the profile's strengths and
#     weaknesses. `ace interview --compare` prints compare_table over the
#     saved profiles.
#   - Routing by role from profiles comes later, as its own spec: until a
#     model has ladder_min_samples real cycles of a task type, CycleRouter
#     would take pick_model's answer for the phase's role.
#   - Tests: tests/test_interview_wiring.py, by hand.
#
# Testing strategy: tests/test_interview.py, plain values, no model, no
# sandbox.

Feature: Model interview scoring and profiles

  @rule-R1
  Scenario: Each role needs a fixed set of skills
    Then SKILLS == ("red_exact", "red_self_contained", "green_new", "green_patch", "green_retry", "locate", "refactor_scope", "long_reply", "trace_format", "rule_following")
    And ROLE_SKILLS["refactor"] == ("refactor_scope", "green_patch", "long_reply")
    And ROLE_SKILLS["locate"] == ("locate",)
    And every skill in every ROLE_SKILLS value is in SKILLS

  @rule-R2
  Scenario: A task scores the mean of its checks
    When result = task_result(TASK, {"applied": True, "in_scope": False, "tests_pass": 0.5}, cost_usd=0.01, seconds=12.0)
    Then result == {"id": "patch-1", "skill": "green_patch", "score": 0.5, "passed": False, "missing": [], "failed": ["in_scope", "tests_pass"], "cost_usd": 0.01, "seconds": 12.0}

  @rule-R2
  Scenario: A missing check scores 0 and is listed, and checks the task does not name are ignored
    When result = task_result(TASK, {"tests_pass": True, "applied": 1, "extra": False}, cost_usd=0.0, seconds=1.0)
    Then result["score"] == 0.667
    And result["missing"] == ["in_scope"]
    And result["passed"] is False

  @rule-R2
  Scenario: A task passes only when every check scores 1
    Then task_result(TASK, {"applied": True, "in_scope": 1.0, "tests_pass": True}, cost_usd=0.0, seconds=0.0)["passed"] is True
    And task_result(TASK, {"applied": True, "in_scope": 1.5, "tests_pass": -2}, cost_usd=0.0, seconds=0.0)["score"] == 0.667

  @rule-R2
  Scenario: An unknown skill or a task with no checks is refused
    Then task_result({"id": "x", "skill": "juggling", "checks": ["ok"]}, {"ok": True}, cost_usd=0.0, seconds=0.0) raises ValueError
    And task_result({"id": "x", "skill": "locate", "checks": []}, {}, cost_usd=0.0, seconds=0.0) raises ValueError

  @rule-R3
  Scenario: A profile averages each skill's tasks and names strengths and weaknesses
    Given the profile of "small" at version 1 from:
      | id | skill          | score | cost  | seconds |
      | p1 | green_patch    | 1     | 0.010 | 20      |
      | p2 | green_patch    | 0.5   | 0.020 | 30      |
      | r1 | refactor_scope | 0.25  | 0.005 | 10      |
      | l1 | locate         | 0.9   | 0.001 | 5       |
    Then profile["skills"]["green_patch"] == {"score": 0.75, "tasks": 2, "passed": 1, "cost_usd": 0.03, "seconds": 50.0, "failed_checks": {"ok": 1}}
    And profile["score"] == 0.633
    And profile["cost_usd"] == 0.036
    And profile["seconds"] == 65.0
    And profile["strengths"] == ["locate"]
    And profile["weaknesses"] == ["refactor_scope"]
    And "red_exact" not in profile["skills"]

  @rule-R3
  Scenario: A profile needs at least one result
    Then model_profile("m", 1, []) raises ValueError

  @rule-R4
  Scenario: The cheapest model that meets every skill of the role is picked
    Given the profile of "big" at version 2 from:
      | id | skill          | score | cost | seconds |
      | a  | refactor_scope | 1     | 0.05 | 1       |
      | b  | green_patch    | 1     | 0.05 | 1       |
      | c  | long_reply     | 1     | 0.05 | 1       |
    And the profile of "small" at version 2 from:
      | id | skill          | score | cost | seconds |
      | a  | refactor_scope | 0.9   | 0.01 | 1       |
      | b  | green_patch    | 0.8   | 0.01 | 1       |
      | c  | long_reply     | 1     | 0.01 | 1       |
      | d  | locate         | 0.2   | 0.01 | 1       |
    Then pick_model([big, small], "refactor") == "small"
    And pick_model([big, small], "refactor", min_score=0.85) == "big"
    And pick_model([big, small], "locate") is None

  @rule-R4
  Scenario: Required extra skills must be met too, and a missing skill does not qualify
    Given the profile of "small" at version 1 from:
      | id | skill   | score | cost | seconds |
      | a  | locate  | 1     | 0.01 | 1       |
    And the profile of "traced" at version 1 from:
      | id | skill        | score | cost | seconds |
      | a  | locate       | 1     | 0.02 | 1       |
      | b  | trace_format | 1     | 0.02 | 1       |
    Then pick_model([small, traced], "locate") == "small"
    And pick_model([small, traced], "locate", require=("trace_format",)) == "traced"

  @rule-R4
  Scenario: Only the newest interview counts, and ties go to the first name
    Given the profile of "old" at version 1 from:
      | id | skill  | score | cost  | seconds |
      | a  | locate | 1     | 0.001 | 1       |
    And the profile of "beta" at version 2 from:
      | id | skill  | score | cost | seconds |
      | a  | locate | 1     | 0.01 | 1       |
    And the profile of "alpha" at version 2 from:
      | id | skill  | score | cost | seconds |
      | a  | locate | 1     | 0.01 | 1       |
    Then pick_model([old, beta, alpha], "locate") == "alpha"

  @rule-R2 @rule-R3 @rule-R9
  Scenario: A model that ever failed a must-pass check doesn't qualify for the role
    Given drifty = model_profile("drifty", 1, [task_result({"id": "s2", "skill": "refactor_scope", "checks": ["tests_pass", "in_scope", "changed", "dedup"]}, {"tests_pass": True, "in_scope": True, "changed": True, "dedup": True}, cost_usd=0.001, seconds=1.0), task_result({"id": "s2", "skill": "refactor_scope", "checks": ["tests_pass", "in_scope", "changed", "dedup"]}, {"tests_pass": True, "in_scope": True, "changed": True, "dedup": True}, cost_usd=0.001, seconds=1.0), task_result({"id": "s2", "skill": "refactor_scope", "checks": ["tests_pass", "in_scope", "changed", "dedup"]}, {"tests_pass": True, "in_scope": False, "changed": True, "dedup": True}, cost_usd=0.001, seconds=1.0), task_result({"id": "p", "skill": "green_patch", "checks": ["tests_pass"]}, {"tests_pass": True}, cost_usd=0.001, seconds=1.0), task_result({"id": "l", "skill": "long_reply", "checks": ["tests_pass"]}, {"tests_pass": True}, cost_usd=0.001, seconds=1.0)])
    And steady = model_profile("steady", 1, [task_result({"id": "s2", "skill": "refactor_scope", "checks": ["tests_pass", "in_scope", "changed", "dedup"]}, {"tests_pass": True, "in_scope": True, "changed": True, "dedup": True}, cost_usd=0.01, seconds=1.0), task_result({"id": "p", "skill": "green_patch", "checks": ["tests_pass"]}, {"tests_pass": True}, cost_usd=0.01, seconds=1.0), task_result({"id": "l", "skill": "long_reply", "checks": ["tests_pass"]}, {"tests_pass": True}, cost_usd=0.01, seconds=1.0)])
    Then drifty["skills"]["refactor_scope"]["score"] == 0.917
    And drifty["skills"]["refactor_scope"]["failed_checks"] == {"in_scope": 1}
    And pick_model([drifty, steady], "refactor") == "steady"
    And pick_model([drifty, steady], "refactor", must_pass=()) == "drifty"
    And ROLE_MUST_PASS == {"red": ("passes_reference",), "refactor": ("in_scope",)}

  @rule-R9
  Scenario: A profile saved before failed_checks existed counts as no failures
    Given old = {"model": "old", "version": 1, "skills": {"refactor_scope": {"score": 1.0, "cost_usd": 0.001}, "green_patch": {"score": 1.0, "cost_usd": 0.001}, "long_reply": {"score": 1.0, "cost_usd": 0.001}}}
    Then pick_model([old], "refactor") == "old"

  @rule-R4
  Scenario: An unknown role is refused
    Then pick_model([], "juggler") raises ValueError

  @rule-R5
  Scenario: The budget allows a task only while the total stays within the cap
    Then within_budget(0.90, 0.10) is True
    And within_budget(0.95, 0.10) is False
    And within_budget(0.0, 0.5, cap=0.25) is False

  @rule-R6
  Scenario: The comparison table puts skills in rows and models in columns
    Given the profile of "luna" at version 1 from:
      | id | skill       | score | cost | seconds |
      | a  | green_patch | 1     | 0.20 | 1       |
      | b  | locate      | 0.75  | 0.10 | 1       |
    And the profile of "ministral-8b" at version 1 from:
      | id | skill       | score | cost | seconds |
      | a  | green_patch | 0.5   | 0.02 | 1       |
    Then compare_table([luna, ministral-8b]) == "             luna    ministral-8b\ngreen_patch  1.00    0.50\nlocate       0.75    -\nscore        0.88    0.50\ncost         $0.30   $0.02\n"

  @rule-R6 @rule-R8
  Scenario: A score from fewer runs than planned shows its count
    Given the profile of "claude" at version 1 from:
      | id | skill          | score | cost | seconds |
      | a  | refactor_scope | 0.5   | 0.04 | 1       |
      | b  | refactor_scope | 0.5   | 0.04 | 1       |
      | c  | locate         | 1     | 0.01 | 1       |
    And claude["planned"] = {"refactor_scope": 3, "locate": 1}
    And the profile of "luna" at version 1 from:
      | id | skill  | score | cost | seconds |
      | c  | locate | 1     | 0.01 | 1       |
    Then compare_table([claude, luna]) == "                claude      luna\nlocate          1.00        1.00\nrefactor_scope  0.50 (2/3)  -\nscore           0.75        1.00\ncost            $0.09       $0.01\n"

  @rule-R7
  Scenario: The module imports nothing
    Then the module's source has no import statement
