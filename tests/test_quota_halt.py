# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#84: a provider quota/session-limit error halts the whole run.

Before this, ClaudeCliClient retried "You've hit your session limit" four
times per call and then raised a plain RuntimeError, which the pods, the
planner's per-scenario skip and the LEARN pass all swallowed -- so `ace tdd`
cycled through every remaining scenario making zero successful LLM calls.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.utils.claude_cli_client import _MAX_ATTEMPTS, ClaudeCliClient
from acezero.utils.llm_client import LLMQuotaExhaustedError as ReExported
from acezero.utils.llm_errors import LLMQuotaExhaustedError

SESSION_LIMIT = "You've hit your session limit · resets 3am (Europe/London)"


def _proc(returncode=0, stdout="ok", stderr=""):
    proc = MagicMock()
    proc.returncode = returncode
    proc.stdout = stdout
    proc.stderr = stderr
    return proc


class TestErrorType:
    def test_llm_client_reexports_the_same_class(self):
        assert ReExported is LLMQuotaExhaustedError

    def test_passes_through_except_exception(self):
        with pytest.raises(LLMQuotaExhaustedError):
            try:
                raise LLMQuotaExhaustedError("limit")
            except Exception:  # noqa: BLE001 -- the best-effort handler shape it must escape
                pytest.fail("quota error was swallowed by `except Exception`")


class TestClaudeCliClassification:
    def test_session_limit_halts_immediately_without_retrying(self):
        with patch("subprocess.run", return_value=_proc(1, stdout=SESSION_LIMIT)) as run, \
                patch("acezero.utils.claude_cli_client.time.sleep") as sleep:
            with pytest.raises(LLMQuotaExhaustedError, match="session limit"):
                ClaudeCliClient().generate("p")
        assert run.call_count == 1
        sleep.assert_not_called()

    def test_session_limit_on_stderr_is_also_detected(self):
        with patch("subprocess.run", return_value=_proc(1, stdout="", stderr=SESSION_LIMIT)), \
                patch("acezero.utils.claude_cli_client.time.sleep"):
            with pytest.raises(LLMQuotaExhaustedError):
                ClaudeCliClient().generate("p")

    def test_rate_limit_that_clears_is_retried_and_succeeds(self):
        with patch("subprocess.run") as run, patch("acezero.utils.claude_cli_client.time.sleep"):
            run.side_effect = [_proc(1, stdout="API Error: 429 Too Many Requests"), _proc(0, stdout="done")]
            assert ClaudeCliClient().generate("p")["content"] == "done"
        assert run.call_count == 2

    def test_rate_limit_outlasting_every_retry_halts(self):
        with patch("subprocess.run", return_value=_proc(1, stdout="API Error: 429 Too Many Requests")) as run, \
                patch("acezero.utils.claude_cli_client.time.sleep"):
            with pytest.raises(LLMQuotaExhaustedError, match="rate-limited"):
                ClaudeCliClient().generate("p")
        assert run.call_count == _MAX_ATTEMPTS

    def test_bare_exit_1_stays_a_transient_runtime_error(self):
        """#38's empty-output failure under load is not a quota signal."""
        with patch("subprocess.run", return_value=_proc(1, stdout="", stderr="")), \
                patch("acezero.utils.claude_cli_client.time.sleep"):
            with pytest.raises(RuntimeError) as excinfo:
                ClaudeCliClient().generate("p")
        assert not isinstance(excinfo.value, LLMQuotaExhaustedError)

    def test_429_inside_a_longer_number_is_not_a_rate_limit(self):
        with patch("subprocess.run", return_value=_proc(1, stdout="failed at offset 14290")), \
                patch("acezero.utils.claude_cli_client.time.sleep"):
            with pytest.raises(RuntimeError) as excinfo:
                ClaudeCliClient().generate("p")
        assert not isinstance(excinfo.value, LLMQuotaExhaustedError)


class _Increment:
    def __init__(self, tmp_path: Path, name: str):
        self.test_name = name
        self.description = name
        self.test_file = tmp_path / "test_m.py"
        self.implementation_file = tmp_path / "m.py"
        self.dependencies = []
        self.scenario_context = None


class _Planner:
    """Scenario-mode planner; raises the quota error on `fail_on` (the
    observed failure: planner calls hit the limit and each scenario was
    logged as a 'parse error' and skipped)."""

    def __init__(self, tmp_path: Path, fail_on: int | None = None):
        self._tmp = tmp_path
        self._fail_on = fail_on
        self.calls = 0

    def next_increment_for_scenario(self, *, cycle_number, **_kwargs):
        self.calls += 1
        if cycle_number == self._fail_on:
            raise LLMQuotaExhaustedError(SESSION_LIMIT)
        return _Increment(self._tmp, f"test_{cycle_number}")

    def record_test_written(self, **_kwargs):
        pass


class _Pod:
    def __init__(self, green_fails_on: int | None = None):
        self._green_fails_on = green_fails_on
        self.red_calls = 0

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self.red_calls += 1
        return PhaseResult(passed=False, output="fails as expected")

    def run_green(self, spec: PodSpec, **_kwargs) -> PhaseResult:
        if spec.cycle_number == self._green_fails_on:
            raise LLMQuotaExhaustedError(SESSION_LIMIT)
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self) -> list[TokenUsage]:
        return []


SCENARIOS = [{"name": f"s{i}"} for i in range(1, 5)]


class TestRunHalts:
    def test_planner_quota_error_stops_every_later_scenario(self, tmp_path):
        planner, pod = _Planner(tmp_path, fail_on=2), _Pod()
        runner = IterativeTDDRunner(pod, planner)
        with pytest.raises(LLMQuotaExhaustedError):
            runner.run("req", gherkin_scenarios=SCENARIOS)
        assert planner.calls == 2
        assert pod.red_calls == 1

    def test_pod_quota_error_stops_the_run_and_skips_learn(self, tmp_path):
        reflector, curator = MagicMock(), MagicMock()
        planner, pod = _Planner(tmp_path), _Pod(green_fails_on=2)
        runner = IterativeTDDRunner(pod, planner, reflector=reflector, curator=curator)
        with pytest.raises(LLMQuotaExhaustedError):
            runner.run("req", gherkin_scenarios=SCENARIOS)
        assert planner.calls == 2
        # Cycle 1 completed normally; cycle 2's LEARN never ran on the error.
        assert all(
            SESSION_LIMIT not in str(call) for call in reflector.reflect.call_args_list
        )


class TestCliExit:
    def test_main_prints_halted_and_exits_with_quota_code(self, capsys):
        from acezero.cli import main as cli_main

        def boom(_args):
            raise LLMQuotaExhaustedError(SESSION_LIMIT)

        with patch.object(cli_main, "cmd_tdd", boom), \
                patch("sys.argv", ["ace", "tdd", "--project", "."]):
            with pytest.raises(SystemExit) as excinfo:
                cli_main.main()
        assert excinfo.value.code == cli_main.EXIT_QUOTA_EXHAUSTED
        err = capsys.readouterr().err
        assert "HALTED" in err
        assert "session limit" in err
