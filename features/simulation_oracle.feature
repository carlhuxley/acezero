# Security review before release: SimulationOracle ran generated controller
# code in a bare host subprocess, with no security gate, unless the caller
# passed a runner. Podman becomes the default; the host path is an opt-in.
#   ace tdd --feature features/simulation_oracle.feature
#     --impl acezero/agents/simulation_oracle.py
#     --test tests/test_simulation_oracle_sandbox.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-11-30 at an earlier commit): SimulationOracle.__init__(self,
# scenario, timeout_s: float = 30.0, trace_stride: int = 5, runner=None)
# keeps self._runner = runner and self._runner_started = False. run(
# controller_code, invariants) builds a payload and calls
# self._run_in_container when self._runner is not None, else
# self._run_in_subprocess, which writes controller.py to a temporary
# directory and runs [sys.executable, "-m",
# "acezero.agents.simulation_runner", path] on the host with
# subprocess.run; that path has no bandit gate. _run_in_container starts
# the runner on first use, calls runner.run_simulation_pulse(
# controller_code, payload) and raises SimulationEnvironmentError starting
# with SECURITY_GATE_PREFIX when bandit_high > 0. close() stops a started
# runner. SimulationPodmanRunner(container_name=None, cpus="1.0",
# memory="512m", sim_timeout=30.0) lives in
# acezero/agents/simulation_podman_runner.py; its __init__ runs no command.
# SimulationPod.__init__ uses `oracle or SimulationOracle(scenario)`, so it
# gets whatever the oracle's default is.
#
# acezero/agents/simulation_oracle.py:
#   [R1] It imports the runner at module level:
#        `from acezero.agents.simulation_podman_runner import
#        SimulationPodmanRunner`, so a test can patch
#        acezero.agents.simulation_oracle.SimulationPodmanRunner.
#   [R2] __init__ gains a keyword-only parameter after runner:
#        `*, host_subprocess: bool = False`. With runner None and
#        host_subprocess False, __init__ sets self._runner =
#        SimulationPodmanRunner(sim_timeout=timeout_s). Constructing it
#        runs no command; the runner is still started on first run().
#   [R3] With host_subprocess=True and runner None, run() uses today's
#        host subprocess path unchanged, and no SimulationPodmanRunner is
#        constructed. The class docstring says this path is unsandboxed and
#        for tests and development only.
#   [R4] Passing a runner and host_subprocess=True raises ValueError whose
#        message contains "runner" and "host_subprocess".
#   [R5] Unchanged: a runner passed in is used as given; the payload,
#        telemetry parsing, the security gate, the restart-once retry and
#        close() behave as today.
#   [R6] The module and class docstrings say Podman is the default and the
#        host subprocess is an opt-in; the text "bare host subprocess by
#        default" and "still the default" no longer appear in the file.
#
# Hand fixes expected after the build: the existing tests that run PyBullet
# on the host (tests/test_simulation_oracle.py and the `bare` oracle in
# tests/test_simulation_podman_runner.py) pass host_subprocess=True.
#
# Not in scope: a CLI command for simulation builds; SimulationPod
# itself; the runner's own behaviour.
#
# Testing strategy: tests/test_simulation_oracle_sandbox.py patches
# acezero.agents.simulation_oracle.SimulationPodmanRunner with a
# unittest.mock.MagicMock class, and acezero.agents.simulation_oracle.
# subprocess.run with a MagicMock, so no podman or PyBullet runs. The
# mocked runner instance's run_simulation_pulse returns
# acezero.agents.podman_orchestrator.PulseResult(exit_code=0, stdout=
# '{"success": true, "steps_taken": 1, "violated": false,
# "violated_metric": null, "stalled": false, "phase": "converged",
# "failure_reason": null}', stderr=""). The mocked subprocess.run returns
# an object with returncode 0 and that same stdout. Scenarios use
# PegInHoleScenario from
# acezero.agents.simulation_scenarios.peg_in_hole. Tests that expect an
# exception use pytest.raises, with "import pytest" at the top of the
# test file.

Feature: The simulation oracle runs generated controllers in the sandbox by default
  As a user building a controller with the simulation pod
  I want generated controller code to run inside Podman unless I opt out
  So that untrusted code never runs on my machine by accident

  @rule-R1 @rule-R2
  Scenario: With no runner, the oracle runs the controller in Podman
    Given SimulationPodmanRunner in acezero.agents.simulation_oracle is patched with a mock class
    When oracle = SimulationOracle(PegInHoleScenario(), timeout_s=45)
    Then the mock class was called once with sim_timeout=45
    And the mock instance's start was not called
    When oracle.run("controller code", []) is called
    Then it returns telemetry with success True
    And the mock instance's start was called once and run_simulation_pulse was called once with "controller code" as its first argument
    And the patched subprocess.run was not called

  @rule-R3
  Scenario: The host subprocess runs only when asked for
    Given SimulationPodmanRunner in acezero.agents.simulation_oracle is patched with a mock class
    When oracle = SimulationOracle(PegInHoleScenario(), host_subprocess=True)
    Then the mock class was not called
    When oracle.run("controller code", []) is called
    Then it returns telemetry with success True
    And the patched subprocess.run was called once, with a command list whose first three items are sys.executable, "-m" and "acezero.agents.simulation_runner"

  @rule-R4
  Scenario: A runner and the host opt-in together are refused
    Given a runner object made with unittest.mock.MagicMock()
    Then SimulationOracle(PegInHoleScenario(), runner=runner, host_subprocess=True) raises ValueError
    And the message contains "runner" and "host_subprocess"

  @rule-R5
  Scenario: A runner passed in is used as given
    Given SimulationPodmanRunner in acezero.agents.simulation_oracle is patched with a mock class
    And a separate runner object made with unittest.mock.MagicMock(), whose run_simulation_pulse returns the successful PulseResult
    When oracle = SimulationOracle(PegInHoleScenario(), runner=runner) and oracle.run("controller code", []) is called
    Then the patched mock class was not called
    And runner.start was called once and runner.run_simulation_pulse was called once
    And oracle.close() calls runner.stop once

  @rule-R6
  Scenario: The docstrings name Podman as the default
    Given the text of acezero/agents/simulation_oracle.py
    Then it does not contain "bare host subprocess by default"
    And it does not contain "still the default"
    And the SimulationOracle class docstring contains "host_subprocess"
