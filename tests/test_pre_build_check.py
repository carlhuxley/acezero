# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.gherkin_feature_bridge import ScenarioSpec
from acezero.agents.incremental_planner import TestIncrement
from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.cli.main import _TerminalProgress


def test_pre_build_check_passes_existing_test_with_red_files_without_model_usage(tmp_path):
    test_file = tmp_path / "tests" / "test_add.py"
    implementation_file = tmp_path / "src" / "add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text('def test_existing():\n    assert True\n')
    implementation_file.write_text("VALUE = 1\n")

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    spec = PodSpec(
        feature_requirement="Add a value",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.pre_build_check(spec)

    expected_files = {
        "test_add.py": "def test_existing():\n    assert True\n",
        "add.py": "VALUE = 1\n",
    }
    assert result.passed is True
    assert orchestrator.pulse.call_count == 1
    orchestrator.pulse.assert_called_once_with(expected_files)
    assert worker.mock_calls == []
    assert pod.token_usage() == []


def test_pre_build_check_passes_without_pulsing_when_test_file_is_missing(tmp_path):
    worker = MagicMock()
    orchestrator = MagicMock()
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    spec = PodSpec(
        feature_requirement="Add a value",
        test_file=tmp_path / "tests" / "test_missing.py",
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )

    result = pod.pre_build_check(spec)

    assert result.passed is True
    orchestrator.pulse.assert_not_called()


def test_pre_build_check_reports_existing_test_failure_with_scipy_digest(tmp_path):
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_add():\n    import scipy\n")

    failure_output = (
        "=================================== FAILURES ===================================\n"
        "___________________________________ test_add ___________________________________\n"
        "E   ModuleNotFoundError: No module named 'scipy'\n"
        "=========================== short test summary info ============================\n"
        "FAILED test_add.py::test_add - ModuleNotFoundError: No module named 'scipy'\n"
        "1 failed in 0.01s\n"
    )
    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output=failure_output
    )
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    spec = PodSpec(
        feature_requirement="Add a value",
        test_file=test_file,
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )

    result = pod.pre_build_check(spec)

    assert result.passed is False
    assert result.error is not None
    assert result.error.startswith(
        "PRE_BUILD_FAILED: test_add.py fails before this build changes anything"
    )
    assert "test_add" in result.error
    assert "No module named 'scipy'" in result.error


def test_pre_build_check_reports_sandbox_pulse_exception(tmp_path):
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_add():\n    assert True\n")

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = RuntimeError("podman: image not found")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    spec = PodSpec(
        feature_requirement="Add a value",
        test_file=test_file,
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )

    result = pod.pre_build_check(spec)

    assert result.passed is False
    assert result.error == (
        "PRE_BUILD_FAILED: could not run the sandbox: podman: image not found"
    )


def test_gherkin_pre_build_failure_skips_both_selected_scenarios(tmp_path):
    test_file = tmp_path / "tests" / "test_build.py"
    implementation_file = tmp_path / "src" / "build.py"
    scenarios = [
        ScenarioSpec(name="First scenario"),
        ScenarioSpec(name="Second scenario"),
    ]

    class Planner:
        def next_increment_for_scenario(
            self, *, requirement, cycle_number, scenario, gherkin_context,
            test_file, impl_file,
        ):
            return TestIncrement(
                test_name=f"test_{scenario.name.lower().replace(' ', '_')}",
                description=scenario.name,
                test_file=test_file,
                implementation_file=impl_file,
            )

        def next_increment(self, *args, **kwargs):
            raise AssertionError("Gherkin builds should use scenario planning")

    pod = MagicMock()
    pod.pre_build_check.return_value = PhaseResult(
        passed=False,
        output="baseline test failure",
        error="PRE_BUILD_FAILED: baseline test failure",
    )
    pod.run_red.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []

    runner = IterativeTDDRunner(pod, Planner())
    result = runner.run(
        "Build the feature",
        gherkin_context="Feature: Build\n",
        gherkin_scenarios=scenarios,
        test_file=test_file,
        impl_file=implementation_file,
    )

    assert pod.run_red.call_count == 0
    assert result.complete is False
    assert result.cycles == []
    assert result.scenario_outcomes == {
        "First scenario": False,
        "Second scenario": False,
    }
    assert result.pre_build_error == "PRE_BUILD_FAILED: baseline test failure"


def test_gherkin_build_without_pre_build_check_runs_first_scenario_red(tmp_path):
    scenario = ScenarioSpec(name="First scenario")
    test_file = tmp_path / "tests" / "test_build.py"
    implementation_file = tmp_path / "src" / "build.py"

    class Planner:
        def next_increment_for_scenario(
            self, *, requirement, cycle_number, scenario, gherkin_context,
            test_file, impl_file,
        ):
            return TestIncrement(
                test_name="test_first_scenario",
                description=scenario.name,
                test_file=test_file,
                implementation_file=impl_file,
            )

        def next_increment(self, *args, **kwargs):
            raise AssertionError("Gherkin builds should use scenario planning")

    class PodWithoutPreBuildCheck:
        def __init__(self):
            self.red_calls = 0

        def run_red(self, spec):
            self.red_calls += 1
            return PhaseResult(passed=True, output="1 passed")

        def run_green(self, spec):
            raise AssertionError("GREEN should be skipped after passing RED")

        def run_refactor(self, spec):
            raise AssertionError("REFACTOR should be skipped after passing RED")

        def token_usage(self):
            return []

    pod = PodWithoutPreBuildCheck()
    runner = IterativeTDDRunner(pod, Planner())

    result = runner.run(
        "Build the feature",
        gherkin_context="Feature: Build\n",
        gherkin_scenarios=[scenario],
        test_file=test_file,
        impl_file=implementation_file,
    )

    assert pod.red_calls == 1
    assert result.pre_build_error is None


def test_planner_complete_without_gherkin_scenarios_skips_pre_build_check():
    from acezero.agents.incremental_planner import COMPLETE

    planner = MagicMock()
    planner.next_increment.return_value = COMPLETE
    pod = MagicMock()

    result = IterativeTDDRunner(pod, planner).run("Build the feature")

    pod.pre_build_check.assert_not_called()
    assert result.pre_build_error is None


def test_gherkin_pre_build_pass_reports_before_planning_scenarios_a_and_b(tmp_path):
    test_file = tmp_path / "tests" / "test_build.py"
    implementation_file = tmp_path / "src" / "build.py"
    order = []

    class Planner:
        def __init__(self):
            self.calls = []

        def next_increment_for_scenario(
            self, *, requirement, cycle_number, scenario, gherkin_context,
            test_file, impl_file,
        ):
            assert "pre_build_check" in order
            self.calls.append((scenario.name, cycle_number))
            order.append("planner")
            return TestIncrement(
                test_name=f"test_{scenario.name.lower()}",
                description=scenario.name,
                test_file=test_file,
                implementation_file=impl_file,
            )

        def next_increment(self, *args, **kwargs):
            raise AssertionError("Gherkin builds should use scenario planning")

    class Pod:
        def __init__(self, planner):
            self.planner = planner

        def pre_build_check(self, spec):
            assert self.planner.calls == []
            order.append("pre_build_check")
            return PhaseResult(passed=True, output="guard check passed")

        def run_red(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def run_green(self, spec):
            raise AssertionError("GREEN should be skipped after passing RED")

        def run_refactor(self, spec):
            raise AssertionError("REFACTOR should be skipped after passing RED")

        def token_usage(self):
            return []

    class Progress:
        def __init__(self):
            self.events = []

        def pre_build(self, result):
            self.events.append(("pre_build", result.passed))

        def started(self, cycle_number, total, scenario_name):
            self.events.append(("started", cycle_number, total, scenario_name))

        def finished(self, *args, **kwargs):
            pass

    planner = Planner()
    progress = Progress()
    runner = IterativeTDDRunner(Pod(planner), planner, progress=progress)

    runner.run(
        "Build the feature",
        gherkin_context="Feature: Build\n",
        gherkin_scenarios=[ScenarioSpec(name="A"), ScenarioSpec(name="B")],
        test_file=test_file,
        impl_file=implementation_file,
    )

    assert progress.events[:2] == [
        ("pre_build", True),
        ("started", 1, 2, "A"),
    ]
    assert order.index("pre_build_check") < order.index("planner")


def test_failed_pre_build_reports_only_failure_and_never_plans_scenarios(tmp_path):
    test_file = tmp_path / "tests" / "test_build.py"
    implementation_file = tmp_path / "src" / "build.py"

    class Planner:
        def __init__(self):
            self.calls = []

        def next_increment_for_scenario(
            self, *, requirement, cycle_number, scenario, gherkin_context,
            test_file, impl_file,
        ):
            self.calls.append((scenario.name, cycle_number))
            raise AssertionError("Planner must not be called after a failed check")

        def next_increment(self, *args, **kwargs):
            raise AssertionError("Gherkin builds should use scenario planning")

    class Progress:
        def __init__(self):
            self.events = []

        def pre_build(self, result):
            self.events.append(("pre_build", result.passed))

        def started(self, *args, **kwargs):
            self.events.append(("started", *args))

        def finished(self, *args, **kwargs):
            self.events.append(("finished", *args))

    pod = MagicMock()
    pod.pre_build_check.return_value = PhaseResult(
        passed=False,
        output="baseline test failure",
        error="PRE_BUILD_FAILED: baseline test failure",
    )
    planner = Planner()
    progress = Progress()
    runner = IterativeTDDRunner(pod, planner, progress=progress)

    runner.run(
        "Build the feature",
        gherkin_context="Feature: Build\n",
        gherkin_scenarios=[ScenarioSpec(name="A"), ScenarioSpec(name="B")],
        test_file=test_file,
        impl_file=implementation_file,
    )

    assert progress.events == [("pre_build", False)]
    assert planner.calls == []


def test_gherkin_scenario_without_pinned_paths_skips_pre_build_check(tmp_path):
    scenario = ScenarioSpec(name="A")

    class Planner:
        def next_increment_for_scenario(
            self, *, requirement, cycle_number, scenario, gherkin_context,
            test_file, impl_file,
        ):
            return TestIncrement(
                test_name="test_a",
                description=scenario.name,
                test_file=tmp_path / "test_build.py",
                implementation_file=tmp_path / "build.py",
            )

        def next_increment(self, *args, **kwargs):
            raise AssertionError("Gherkin builds should use scenario planning")

    class Pod:
        def __init__(self):
            self.pre_build_calls = 0
            self.red_calls = 0

        def pre_build_check(self, spec):
            self.pre_build_calls += 1
            return PhaseResult(passed=True, output="check passed")

        def run_red(self, spec):
            self.red_calls += 1
            return PhaseResult(passed=True, output="1 passed")

        def run_green(self, spec):
            raise AssertionError("GREEN should be skipped after passing RED")

        def run_refactor(self, spec):
            raise AssertionError("REFACTOR should be skipped after passing RED")

        def token_usage(self):
            return []

    pod = Pod()
    result = IterativeTDDRunner(pod, Planner()).run(
        "Build the feature",
        gherkin_context="Feature: Build\n",
        gherkin_scenarios=[scenario],
    )

    assert pod.pre_build_calls == 0
    assert pod.red_calls == 1
    assert result.pre_build_error is None


def test_terminal_progress_prints_passed_pre_build_guard_report(capsys):
    result = PhaseResult(
        passed=True,
        output="guarding with 3 test file(s), 1 skipped: fail at baseline",
    )

    _TerminalProgress().pre_build(result)

    assert capsys.readouterr().out == (
        "Pre-build check: passed (guarding with 3 test file(s), 1 skipped: fail at baseline)\n"
    )


def test_pre_build_test_file_pulse_excludes_passing_guard_test(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    test_file = tmp_path / "tests" / "test_add.py"
    implementation_file = tmp_path / "src" / "add.py"
    guard_file = tmp_path / "tests" / "test_guard.py"
    test_source = "def test_add():\n    assert True\n"
    implementation_source = "VALUE = 1\n"

    test_file.write_text(test_source)
    implementation_file.write_text(implementation_source)
    guard_file.write_text(
        "from src.add import VALUE\ndef test_guard():\n    assert VALUE == 1\n"
    )

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="Add a value",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    pod.pre_build_check(spec)

    assert orchestrator.pulse.call_args_list[-1].args[0] == {
        "src/__init__.py": "",
        "tests/test_add.py": test_source,
        "src/add.py": implementation_source,
    }


def test_pre_build_resolves_failing_guard_before_green_and_reuses_passing_guard(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    test_file = tmp_path / "tests" / "test_add.py"
    implementation_file = tmp_path / "src" / "add.py"
    passing_guard = tmp_path / "tests" / "test_guard_passing.py"
    failing_guard = tmp_path / "tests" / "test_guard_failing.py"

    test_source = "def test_add():\n    assert True\n"
    implementation_source = "VALUE = 1\n"
    passing_guard_source = (
        "from src.add import VALUE\ndef test_guard_passing():\n    assert VALUE == 1\n"
    )
    failing_guard_source = (
        "from src.add import VALUE\ndef test_guard_failing():\n    assert VALUE == 0\n"
    )
    test_file.write_text(test_source)
    implementation_file.write_text(implementation_source)
    passing_guard.write_text(passing_guard_source)
    failing_guard.write_text(failing_guard_source)

    worker = MagicMock()
    worker.generate_implementation.return_value = implementation_source
    orchestrator = MagicMock()

    def pulse(files):
        if "tests/test_guard_failing.py" in files:
            return PhaseResult(passed=False, output="1 failed")
        return PhaseResult(passed=True, output="1 passed")

    orchestrator.pulse.side_effect = pulse
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="Add a value",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.pre_build_check(spec)

    assert result.passed is True
    assert result.output == "guarding with 1 test file(s), 1 skipped: fail at baseline"
    baseline_pulse_count = orchestrator.pulse.call_count

    pod.run_green(spec)

    assert orchestrator.pulse.call_count == baseline_pulse_count + 1
    green_files = orchestrator.pulse.call_args.args[0]
    assert green_files["tests/test_guard_passing.py"] == passing_guard_source
    assert "tests/test_guard_failing.py" not in green_files


def test_pre_build_check_pulses_extra_target_outside_source_root(tmp_path):
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    (tmp_path / "src" / "export.py").write_text("VALUE = 1\n")
    (tmp_path / "scripts" / "boundary.py").write_text("LIMIT = 2\n")
    test_source = (
        "from src.export import VALUE\n"
        "def test_export():\n"
        "    assert VALUE == 1\n"
    )
    test_file = tmp_path / "tests" / "test_export.py"
    test_file.write_text(test_source)

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="Export a value",
        test_file=test_file,
        implementation_file=tmp_path / "src" / "export.py",
        cycle_number=1,
        extra_target_files=[tmp_path / "scripts" / "boundary.py"],
    )

    pod.pre_build_check(spec)

    orchestrator.pulse.assert_called_once_with({
        "src/__init__.py": "",
        "src/export.py": "VALUE = 1\n",
        "scripts/boundary.py": "LIMIT = 2\n",
        "tests/test_export.py": test_source,
    })
