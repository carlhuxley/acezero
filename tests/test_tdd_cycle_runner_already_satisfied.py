# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner


def test_red_passed_against_existing_code_returns_already_satisfied_cycle(tmp_path):
    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_green.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []

    spec = PodSpec(
        feature_requirement="The existing code already satisfies the scenario",
        test_file=tmp_path / "test_already_satisfied.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=1,
    )

    result = TDDCycleRunner(pod).run(spec)

    assert result.success is True
    assert result.already_satisfied is True
    assert result.green_attempts == 0
    assert result.refactor_result is None
    assert result.error is None
    assert result.green_result == PhaseResult(
        passed=True,
        output="Skipped GREEN/REFACTOR: the RED test passed against the existing code",
    )


def test_red_pass_skips_green_and_refactor_calls(tmp_path):
    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_green.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []

    spec = PodSpec(
        feature_requirement="The existing code already satisfies the scenario",
        test_file=tmp_path / "test_already_satisfied.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=1,
    )

    TDDCycleRunner(pod).run(spec)

    pod.run_green.assert_not_called()
    pod.run_refactor.assert_not_called()


def test_already_satisfied_cycle_logs_warning_to_check_scenario_assertion(
    tmp_path, caplog
):
    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []

    spec = PodSpec(
        feature_requirement="The existing code already satisfies the scenario",
        test_file=tmp_path / "test_already_satisfied.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=4,
    )

    with caplog.at_level("WARNING"):
        TDDCycleRunner(pod).run(spec)

    assert "cycle 4 already satisfied" in caplog.text
    assert "check the test asserts the scenario" in caplog.text


def test_cycle_completed_audit_payload_marks_already_satisfied(tmp_path):
    from acezero.audit.schemas import AuditEventType

    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_green.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []
    audit_client = MagicMock()

    spec = PodSpec(
        feature_requirement="The existing code already satisfies the scenario",
        test_file=tmp_path / "test_already_satisfied.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=1,
    )

    TDDCycleRunner(pod, audit_client=audit_client).run(spec)

    completed_payloads = []
    for call in audit_client.emit_simple.call_args_list:
        values = (*call.args, *call.kwargs.values())
        if AuditEventType.CYCLE_COMPLETED in values:
            completed_payloads.extend(
                value
                for value in values
                if isinstance(value, dict) and "success" in value
            )

    assert len(completed_payloads) == 1
    assert completed_payloads[0]["success"] is True
    assert completed_payloads[0]["already_satisfied"] is True


def test_already_satisfied_cycle_does_not_call_learning_collaborators(tmp_path):
    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_green.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []
    reflector = MagicMock()
    curator = MagicMock()

    spec = PodSpec(
        feature_requirement="The existing code already satisfies the scenario",
        test_file=tmp_path / "test_already_satisfied.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=1,
    )

    TDDCycleRunner(pod, reflector=reflector, curator=curator).run(spec)

    reflector.reflect.assert_not_called()
    curator.curate.assert_not_called()


def test_truthy_non_bool_red_result_runs_green_without_marking_satisfied(tmp_path):
    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=1, output="1 passed")
    pod.run_green.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []

    spec = PodSpec(
        feature_requirement="A truthy non-bool RED result must not mark the cycle already satisfied",
        test_file=tmp_path / "test_truthy_non_bool_red.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=1,
    )

    result = TDDCycleRunner(pod).run(spec)

    pod.run_green.assert_called_once()
    assert result.already_satisfied is False

def _spec(tmp_path, cycle=1):
    return PodSpec(
        feature_requirement="The existing code already satisfies the scenario",
        test_file=tmp_path / "test_already_satisfied.py",
        implementation_file=tmp_path / "implementation.py",
        cycle_number=cycle,
    )


def _cycle_completed_payload(audit_client):
    from acezero.audit.schemas import AuditEventType

    payloads = [
        call.kwargs["payload"]
        for call in audit_client.emit_simple.call_args_list
        if call.kwargs.get("event_type") == AuditEventType.CYCLE_COMPLETED
    ]
    assert len(payloads) == 1
    return payloads[0]


def test_the_red_test_is_kept(tmp_path):
    spec = _spec(tmp_path)
    pod = MagicMock()
    pod.token_usage.return_value = []

    def run_red(s):
        s.test_file.write_text("def test_x(): assert True\n")
        return PhaseResult(passed=True, output="1 passed")

    pod.run_red.side_effect = run_red

    TDDCycleRunner(pod).run(spec)

    assert spec.test_file.read_text() == "def test_x(): assert True\n"


def test_a_normal_cycle_records_already_satisfied_false(tmp_path):
    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=False, output="1 failed")
    pod.run_green.return_value = PhaseResult(passed=True, output="1 passed")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="1 passed")
    pod.token_usage.return_value = []
    audit_client = MagicMock()

    result = TDDCycleRunner(pod, audit_client=audit_client).run(_spec(tmp_path))

    assert result.already_satisfied is False
    pod.run_green.assert_called_once()
    assert _cycle_completed_payload(audit_client)["already_satisfied"] is False
