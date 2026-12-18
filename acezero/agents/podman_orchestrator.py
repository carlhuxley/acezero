# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
PodmanOrchestrator — stateless sidecar execution layer for the Clean Room harness.

Sends code to an isolated ContainerRunner, returns a PhaseResult.
Production runner is PodmanRunner (requires podman); SubprocessRunner is the
test double for environments without a container runtime.

pulse() accepts either a string (single-file backward compat) or a
dict[str, str] mapping filename → content for multi-file workspaces.
"""
import hashlib
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from acezero.agents.language_pod import PhaseResult


class SecurityBreachError(Exception):
    """Raised when H_proposed ≠ H_executed — the container ran different code than was sent."""


@dataclass
class PulseResult:
    """Raw response from the container runner, including bandit analysis."""
    exit_code: int
    stdout: str
    stderr: str
    bandit_output: str = ""
    bandit_high: int = 0
    bandit_medium: int = 0
    bandit_low: int = 0
    bandit_clean: bool = True
    h_executed: str = ""
    # Deterministic reformatting of submitted files by the toolchain's own
    # formatter (gofmt for Go), captured without needing write access to the
    # (read-only) workspace. None for runners that don't auto-format.
    formatted_files: dict[str, str] | None = None


def canonical_hash(files: dict[str, str]) -> str:
    """Deterministic SHA-256 over a workspace: sorted(filename + content) pairs."""
    manifest = "".join(f"{k}\n{v}" for k, v in sorted(files.items()))
    return hashlib.sha256(manifest.encode()).hexdigest()


@runtime_checkable
class ContainerRunner(Protocol):
    def send_pulse(self, files: dict[str, str]) -> PulseResult: ...
    def is_alive(self) -> bool: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...


class PodmanOrchestrator:
    def __init__(
        self,
        runner: ContainerRunner,
        work_dir: Path | None = None,
        started: bool = False,
    ) -> None:
        self._runner = runner
        self._work_dir = work_dir or Path(tempfile.mkdtemp(prefix="harness_pulse_"))
        self._work_dir.mkdir(parents=True, exist_ok=True)
        self._started = started
        self._restarts = 0
        self.last_gates: list[dict] = []

    def describe(self) -> dict[str, object]:
        """Return a fresh description of the runner and orchestrator state."""
        runner_describe = getattr(self._runner, "describe", None)
        description = (
            dict(runner_describe())
            if callable(runner_describe)
            else {"runner": type(self._runner).__name__}
        )
        description["started"] = self._started
        description["restarts"] = self._restarts
        return description

    def pulse(self, files: "dict[str, str] | str") -> PhaseResult:
        self.last_gates = []
        if isinstance(files, str):
            files = {"test_pulse.py": files}
        if not self._started:
            self.start()
        h_proposed = canonical_hash(files)
        try:
            raw = self._runner.send_pulse(files)
        except Exception:
            self.start()
            self._restarts += 1
            raw = self._runner.send_pulse(files)

        findings = _bandit_findings(raw.bandit_output)
        self.last_gates = _build_gates(raw, h_proposed, findings)
        if raw.h_executed and raw.h_executed != h_proposed:
            raise SecurityBreachError(
                f"Hash mismatch: H_proposed={h_proposed} H_executed={raw.h_executed}"
            )
        return self._to_phase_result(raw)

    def trace_functions(
        self, files: dict[str, str], test_ids: list[str], targets: list[str],
    ) -> str:
        """The runner's trace_functions output (features/call_trace.feature),
        or "" when the runner has none (SubprocessRunner, other languages)."""
        trace = getattr(self._runner, "trace_functions", None)
        if trace is None:
            return ""
        if not self._started:
            self.start()
        return trace(files, test_ids, targets)

    def run_mutants(
        self, files: dict[str, str], test_ids: list[str], module: str, mutants: list[str],
    ) -> list[str] | None:
        """The runner's run_mutants outcomes (features/mutation_advice.feature,
        glue): one outcome per mutant, or None when the baseline failed.
        Raises NotImplementedError when the runner has none
        (SubprocessRunner, other languages), so the caller pulses each
        mutant instead."""
        run = getattr(self._runner, "run_mutants", None)
        if run is None:
            raise NotImplementedError("this runner has no run_mutants")
        if not self._started:
            self.start()
        return run(files, test_ids, module, mutants)

    def _to_phase_result(self, raw: PulseResult) -> PhaseResult:
        pytest_passed = raw.exit_code == 0
        if raw.bandit_high > 0:
            # "bandit_*" field names are shared across languages (Bandit for
            # Python, eslint-plugin-security for TypeScript/gosec for Go) — the
            # message stays scanner-agnostic since it's not always Bandit that
            # flagged it.
            counts = f"HIGH={raw.bandit_high} MEDIUM={raw.bandit_medium} LOW={raw.bandit_low}"
            findings = _bandit_findings(raw.bandit_output)
            high_lines = _high_finding_lines(findings)
            error = f"Security gate: {counts}"
            if high_lines:
                error += (
                    "\nHIGH findings (each fails the security gate):\n"
                    + "\n".join(high_lines)
                )
            else:
                error += f"\n{raw.bandit_output}"
            return PhaseResult(
                passed=False,
                output=raw.stdout,
                error=error,
            )
        return PhaseResult(
            passed=pytest_passed,
            output=raw.stdout,
            error=raw.stderr if not pytest_passed else None,
            formatted_files=raw.formatted_files,
        )

    def start(self) -> None:
        self._runner.start()
        self._started = True

    def stop(self) -> None:
        self._runner.stop()
        self._started = False

    def __enter__(self) -> "PodmanOrchestrator":
        return self

    def __exit__(self, *exc_info) -> None:
        self.stop()


def _bandit_findings(raw: str) -> list[dict]:
    """Parse and normalize Bandit findings from its JSON output."""
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError, TypeError, AttributeError):
        return []
    if not isinstance(data, dict):
        return []
    results = data.get("results", [])
    if not isinstance(results, list):
        return []
    return [_bandit_finding(item) for item in results]


def _bandit_finding(item: object) -> dict:
    """Normalize one Bandit result into the orchestrator's finding shape."""
    if not isinstance(item, dict):
        item = {}
    filename = item.get("filename")
    if isinstance(filename, str) and filename.startswith("/workspace/"):
        filename = filename[len("/workspace/"):]
    issue_cwe = item.get("issue_cwe")
    return {
        "test_id": item.get("test_id"),
        "test_name": item.get("test_name"),
        "severity": item.get("issue_severity"),
        "confidence": item.get("issue_confidence"),
        "file": filename,
        "line": item.get("line_number"),
        "text": item.get("issue_text"),
        "cwe": issue_cwe.get("id") if isinstance(issue_cwe, dict) else None,
    }


def _build_gates(raw: PulseResult, h_proposed: str, findings: list[dict]) -> list[dict]:
    """Build the tests, security, and hash gate records for a pulse."""
    return [
        _test_gate(raw),
        _security_gate(raw, findings),
        _hash_gate(raw, h_proposed),
    ]


def _test_gate(raw: PulseResult) -> dict:
    """Build the test gate record from a pulse result."""
    return {
        "gate": "tests",
        "passed": raw.exit_code == 0,
        "detail": _test_detail(raw.stdout),
        "exit_code": raw.exit_code,
    }


def _test_detail(stdout: str) -> str:
    """Return the last non-empty line of test output."""
    return next(
        (line.strip() for line in reversed(stdout.splitlines()) if line.strip()),
        "",
    )


def _security_gate(raw: PulseResult, findings: list[dict]) -> dict:
    """Build the security scan gate record from a pulse result."""
    return {
        "gate": "security scan",
        "passed": raw.bandit_high == 0,
        "detail": (
            f"HIGH={raw.bandit_high} MEDIUM={raw.bandit_medium} "
            f"LOW={raw.bandit_low}"
        ),
        "findings": findings,
    }


def _high_finding_lines(findings: list[dict]) -> list[str]:
    """Return formatted detail lines for HIGH security findings."""
    lines = []
    for finding in findings:
        if finding.get("severity") != "HIGH":
            continue
        line = (
            f"- {finding.get('file')}:{finding.get('line')} "
            f"{finding.get('test_id')} {finding.get('text')}"
        )
        cwe = finding.get("cwe")
        if cwe is not None:
            line += f" (CWE-{cwe})"
        lines.append(line)
    return lines


def _hash_gate(raw: PulseResult, h_proposed: str) -> dict:
    """Build the hash check gate record from a pulse result."""
    hash_reported = raw.h_executed != ""
    hash_matches = raw.h_executed == h_proposed
    return {
        "gate": "hash check",
        "passed": hash_matches if hash_reported else None,
        "detail": (
            "ran the code sent" if hash_matches else
            "ran different code than was sent"
        ) if hash_reported else "not reported",
    }
