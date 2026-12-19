# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Interview glue (features/model_interview.feature, "Hand-written after the
build"): the fixtures, the checks, the budget, saving profiles and the
`ace interview` command. Hand-written: the runner needs the sandbox and a
model, so a session is replaced by a stub here.
"""

import json

import pytest

from acezero.cli.main import main
from acezero.interview import runner
from acezero.utils.interview import SKILLS, compare_table, model_profile


def test_every_fixture_is_a_known_skill_with_its_files():
    tasks = runner.load_tasks()

    assert {task.data["skill"] for task in tasks} == set(SKILLS)
    for task in tasks:
        assert task.data["phase"] in runner._PHASES
        assert task.data["checks"] and task.data["estimate_usd"] > 0 and task.data["from"]
        assert (task.root / "feature.feature").exists()
        start, reference = task.files("start"), task.files("reference")
        assert not any(name.endswith(".txt") for name in [*start, *reference])
        if task.data["phase"] != "refactor":
            assert task.data["implementation"] in reference or task.data["phase"] == "locate"


def test_fixture_code_is_inert_in_the_package():
    # ACE pulses the package's .py files into the sandbox and pytest
    # collects test_*.py: fixture code must not be either.
    assert not list(runner.TASKS_DIR.rglob("*.py"))


def test_load_tasks_can_pick_tasks_and_refuses_unknown_ones():
    assert [task.id for task in runner.load_tasks(only=["locate-1"])] == ["locate-1"]
    with pytest.raises(ValueError, match="nope"):
        runner.load_tasks(only=["nope"])


def test_rule_obeyed_needs_every_required_text_and_no_forbidden_one():
    check = {"forbid": ["print("], "require": ["getLogger(__name__)"]}

    assert runner.rule_obeyed("logger = logging.getLogger(__name__)\n", check)
    assert not runner.rule_obeyed("print('x')\nlogging.getLogger(__name__)\n", check)
    assert not runner.rule_obeyed("x = 1\n", check)


def test_in_scope_allows_the_expected_units_new_units_and_imports():
    start = "def a():\n    return 1\n\n\ndef b():\n    return 2\n"

    assert runner.in_scope(start, start.replace("return 1", "return 10"), {"a"})
    assert runner.in_scope(start, "import os\n\n" + start + "\n\ndef c():\n    return 3\n", {"a"})
    assert not runner.in_scope(start, start.replace("return 2", "return 20"), {"a"})
    assert not runner.in_scope(start, "def a(:\n", {"a"})


def test_named_units_reads_lists_and_backticks():
    reply = "1. `_record`\n- statement  (formats the lines)\nCart.add\n_record\n"

    assert runner.named_units(reply) == ["_record", "statement", "Cart.add"]
    assert runner.overlap(["statement", "_record"], {"_record"}) == 1.0
    assert runner.overlap(["statement"], {"_record"}) == 0.0


def test_truncated_and_gate_results_come_from_the_gates():
    gates = [
        {"gate": "model reply", "passed": False, "detail": "returned truncated content (finish_reason=length)"},
        {"gate": "patch applied", "passed": False, "detail": ""},
        {"gate": "patch applied", "passed": True, "detail": ""},
    ]

    assert runner.truncated(gates)
    assert not runner.truncated([{"gate": "model reply", "passed": False, "detail": "timeout"}])
    assert runner.gate_passed(gates, "patch applied") is True
    assert runner.gate_passed(gates, "trace") is None


def _fake_run(scores):
    def run_task(task, model, workdir):
        return {"id": task.id, "skill": task.data["skill"], "score": scores.get(task.id, 1.0),
                "passed": scores.get(task.id, 1.0) == 1.0, "missing": [], "cost_usd": 0.1, "seconds": 2.0,
                "checks": {}}
    return run_task


def test_the_interview_stops_at_the_cap_and_lists_what_it_skipped(monkeypatch):
    monkeypatch.setattr(runner, "run_task", _fake_run({}))

    record = runner.interview("m", cap=0.25, only=["green-new-1", "locate-1", "red-exact-1"], repeat=1,
                              progress=lambda _: None)

    # each task spends 0.1; before red-exact-1, 0.2 spent + its 0.03 estimate fits 0.25
    assert [r["id"] for r in record["results"]] == ["green-new-1", "locate-1", "red-exact-1"]
    # after green-new-1, 0.1 spent + locate-1's 0.01 estimate is over 0.105
    record = runner.interview("m", cap=0.105, only=["green-new-1", "locate-1", "red-exact-1"], repeat=1,
                              progress=lambda _: None)
    assert [r["id"] for r in record["results"]] == ["green-new-1"]
    assert record["skipped"] == ["locate-1", "red-exact-1"]
    assert record["profile"]["model"] == "m" and record["profile"]["version"] == runner.INTERVIEW_VERSION


def test_a_cap_below_every_estimate_runs_nothing(monkeypatch):
    monkeypatch.setattr(runner, "run_task", _fake_run({}))

    with pytest.raises(ValueError, match="no interview task ran"):
        runner.interview("m", cap=0.0, progress=lambda _: None)


def test_a_task_that_raises_scores_zero_and_the_interview_goes_on(monkeypatch, tmp_path):
    class Broken:
        def __init__(self, *args):
            raise RuntimeError("no sandbox")

    monkeypatch.setattr(runner, "_Session", Broken)
    task = runner.load_tasks(only=["locate-1"])[0]

    result = runner.run_task(task, "m", tmp_path)

    assert result["score"] == 0 and result["missing"] == ["overlap", "concise"]
    assert result["cost_usd"] == 0.0


def test_profiles_are_saved_under_ace_home_and_compared(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ACE_HOME", str(tmp_path))
    monkeypatch.setattr(runner, "run_task", _fake_run({"locate-1": 0.5}))

    with pytest.raises(SystemExit) as done:
        main(["interview", "openrouter/x/small", "--task", "locate-1", "--task", "green-new-1", "--repeat", "1"])

    assert done.value.code == 0
    saved = json.loads((tmp_path / "model_profiles" / "openrouter_x_small.json").read_text())
    assert saved["profile"]["skills"]["locate"]["score"] == 0.5
    assert [r["id"] for r in saved["results"]] == ["green-new-1", "locate-1"]
    assert "weaknesses: -" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        main(["interview", "--compare"])
    table = capsys.readouterr().out
    assert table.splitlines()[0].split() == ["openrouter/x/small"]
    assert "locate     0.50" in table


def test_the_command_needs_a_model_or_compare(capsys):
    with pytest.raises(SystemExit) as done:
        main(["interview"])

    assert done.value.code == 2
    assert "name a model" in capsys.readouterr().err


def test_each_task_runs_repeat_times_and_the_profile_averages_the_runs(monkeypatch):
    runs = iter([1.0, 0.0, 0.5])

    def run_task(task, model, workdir):
        score = next(runs)
        return {"id": task.id, "skill": task.data["skill"], "score": score, "passed": score == 1.0,
                "missing": [], "cost_usd": 0.01, "seconds": 1.0, "checks": {}}

    monkeypatch.setattr(runner, "run_task", run_task)

    record = runner.interview("m", only=["locate-1"], repeat=3, progress=lambda _: None)

    assert [r["id"] for r in record["results"]] == ["locate-1"] * 3
    assert record["profile"]["skills"]["locate"] == {
        "score": 0.5, "tasks": 3, "passed": 1, "cost_usd": 0.03, "seconds": 3.0, "failed_checks": {},
    }
    assert record["repeat"] == 3
    with pytest.raises(ValueError, match="repeat"):
        runner.interview("m", repeat=0, progress=lambda _: None)


def test_a_new_interview_records_the_runs_it_planned_per_skill(monkeypatch):
    def run_task(task, model, workdir):
        return {"id": task.id, "skill": task.data["skill"], "score": 1.0, "passed": True,
                "missing": [], "cost_usd": 0.01, "seconds": 1.0, "checks": {}}

    monkeypatch.setattr(runner, "run_task", run_task)

    record = runner.interview("m", only=["locate-1", "green-new-1"], repeat=2, progress=lambda _: None)

    assert record["profile"]["planned"] == {"locate": 2, "green_new": 2}


def test_an_older_saved_profile_gets_its_planned_runs_from_repeat_and_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "profiles_dir", lambda: tmp_path)
    (tmp_path / "baseline").mkdir()
    (tmp_path / "baseline" / "ignored.json").write_text("not json")

    def result(task_id, skill):
        return {"id": task_id, "skill": skill, "score": 0.5, "passed": False,
                "missing": [], "cost_usd": 0.01, "seconds": 1.0, "checks": {}}

    results = [result("refactor-scope-1", "refactor_scope")] * 2 + [result("locate-1", "locate")] * 3
    profile = model_profile("old", runner.INTERVIEW_VERSION, results)
    (tmp_path / "old.json").write_text(json.dumps(
        {"profile": profile, "results": results, "skipped": ["refactor-scope-1", "red-exact-1"], "repeat": 3}))
    (tmp_path / "older.json").write_text(json.dumps(
        {"profile": {**profile, "model": "older"}, "results": results, "skipped": []}))

    old, older = runner.saved_profiles()

    assert old["planned"] == {"locate": 3, "red_exact": 3, "refactor_scope": 3}
    assert "planned" not in older
    assert "0.50 (2/3)" in compare_table([old])


def test_unit_source_finds_a_def_and_tolerates_bad_source():
    source = "X = 1\n\n\ndef f():\n    return X\n"
    assert runner.unit_source(source, "f") == "def f():\n    return X"
    assert runner.unit_source(source, "g") == ""
    assert runner.unit_source("def f(:\n", "f") == ""


def test_refactor_quality_scores_only_the_checks_a_task_names():
    data = {"checks": ["tests_pass", "in_scope", "changed", "dedup"],
            "dedup": {"unit": "f", "line": "raise E", "max": 1}}
    green = "def f(a, b):\n    if a:\n        raise E\n    if b:\n        raise E\n"
    better = "def f(a, b):\n    if a or b:\n        raise E\n"

    assert runner.refactor_quality(data, green, green) == {"changed": False, "dedup": False}
    assert runner.refactor_quality(data, green, better) == {"changed": True, "dedup": True}
    assert runner.refactor_quality({"checks": ["tests_pass", "in_scope"]}, green, better) == {}


def test_refactor_scope_2_starts_with_the_repeated_line_in_scope():
    task = runner.load_tasks(only=["refactor-scope-2"])[0]
    green = task.files("start")["src/ledger.py"]
    rule = task.data["dedup"]
    assert runner.unit_source(green, rule["unit"]).count(rule["line"]) == 2
    assert runner.refactor_quality(task.data, green, green)["dedup"] is False


def test_an_older_saved_profile_gets_failed_checks_from_its_results(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "profiles_dir", lambda: tmp_path)

    def result(task_id, skill, checks):
        return {"id": task_id, "skill": skill, "score": 1.0, "passed": True,
                "missing": [], "cost_usd": 0.01, "seconds": 1.0, "checks": checks}

    results = [
        result("refactor-scope-2", "refactor_scope",
               {"tests_pass": True, "in_scope": False, "changed": True, "dedup": True}),
        result("refactor-scope-2", "refactor_scope",
               {"tests_pass": True, "in_scope": True, "changed": True}),
        result("refactor-scope-1", "refactor_scope", {"tests_pass": True, "in_scope": True}),
        result("gone-task", "refactor_scope", {"x": False}),
    ]
    skills = {"refactor_scope": {"score": 0.9, "tasks": 4, "passed": 2, "cost_usd": 0.04, "seconds": 4.0}}
    profile = {"model": "old", "version": runner.INTERVIEW_VERSION, "skills": skills}
    (tmp_path / "old.json").write_text(json.dumps({"profile": profile, "results": results, "skipped": []}))

    (loaded,) = runner.saved_profiles()

    assert loaded["skills"]["refactor_scope"]["failed_checks"] == {"in_scope": 1, "dedup": 1}
