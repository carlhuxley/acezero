# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import json
from pathlib import Path

import pytest

from acezero.agents.podman_orchestrator import (
    PodmanOrchestrator,
    PulseResult,
    SecurityBreachError,
    canonical_hash,
)
from acezero.agents.podman_runner import PodmanRunner


def test_describe_runner_configuration_workdir_and_subclass_identity():
    runner = PodmanRunner(
        container_name="harness_test1",
        memory="512m",
        writable_workdir=True,
    )
    assert runner.describe() == {
        "runner": "PodmanRunner",
        "image": "localhost/ace-harness:latest",
        "container": "harness_test1",
        "network": "none",
        "workspace": "/workspace (read-only)",
        "workdir": "/tmp",
        "cpus": "0.5",
        "memory": "512m",
        "pids_limit": "100",
        "test_timeout": 10,
    }
    assert PodmanRunner(container_name="c2").describe()["workdir"] == "/workspace"

    class MyRunner(PodmanRunner):
        pass

    assert MyRunner().describe()["runner"] == "MyRunner"


def test_describe_tracks_retry_restart_without_mutating_prior_snapshot():
    class RunnerDouble:
        def __init__(self):
            self.start_calls = 0
            self.send_pulse_calls = 0

        def describe(self):
            return {"runner": "Double", "image": "img"}

        def start(self):
            self.start_calls += 1

        def send_pulse(self, files):
            self.send_pulse_calls += 1
            if self.send_pulse_calls == 1:
                raise RuntimeError("container gone")
            return PulseResult(exit_code=0, stdout="1 passed", stderr="")

        def is_alive(self):
            return True

        def stop(self):
            pass

    double = RunnerDouble()
    orchestrator = PodmanOrchestrator(runner=double, started=False)

    earlier_description = orchestrator.describe()
    assert earlier_description == {
        "runner": "Double",
        "image": "img",
        "started": False,
        "restarts": 0,
    }

    result = orchestrator.pulse({"test_a.py": "def test_a():\n    pass\n"})

    assert result.passed is True
    assert double.start_calls == 2
    assert orchestrator.describe() == {
        "runner": "Double",
        "image": "img",
        "started": True,
        "restarts": 1,
    }
    assert earlier_description == {
        "runner": "Double",
        "image": "img",
        "started": False,
        "restarts": 0,
    }


def test_describe_without_runner_describe_preserves_state_after_failed_pulse():
    class RunnerDouble:
        def __init__(self):
            self.start_calls = 0
            self.pulse_calls = []

        def start(self):
            self.start_calls += 1

        def send_pulse(self, files):
            self.pulse_calls.append(files)
            return PulseResult(exit_code=1, stdout="1 failed", stderr="")

        def is_alive(self):
            return True

        def stop(self):
            pass

    double = RunnerDouble()
    orchestrator = PodmanOrchestrator(runner=double, started=True)

    assert orchestrator.describe() == {
        "runner": "RunnerDouble",
        "started": True,
        "restarts": 0,
    }

    files = {"test_a.py": "x"}
    result = orchestrator.pulse(files)

    assert result.passed is False
    assert len(double.pulse_calls) == 1
    assert double.pulse_calls[0] == files
    assert double.start_calls == 0
    assert orchestrator.describe()["restarts"] == 0


def test_pulse_records_three_gates_for_failed_tests_and_clean_security_scan():
    class RunnerDouble:
        def start(self):
            pass

        def send_pulse(self, files):
            return PulseResult(
                exit_code=1,
                stdout="test_a.py::test_a FAILED\n\n=== 1 failed in 0.1s ===\n\n",
                stderr="E boom",
                bandit_high=0,
                bandit_medium=2,
                bandit_low=1,
            )

        def is_alive(self):
            return True

        def stop(self):
            pass

    orchestrator = PodmanOrchestrator(runner=RunnerDouble(), started=True)

    assert orchestrator.last_gates == []
    orchestrator.pulse({"test_a.py": "x"})
    assert orchestrator.last_gates == [
        {
            "gate": "tests",
            "passed": False,
            "detail": "=== 1 failed in 0.1s ===",
            "exit_code": 1,
        },
        {
            "gate": "security scan",
            "passed": True,
            "detail": "HIGH=0 MEDIUM=2 LOW=1",
            "findings": [],
        },
        {"gate": "hash check", "passed": None, "detail": "not reported"},
    ]


def test_security_gate_normalizes_bandit_findings_and_ignores_invalid_json():
    class RunnerDouble:
        def __init__(self, bandit_output):
            self.bandit_output = bandit_output

        def start(self):
            pass

        def send_pulse(self, files):
            return PulseResult(
                exit_code=0,
                stdout="1 passed",
                stderr="",
                bandit_high=1,
                bandit_low=1,
                bandit_output=self.bandit_output,
            )

        def is_alive(self):
            return True

        def stop(self):
            pass

    bandit_output = json.dumps(
        {
            "results": [
                {
                    "test_id": "B324",
                    "test_name": "hashlib",
                    "issue_severity": "HIGH",
                    "issue_confidence": "HIGH",
                    "filename": "/workspace/auth.py",
                    "line_number": 4,
                    "issue_text": "Use of weak MD5 hash for security.",
                    "issue_cwe": {
                        "id": 327,
                        "link": "https://cwe.mitre.org/data/definitions/327.html",
                    },
                },
                {
                    "test_id": "B101",
                    "test_name": "assert_used",
                    "issue_severity": "LOW",
                    "issue_confidence": "HIGH",
                    "filename": "/workspace/test_auth.py",
                    "line_number": 9,
                    "issue_text": "Use of assert detected.",
                },
            ],
            "metrics": {},
        }
    )
    double = RunnerDouble(bandit_output)
    orchestrator = PodmanOrchestrator(runner=double, started=True)

    orchestrator.pulse({"auth.py": "x", "test_auth.py": "y"})

    assert orchestrator.last_gates[1]["passed"] is False
    assert orchestrator.last_gates[1]["findings"] == [
        {
            "test_id": "B324",
            "test_name": "hashlib",
            "severity": "HIGH",
            "confidence": "HIGH",
            "file": "auth.py",
            "line": 4,
            "text": "Use of weak MD5 hash for security.",
            "cwe": 327,
        },
        {
            "test_id": "B101",
            "test_name": "assert_used",
            "severity": "LOW",
            "confidence": "HIGH",
            "file": "test_auth.py",
            "line": 9,
            "text": "Use of assert detected.",
            "cwe": None,
        },
    ]

    for invalid_output in ("", "not json"):
        double.bandit_output = invalid_output
        orchestrator.pulse({"auth.py": "x", "test_auth.py": "y"})
        assert orchestrator.last_gates[1]["findings"] == []


def test_security_and_hash_gate_failures_and_retry_exception():
    class RunnerDouble:
        def __init__(self, result=None, raises=False):
            self.result = result
            self.raises = raises

        def start(self):
            pass

        def send_pulse(self, files):
            if self.raises:
                raise RuntimeError("container gone")
            return self.result

        def is_alive(self):
            return True

        def stop(self):
            pass

    files = {"test_a.py": "x"}
    runner = RunnerDouble(
        PulseResult(
            exit_code=0,
            stdout="1 passed",
            stderr="",
            bandit_high=1,
            h_executed=canonical_hash(files),
        )
    )
    orchestrator = PodmanOrchestrator(runner=runner, started=True)

    result = orchestrator.pulse(files)

    assert result.passed is False
    assert result.error.startswith("Security gate: HIGH=1")
    assert orchestrator.last_gates[1] == {
        "gate": "security scan",
        "passed": False,
        "detail": "HIGH=1 MEDIUM=0 LOW=0",
        "findings": [],
    }
    assert orchestrator.last_gates[2] == {
        "gate": "hash check",
        "passed": True,
        "detail": "ran the code sent",
    }

    runner.result = PulseResult(
        exit_code=0,
        stdout="1 passed",
        stderr="",
        bandit_high=0,
        h_executed="0" * 64,
    )
    with pytest.raises(SecurityBreachError):
        orchestrator.pulse(files)
    assert orchestrator.last_gates[0]["passed"] is True
    assert orchestrator.last_gates[2] == {
        "gate": "hash check",
        "passed": False,
        "detail": "ran different code than was sent",
    }

    failing_orchestrator = PodmanOrchestrator(
        runner=RunnerDouble(raises=True), started=True
    )
    with pytest.raises(RuntimeError):
        failing_orchestrator.pulse(files)
    assert failing_orchestrator.last_gates == []


def test_podman_orchestrator_functions_obey_complexity_and_span_limits():
    complexity_nodes = (
        ast.If,
        ast.For,
        ast.While,
        ast.IfExp,
        ast.BoolOp,
        ast.ExceptHandler,
        ast.comprehension,
    )

    def violating_functions(source):
        tree = ast.parse(source)
        violations = []
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef):
                continue

            class ComplexityCounter(ast.NodeVisitor):
                def __init__(self, root):
                    self.root = root
                    self.count = 0

                def generic_visit(self, node):
                    if node is not self.root and isinstance(
                        node, (ast.FunctionDef, ast.AsyncFunctionDef)
                    ):
                        return
                    if isinstance(node, complexity_nodes):
                        self.count += 1
                    super().generic_visit(node)

            counter = ComplexityCounter(function)
            counter.visit(function)
            span = function.end_lineno - function.lineno + 1
            if counter.count > 6 or span > 30:
                violations.append(function.name)
        return violations

    sample = """\
def sample_seven_ifs(value):
    if value == 0: pass
    if value == 1: pass
    if value == 2: pass
    if value == 3: pass
    if value == 4: pass
    if value == 5: pass
    if value == 6: pass
"""
    assert "sample_seven_ifs" in violating_functions(sample)

    source = Path("acezero/agents/podman_orchestrator.py").read_text()
    violations = violating_functions(source)
    assert not violations, f"Functions exceed complexity or span limits: {violations}"
