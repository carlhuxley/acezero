# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
LanguagePod protocol — language-agnostic interface for TDD execution pods.

Each pod implements RED → GREEN → REFACTOR for one target language.
The LEARN phase (playbook bullets) remains in the harness.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from acezero.analytics.token_efficiency import TokenUsage  # re-export

__all__ = ["PodSpec", "PhaseResult", "TokenUsage", "LanguagePod"]


@dataclass
class PodSpec:
    """Everything a pod needs to execute one phase."""

    feature_requirement: str
    test_file: Path
    implementation_file: Path
    cycle_number: int
    error_output: str = ""  # feedback from a previous failed GREEN, set by TDDCycleRunner
    gherkin_context: str | None = None  # full feature file text when driving from Gherkin
    # already-built sibling modules' import lines + method signatures
    # (ModuleTDDBuilder's dep_import_lines/upstream_method_cheat_sheet,
    # reused here) -- a separate field from gherkin_context because
    # gherkin_context is only ever read by WorkerAgent._test_prompt (RED);
    # this needs to reach _impl_prompt/_patch_prompt (GREEN) too, since the
    # real failure this addresses (a dependent module calling a method as a
    # free function) was in generated implementation code,
    # not a test. None/empty for a module with no dependencies.
    dependency_context: str | None = None
    # features/cognitive_trace.feature part 3: the repo-relative paths of the
    # 1-degree callers dependency_context shows GREEN, each of which its
    # trace must acknowledge in <callers>. [] when none were shown.
    caller_modules: list[str] = field(default_factory=list)
    # features/refactor_scope_prompt.feature: the units this cycle's GREEN
    # changed (refactor_scope.changed_units names), set by the pod for
    # REFACTOR so its prompt can name them. None: scope unknown, no note.
    refactor_scope: list[str] | None = None
    # additional EXISTING files a coordinated GREEN-phase
    # edit must also touch, beyond implementation_file -- e.g. a small change
    # that spans an enum in one module and a method using it in another.
    # Empty by default, so every existing single-file caller is unaffected.
    # Support is pod-specific (currently PythonLanguagePod, patch-mode only);
    # a pod that doesn't support it should treat a non-empty list as an
    # error, not silently ignore it.
    extra_target_files: list[Path] = field(default_factory=list)
    # Dotted import path of implementation_file (e.g.
    # "acezero.agents.tdd_cycle_runner") when the pod stages a package-layout
    # project; None for the default flat layout, where the module is
    # imported by its bare stem. Set by the pod, not by callers.
    module_import_path: str | None = None
    # The Gherkin scenario this cycle builds, when driven from a .feature
    # file. Unlike feature_requirement (the planner's LLM-written increment
    # description) it is the same on every rerun, so CYCLE_COMPLETED's
    # test_id keys on it. None in planner mode.
    scenario_name: str | None = None


@dataclass
class PhaseResult:
    """Outcome of a single phase (RED, GREEN, or REFACTOR)."""

    passed: bool
    output: str
    error: str | None = None
    # Deterministic reformatting of submitted files (e.g. gofmt for Go),
    # populated when the underlying toolchain auto-formats. None otherwise.
    formatted_files: dict[str, str] | None = None
    # Playbook bullet IDs retrieved for this phase's generation (GREEN/patch
    # strategy bullets). Only populated by pods that route through a
    # WorkerAgent-style bullet retrieval; None for pods that don't track it.
    retrieved_bullet_ids: list[str] | None = None
    # The accepted <cognitive_trace> block of this GREEN reply (features/
    # cognitive_trace.feature); None when the trace is off or not reached.
    cognitive_trace: str | None = None


@runtime_checkable
class LanguagePod(Protocol):
    """
    Protocol for language-specific TDD execution pods.

    Implementors must execute all three phases and report token usage.
    No language specifics (file conventions, toolchain details) belong here.
    """

    def run_red(self, spec: PodSpec) -> PhaseResult:
        """Write a failing test for the given spec. Must return passed=False."""
        ...

    def run_green(self, spec: PodSpec) -> PhaseResult:
        """Write implementation code that makes the test pass."""
        ...

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        """Improve code quality while keeping tests green."""
        ...

    def token_usage(self) -> list[TokenUsage]:
        """Return per-cycle token consumption, ordered by cycle_number."""
        ...


def commit_to_disk(code: str, dst) -> None:
    """Atomically write code to dst using os.replace, ending it with a
    newline: the code extractors strip every reply, so without this every
    file ACE wrote lacked one (ruff W292), whatever the model sent."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if code and not code.endswith("\n"):
        code += "\n"
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(code, encoding="utf-8")
    os.replace(tmp, dst)


def is_security_failure(result: PhaseResult) -> bool:
    """True when the sandbox's security gate refused the run."""
    return result.error is not None and result.error.startswith("Security gate:")

