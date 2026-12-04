# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_default_oracle_lazily_uses_podman_runner_without_host_subprocess():
    from unittest.mock import MagicMock, patch

    from acezero.agents.podman_orchestrator import PulseResult
    from acezero.agents.simulation_oracle import SimulationOracle
    from acezero.agents.simulation_scenarios.peg_in_hole import PegInHoleScenario

    stdout = (
        '{"success": true, "steps_taken": 1, "violated": false, '
        '"violated_metric": null, "stalled": false, "phase": "converged", '
        '"failure_reason": null}'
    )
    with (
        patch(
            "acezero.agents.simulation_oracle.SimulationPodmanRunner",
            create=True,
        ) as runner_class,
        patch("acezero.agents.simulation_oracle.subprocess.run") as subprocess_run,
    ):
        runner = runner_class.return_value
        runner.run_simulation_pulse.return_value = PulseResult(
            exit_code=0, stdout=stdout, stderr=""
        )
        subprocess_run.return_value = MagicMock(returncode=0, stdout=stdout)

        oracle = SimulationOracle(PegInHoleScenario(), timeout_s=45)
        runner.start.assert_not_called()

        telemetry = oracle.run("controller code", [])

        assert telemetry.success is True
        runner_class.assert_called_once_with(sim_timeout=45)
        runner.start.assert_called_once()
        runner.run_simulation_pulse.assert_called_once()
        assert runner.run_simulation_pulse.call_args.args[0] == "controller code"
        subprocess_run.assert_not_called()


def test_host_subprocess_opt_in_uses_subprocess_without_constructing_runner():
    from unittest.mock import MagicMock, patch

    from acezero.agents import simulation_oracle as oracle_module
    from acezero.agents.simulation_oracle import SimulationOracle
    from acezero.agents.simulation_scenarios.peg_in_hole import PegInHoleScenario

    stdout = (
        '{"success": true, "steps_taken": 1, "violated": false, '
        '"violated_metric": null, "stalled": false, "phase": "converged", '
        '"failure_reason": null}'
    )
    with (
        patch(
            "acezero.agents.simulation_oracle.SimulationPodmanRunner",
            create=True,
        ) as runner_class,
        patch("acezero.agents.simulation_oracle.subprocess.run") as subprocess_run,
    ):
        subprocess_run.return_value = MagicMock(returncode=0, stdout=stdout)

        oracle = SimulationOracle(PegInHoleScenario(), host_subprocess=True)
        telemetry = oracle.run("controller code", [])

        assert telemetry.success is True
        runner_class.assert_not_called()
        subprocess_run.assert_called_once()
        command = subprocess_run.call_args.args[0]
        assert command[:3] == [
            oracle_module.sys.executable,
            "-m",
            "acezero.agents.simulation_runner",
        ]


def test_runner_cannot_be_combined_with_host_subprocess_opt_in():
    from unittest.mock import MagicMock

    import pytest

    from acezero.agents.simulation_oracle import SimulationOracle
    from acezero.agents.simulation_scenarios.peg_in_hole import PegInHoleScenario

    with pytest.raises(ValueError) as exc_info:
        SimulationOracle(
            PegInHoleScenario(),
            runner=MagicMock(),
            host_subprocess=True,
        )

    assert "runner" in str(exc_info.value)
    assert "host_subprocess" in str(exc_info.value)


def test_supplied_runner_is_used_and_stopped_without_constructing_podman_runner():
    from unittest.mock import MagicMock, patch

    from acezero.agents.podman_orchestrator import PulseResult
    from acezero.agents.simulation_oracle import SimulationOracle
    from acezero.agents.simulation_scenarios.peg_in_hole import PegInHoleScenario

    stdout = (
        '{"success": true, "steps_taken": 1, "violated": false, '
        '"violated_metric": null, "stalled": false, "phase": "converged", '
        '"failure_reason": null}'
    )
    runner = MagicMock()
    runner.run_simulation_pulse.return_value = PulseResult(
        exit_code=0, stdout=stdout, stderr=""
    )

    with patch(
        "acezero.agents.simulation_oracle.SimulationPodmanRunner"
    ) as runner_class:
        oracle = SimulationOracle(PegInHoleScenario(), runner=runner)
        telemetry = oracle.run("controller code", [])
        oracle.close()

    assert telemetry.success is True
    runner_class.assert_not_called()
    runner.start.assert_called_once()
    runner.run_simulation_pulse.assert_called_once()
    assert runner.run_simulation_pulse.call_args.args[0] == "controller code"
    runner.stop.assert_called_once()


def test_simulation_oracle_docstrings_describe_host_subprocess_as_opt_in():
    import ast
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "acezero/agents/simulation_oracle.py").read_text()

    assert "bare host subprocess by default" not in source
    assert "still the default" not in source

    module = ast.parse(source)
    oracle_class = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "SimulationOracle"
    )
    assert "host_subprocess" in (ast.get_docstring(oracle_class) or "")
