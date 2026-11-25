# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import inspect
import json

from acezero.agents import podman_runner
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.podman_orchestrator import PodmanOrchestrator, PulseResult
from acezero.agents.podman_runner import PodmanRunner
from acezero.agents.tdd_cycle_runner import TDDCycleRunner


def test_issue_141_high_md5_finding_is_formatted_as_security_gate_feedback(tmp_path):
    class FakeRunner:
        def send_pulse(self, files):
            return PulseResult(
                exit_code=0,
                stdout="3 passed",
                stderr="",
                bandit_output=json.dumps(
                    {
                        "results": [
                            {
                                "test_id": "B324",
                                "test_name": "hashlib",
                                "issue_severity": "HIGH",
                                "issue_confidence": "HIGH",
                                "filename": "/workspace/password_fingerprint.py",
                                "line_number": 5,
                                "issue_text": (
                                    "Use of weak MD5 hash for security. "
                                    "Consider usedforsecurity=False"
                                ),
                                "issue_cwe": {"id": 327},
                            },
                            {
                                "test_id": "B101",
                                "test_name": "assert_used",
                                "issue_severity": "LOW",
                                "issue_confidence": "HIGH",
                                "filename": "/workspace/test_password_fingerprint.py",
                                "line_number": 6,
                                "issue_text": "Use of assert detected.",
                                "issue_cwe": {"id": 703},
                            },
                        ]
                    }
                ),
                bandit_high=1,
                bandit_medium=0,
                bandit_low=1,
                h_executed="",
            )

        def is_alive(self):
            return True

        def start(self):
            pass

        def stop(self):
            pass

    orchestrator = PodmanOrchestrator(
        runner=FakeRunner(), work_dir=tmp_path, started=True
    )

    result = orchestrator.pulse({"app.py": "x = 1\n"})

    assert result.passed is False
    assert result.output == "3 passed"
    assert result.error == (
        "Security gate: HIGH=1 MEDIUM=0 LOW=1\n"
        "HIGH findings (each fails the security gate):\n"
        "- password_fingerprint.py:5 B324 Use of weak MD5 hash for security. "
        "Consider usedforsecurity=False (CWE-327)"
    )


def test_issue_141_multiple_high_findings_include_cwe_only_when_present(tmp_path):
    class FakeRunner:
        def send_pulse(self, files):
            return PulseResult(
                exit_code=0,
                stdout="1 passed",
                stderr="",
                bandit_output=json.dumps(
                    {
                        "results": [
                            {
                                "test_id": "B602",
                                "test_name": "subprocess_popen_with_shell_equals_true",
                                "issue_severity": "HIGH",
                                "issue_confidence": "HIGH",
                                "filename": "/workspace/app.py",
                                "line_number": 3,
                                "issue_text": (
                                    "subprocess call with shell=True identified, "
                                    "security issue."
                                ),
                            },
                            {
                                "test_id": "B324",
                                "test_name": "hashlib",
                                "issue_severity": "HIGH",
                                "issue_confidence": "HIGH",
                                "filename": "/workspace/app.py",
                                "line_number": 7,
                                "issue_text": "Use of weak MD5 hash for security.",
                                "issue_cwe": {"id": 327},
                            },
                        ]
                    }
                ),
                bandit_high=2,
                bandit_medium=0,
                bandit_low=0,
                h_executed="",
            )

        def is_alive(self):
            return True

        def start(self):
            pass

        def stop(self):
            pass

    orchestrator = PodmanOrchestrator(
        runner=FakeRunner(), work_dir=tmp_path, started=True
    )

    result = orchestrator.pulse({"app.py": "x = 1\n"})

    assert result.error == (
        "Security gate: HIGH=2 MEDIUM=0 LOW=0\n"
        "HIGH findings (each fails the security gate):\n"
        "- app.py:3 B602 subprocess call with shell=True identified, security issue.\n"
        "- app.py:7 B324 Use of weak MD5 hash for security. (CWE-327)"
    )


def test_issue_141_non_bandit_security_output_is_preserved_verbatim(tmp_path):
    class FakeRunner:
        def send_pulse(self, files):
            return PulseResult(
                exit_code=0,
                stdout="1 passed",
                stderr="",
                bandit_output='[{"messages": []}]',
                bandit_high=1,
                bandit_medium=0,
                bandit_low=0,
                h_executed="",
            )

        def is_alive(self):
            return True

        def start(self):
            pass

        def stop(self):
            pass

    orchestrator = PodmanOrchestrator(
        runner=FakeRunner(), work_dir=tmp_path, started=True
    )

    result = orchestrator.pulse({"app.py": "x = 1\n"})

    assert result.error == 'Security gate: HIGH=1 MEDIUM=0 LOW=0\n[{"messages": []}]'


def test_issue_141_security_scan_gate_retains_all_finding_ids(tmp_path):
    class FakeRunner:
        def send_pulse(self, files):
            return PulseResult(
                exit_code=0,
                stdout="3 passed",
                stderr="",
                bandit_output=json.dumps(
                    {
                        "results": [
                            {
                                "test_id": "B324",
                                "test_name": "hashlib",
                                "issue_severity": "HIGH",
                                "issue_confidence": "HIGH",
                                "filename": "/workspace/password_fingerprint.py",
                                "line_number": 5,
                                "issue_text": (
                                    "Use of weak MD5 hash for security. "
                                    "Consider usedforsecurity=False"
                                ),
                                "issue_cwe": {"id": 327},
                            },
                            {
                                "test_id": "B101",
                                "test_name": "assert_used",
                                "issue_severity": "LOW",
                                "issue_confidence": "HIGH",
                                "filename": "/workspace/test_password_fingerprint.py",
                                "line_number": 6,
                                "issue_text": "Use of assert detected.",
                                "issue_cwe": {"id": 703},
                            },
                        ]
                    }
                ),
                bandit_high=1,
                bandit_medium=0,
                bandit_low=1,
                h_executed="",
            )

        def is_alive(self):
            return True

        def start(self):
            pass

        def stop(self):
            pass

    orchestrator = PodmanOrchestrator(
        runner=FakeRunner(), work_dir=tmp_path, started=True
    )

    orchestrator.pulse({"app.py": "x = 1\n"})

    security_gate = next(
        gate for gate in orchestrator.last_gates if gate["gate"] == "security scan"
    )
    assert security_gate["passed"] is False
    assert [finding["test_id"] for finding in security_gate["findings"]] == [
        "B324",
        "B101",
    ]


def test_issue_141_bandit_command_ignores_nosec_comments():
    assert podman_runner._BANDIT_COMMAND == (
        "python",
        "-m",
        "bandit",
        "-r",
        "/workspace",
        "--format",
        "json",
        "-q",
        "--ignore-nosec",
    )
    assert "*_BANDIT_COMMAND" in inspect.getsource(PodmanRunner.send_pulse)


def test_issue_141_green_retries_security_gate_with_finding_as_feedback(tmp_path):
    sec = (
        "Security gate: HIGH=1 MEDIUM=0 LOW=0\n"
        "HIGH findings (each fails the security gate):\n"
        "- fp.py:5 B324 Use of weak MD5 hash for security. "
        "Consider usedforsecurity=False (CWE-327)"
    )

    class Pod:
        def __init__(self):
            self.green_specs = []
            self.green_results = [
                PhaseResult(passed=False, output="1 passed", error=sec),
                PhaseResult(passed=True, output="1 passed", error=None),
            ]

        def run_red(self, spec):
            return PhaseResult(passed=False, output="test fails: no impl", error=None)

        def run_green(self, spec):
            self.green_specs.append(spec)
            return self.green_results[min(len(self.green_specs) - 1, len(self.green_results) - 1)]

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed", error=None)

        def token_usage(self):
            return []

    pod = Pod()
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=1,
    )

    result = TDDCycleRunner(pod, max_green_attempts=3).run(spec)

    assert result.success is True
    assert result.green_attempts == 2
    assert pod.green_specs[1].error_output == sec
    assert result.attempt_errors == [{"type": "SECURITY_GATE", "message": sec}, None]


def test_issue_141_security_gate_failure_on_every_green_attempt_uses_full_budget(tmp_path):
    from acezero.agents.tdd_cycle_runner import _is_stagnant

    sec = (
        "Security gate: HIGH=1 MEDIUM=0 LOW=0\n"
        "HIGH findings (each fails the security gate):\n"
        "- fp.py:5 B324 Use of weak MD5 hash for security. "
        "Consider usedforsecurity=False (CWE-327)"
    )

    class Pod:
        def __init__(self):
            self.green_specs = []

        def run_red(self, spec):
            return PhaseResult(passed=False, output="test fails: no impl", error=None)

        def run_green(self, spec):
            self.green_specs.append(spec)
            return PhaseResult(passed=False, output="1 passed", error=sec)

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed", error=None)

        def token_usage(self):
            return []

    pod = Pod()
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=1,
    )

    result = TDDCycleRunner(pod, max_green_attempts=3).run(spec)

    assert result.success is False
    assert result.green_attempts == 3
    assert len(pod.green_specs) == 3
    assert pod.green_specs[1].error_output == sec
    assert pod.green_specs[2].error_output == sec
    assert result.error == sec
    assert _is_stagnant(3, 3, result.green_result) is True


def test_issue_141_abort_classification_excludes_security_gate_errors():
    from acezero.agents.tdd_cycle_runner import _is_abort

    sec = (
        "Security gate: HIGH=1 MEDIUM=0 LOW=0\n"
        "HIGH findings (each fails the security gate):\n"
        "- fp.py:5 B324 Use of weak MD5 hash for security. "
        "Consider usedforsecurity=False (CWE-327)"
    )

    assert _is_abort(PhaseResult(passed=False, output="1 passed", error=sec)) is False
    for error in [
        "ForbiddenImport: os",
        "SecurityBreach: hash mismatch",
        "Error: can only create exec sessions on running containers",
        "Error: no such container abc",
        "vitest timed out after 30s",
    ]:
        assert _is_abort(PhaseResult(passed=False, output="", error=error)) is True
    assert (
        _is_abort(PhaseResult(passed=False, output="AssertionError", error=None))
        is False
    )


def test_issue_141_security_gate_attempt_error_truncates_long_message():
    from acezero.agents.tdd_cycle_runner import attempt_error

    long = "Security gate: HIGH=1 MEDIUM=0 LOW=0\n" + "x" * 600
    assert attempt_error(
        PhaseResult(passed=False, output="1 passed", error=long)
    ) == {"type": "SECURITY_GATE", "message": long[:500]}


def test_issue_141_red_security_gate_failure_aborts_without_green(tmp_path):
    sec = (
        "Security gate: HIGH=1 MEDIUM=0 LOW=0\n"
        "HIGH findings (each fails the security gate):\n"
        "- fp.py:5 B324 Use of weak MD5 hash for security. "
        "Consider usedforsecurity=False (CWE-327)"
    )

    class Pod:
        def __init__(self):
            self.red_calls = 0
            self.green_specs = []

        def run_red(self, spec):
            self.red_calls += 1
            return PhaseResult(passed=False, output="1 failed", error=sec)

        def run_green(self, spec):
            self.green_specs.append(spec)
            return PhaseResult(passed=True, output="1 passed", error=None)

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed", error=None)

        def token_usage(self):
            return []

    pod = Pod()
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=1,
    )

    result = TDDCycleRunner(pod, max_red_attempts=3).run(spec)

    assert pod.red_calls == 1
    assert pod.green_specs == []
    assert result.success is False
    assert result.error == "RED aborted: " + sec
