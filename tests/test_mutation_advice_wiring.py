# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Mutation advice glue (features/mutation_advice.feature, "Hand-written
after the build"): the config keys, PythonLanguagePod.mutation_advice running
each mutant of the cycle's lines in the sandbox (in one session through
orchestrator.run_mutants, or one pulse each), the in-sandbox driver
acezero/harness/ace_mutate.py run for real outside the sandbox, and
TDDCycleRunner logging the result. Advice only: nothing here changes a cycle's outcome or files.

Hand-written: ACE's sandbox cannot import the pod or the runner. Mocked
worker and orchestrator.
"""

import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.podman_runner import mutant_outcomes
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.cli.config import ProjectConfig

START = "def price(qty):\n    return qty * 2\n"
FINAL = (
    "def price(qty):\n"
    "    if qty <= 0:\n"
    "        return 0\n"
    "    return qty * 2\n"
)
TEST = "from price import price\n\n\ndef test_price():\n    assert price(2) == 4\n"


def _setup(tmp_path, *, survive=(), raise_on=(), on=True, limit=10, final=FINAL):
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "tests").mkdir(exist_ok=True)
    impl = tmp_path / "src" / "price.py"
    impl.write_text(final)
    test = tmp_path / "tests" / "test_price.py"
    test.write_text(TEST)
    (tmp_path / "src" / "other.py").write_text("X = 1\n")
    orchestrator = MagicMock()
    calls = []

    def pulse(files):
        calls.append(files)
        source = files["price.py"]
        if any(marker in source for marker in raise_on):
            raise RuntimeError("sandbox gone")
        return PhaseResult(passed=any(marker in source for marker in survive), output="")

    orchestrator.pulse.side_effect = pulse
    # the one-pulse-per-mutant path; the batched session is tested below
    orchestrator.run_mutants.side_effect = NotImplementedError
    pod = PythonLanguagePod(
        MagicMock(), tmp_path, orchestrator, mutation_advice=on, mutation_limit=limit,
    )
    spec = PodSpec(feature_requirement="price", test_file=test, implementation_file=impl, cycle_number=1)
    pod._cycle_start_impl[(str(impl), 1)] = START
    return pod, spec, calls


def test_each_mutant_of_the_cycle_lines_runs_once_with_the_module_tests(tmp_path):
    pod, spec, calls = _setup(tmp_path)

    advice = pod.mutation_advice(spec)

    # lines 2 and 3 are new (`<=`, `0`; the return value, `0`); line 4 was
    # there at the cycle's start, so it gets no mutant
    assert advice["mutants"] == 4 and len(calls) == 4
    for files in calls:
        assert files["test_price.py"] == TEST
        assert files["other.py"] == "X = 1\n"
        assert files["price.py"] != FINAL
    assert advice["survivors"] == [] and advice["killed"] == 4
    assert advice["gate"] == {"gate": "mutation", "passed": True, "detail": ""}
    assert pod.mutation_findings == []


def test_a_mutant_the_tests_miss_is_a_survivor_and_is_reported(tmp_path):
    pod, spec, _ = _setup(tmp_path, survive=("if qty > 0:",))

    advice = pod.mutation_advice(spec)

    assert advice["survivors"] == [{"line": 2, "description": "`<=` -> `>`"}]
    assert advice["killed"] == advice["mutants"] - 1
    assert advice["gate"] == {
        "gate": "mutation", "passed": False, "detail": "price.py:2: `<=` -> `>` survived",
    }
    assert pod.mutation_findings == [{"path": "price.py", "line": 2, "description": "`<=` -> `>`",
                                      "text": "    if qty <= 0:"}]


def test_the_limit_caps_the_mutants_run(tmp_path):
    pod, spec, calls = _setup(tmp_path, limit=2)

    assert pod.mutation_advice(spec)["mutants"] == 2
    assert len(calls) == 2


def test_a_run_that_fails_kills_nothing_and_is_counted(tmp_path):
    pod, spec, _ = _setup(tmp_path, raise_on=("if qty > 0:",))

    advice = pod.mutation_advice(spec)

    assert advice["errors"] == 1
    assert advice["survivors"] == []
    assert advice["killed"] == advice["mutants"] - 1


@pytest.mark.parametrize("case", ["off", "unchanged", "no cycle start"])
def test_nothing_runs_when_off_or_when_the_cycle_changed_nothing(tmp_path, case):
    pod, spec, calls = _setup(tmp_path, on=case != "off", final=START if case == "unchanged" else FINAL)
    if case == "no cycle start":
        pod._cycle_start_impl.clear()

    assert pod.mutation_advice(spec) is None
    assert calls == []


def _runner(advice):
    runner = SimpleNamespace(_pod=SimpleNamespace(mutation_advice=advice), _emit_event_log=MagicMock())
    spec = PodSpec(feature_requirement="price", test_file=None, implementation_file=None,
                   cycle_number=3, scenario_name="Prices")
    return runner, spec


def test_the_runner_logs_the_advice_as_an_event():
    result = {"mutants": 1, "killed": 0, "errors": 0, "survivors": [{"line": 2, "description": "d"}],
              "gate": {"gate": "mutation", "passed": False, "detail": "x"}}
    runner, spec = _runner(lambda s: result)

    TDDCycleRunner._mutation_advice(runner, spec)

    runner._emit_event_log.assert_called_once_with(
        "mutation_advice", scenario="Prices", cycle=3, data=result,
    )


def test_a_failing_advice_never_stops_the_cycle():
    def boom(spec):
        raise RuntimeError("no sandbox")

    runner, spec = _runner(boom)

    TDDCycleRunner._mutation_advice(runner, spec)  # no exception

    runner._emit_event_log.assert_not_called()


def test_a_pod_without_mutation_advice_is_skipped():
    runner = SimpleNamespace(_pod=SimpleNamespace(), _emit_event_log=MagicMock())

    TDDCycleRunner._mutation_advice(runner, PodSpec(feature_requirement="x", test_file=None,
                                                    implementation_file=None, cycle_number=1))

    runner._emit_event_log.assert_not_called()


def _project(tmp_path, text):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(text)
    return tmp_path


def test_the_config_keys_default_to_off_and_ten(tmp_path):
    config = ProjectConfig.load(_project(tmp_path, "playbook_id: x\n"))

    assert config.mutation_advice is False
    assert config.mutation_limit == 10


def test_the_config_keys_are_read(tmp_path):
    config = ProjectConfig.load(_project(tmp_path, "mutation_advice: true\nmutation_limit: 4\n"))

    assert config.mutation_advice is True
    assert config.mutation_limit == 4


@pytest.mark.parametrize("value", ["0", "-1", "two", "true", "1.5"])
def test_a_mutation_limit_that_is_not_a_positive_whole_number_is_refused(tmp_path, value):
    with pytest.raises(ValueError, match="mutation_limit"):
        ProjectConfig.load(_project(tmp_path, f"mutation_limit: {value}\n"))


# --- one sandbox session for all the mutants (orchestrator.run_mutants) ---


def test_the_mutants_run_in_one_session_when_the_orchestrator_can(tmp_path):
    pod, spec, calls = _setup(tmp_path)
    pod._orchestrator.run_mutants.side_effect = None
    pod._orchestrator.run_mutants.return_value = ["killed", "survived", "killed", "error"]

    advice = pod.mutation_advice(spec)

    assert calls == []  # no pulse
    files, test_ids, module, sources = pod._orchestrator.run_mutants.call_args.args
    assert files["price.py"] == FINAL  # the baseline runs the code as it stands
    assert files["test_price.py"] == TEST and files["other.py"] == "X = 1\n"
    assert test_ids == ["test_price.py"] and module == "price"
    assert len(sources) == 4 and FINAL not in sources
    assert advice["killed"] == 2 and advice["errors"] == 1
    assert advice["survivors"] == [{"line": 3, "description": "return value -> `None`"}]
    assert advice["seconds"] >= 0


def test_when_the_tests_fail_without_a_mutant_nothing_is_reported(tmp_path):
    pod, spec, calls = _setup(tmp_path)
    pod._orchestrator.run_mutants.side_effect = None
    pod._orchestrator.run_mutants.return_value = None

    advice = pod.mutation_advice(spec)

    assert calls == []
    assert advice["skipped"] == "the tests fail without a mutant"
    assert advice["survivors"] == [] and advice["killed"] == 0
    assert advice["gate"]["passed"] is True
    assert pod.mutation_findings == []


def test_a_session_that_breaks_counts_every_mutant_as_an_error(tmp_path):
    pod, spec, calls = _setup(tmp_path)
    pod._orchestrator.run_mutants.side_effect = RuntimeError("podman gone")

    advice = pod.mutation_advice(spec)

    assert calls == []
    assert advice["errors"] == advice["mutants"] == 4
    assert advice["survivors"] == []


def test_a_package_module_is_named_by_its_dotted_path(tmp_path):
    pod, spec, _ = _setup(tmp_path)
    pod._orchestrator.run_mutants.side_effect = None
    pod._orchestrator.run_mutants.return_value = ["killed"] * 4
    pod._key = lambda path: f"pkg/sub/{Path(path).name}"

    pod.mutation_advice(spec)

    assert pod._orchestrator.run_mutants.call_args.args[2] == "pkg.sub.price"


@pytest.mark.parametrize(("stdout", "expected"), [
    ("ACE-MUTANT baseline passed\nACE-MUTANT 0 killed\nACE-MUTANT 1 survived\n", ["killed", "survived"]),
    ("ACE-MUTANT baseline passed\nACE-MUTANT 0 killed\n", ["killed", "error"]),
    ("noise\nACE-MUTANT baseline passed\nACE-MUTANT 1 error\nACE-MUTANT 0 survived\n", ["survived", "error"]),
    ("ACE-MUTANT baseline failed\n", None),
    ("", None),
])
def test_the_driver_output_gives_one_outcome_per_mutant(stdout, expected):
    assert mutant_outcomes(stdout, 2) == expected


# --- the driver itself, run for real (no sandbox) ---

DRIVER = Path(__file__).resolve().parent.parent / "acezero" / "harness" / "ace_mutate.py"


def _drive(tmp_path, test, mutants):
    (tmp_path / "price.py").write_text(FINAL)
    (tmp_path / "test_price.py").write_text(test)
    shutil.copy(DRIVER, tmp_path / "_ace_mutate.py")
    (tmp_path / "_ace_mutants").mkdir()
    for index, source in enumerate(mutants):
        (tmp_path / "_ace_mutants" / f"{index}.txt").write_text(source)
    result = subprocess.run(
        [sys.executable, "-B", "-P", str(tmp_path / "_ace_mutate.py"), "price", "10", "60",
         str(tmp_path / "test_price.py")],
        cwd=tmp_path, env={"PYTHONPATH": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_the_driver_runs_each_mutant_in_place_of_the_module(tmp_path):
    test = TEST + "\n\ndef test_free():\n    assert price(0) == 0\n"
    stdout = _drive(tmp_path, test, [
        FINAL.replace("qty <= 0", "qty < 0"),         # price(0) is still 0: survives
        FINAL.replace("qty * 2", "qty * 3"),          # price(2) == 6: killed
        FINAL.replace("return 0", "return 0 +"),      # does not compile: killed
        "import time\ntime.sleep(5)\n" + FINAL,      # slow, still passes: survives
    ])

    assert mutant_outcomes(stdout, 4) == ["survived", "killed", "killed", "survived"]
    assert (tmp_path / "price.py").read_text() == FINAL  # nothing written over


def test_the_driver_runs_no_mutant_when_the_baseline_fails(tmp_path):
    stdout = _drive(tmp_path, TEST.replace("== 4", "== 5"), [FINAL.replace("qty * 2", "qty * 3")])

    assert stdout.strip() == "ACE-MUTANT baseline failed"
