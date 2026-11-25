# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The result types of an `ace project` build (issue #118): module statuses, per-module
outcomes and the whole build's result. Moved out of project_builder.py unchanged."""

from dataclasses import dataclass, field
from enum import StrEnum


class ModuleStatus(StrEnum):
    """Status values for modules in a project build."""

    BUILT = "built"
    FAILED = "failed"
    BLOCKED = "blocked"     # a dependency failed / an earlier module failed
    SKIPPED = "skipped"     # --resume: already present and passing


@dataclass
class ModuleOutcome:
    """Result for a module in a project build."""

    name: str
    status: ModuleStatus
    contract_id: str | None = None
    cycles: int = 0
    error: str | None = None
    learned: int = 0  # delta bullets written by the LEARN pass (#33)
    # "batch" (ModuleTDDBuilder, one-shot contract synthesis) or "iterative"
    # (IterativeTDDRunner, one Gherkin scenario per RED/GREEN/REFACTOR cycle
    # -- #59). BLOCKED/SKIPPED outcomes never set a builder, so this stays
    # "batch" for those regardless of what the plan's ModuleSpec specifies.
    strategy: str = "batch"

    def to_dict(self) -> dict[str, str | int | None]:
        """Return this outcome as an ordered dictionary."""
        return {
            "name": self.name,
            "status": self.status.value,
            "contract_id": self.contract_id,
            "cycles": self.cycles,
            "error": self.error,
            "learned": self.learned,
            "strategy": self.strategy,
        }


@dataclass
class ProjectBuildResult:
    """Result for a project build."""

    outcomes: list[ModuleOutcome]
    assembly_passed: bool | None = None            # None = not run
    assembly_failures: list[str] = field(default_factory=list)
    # Path (relative to project_root) of the persisted observed dependency
    # graph -- see ProjectBuilder._persist_dependency_graph(). None if it
    # wasn't written (nothing built yet, or persisting failed -- best-effort).
    dependency_graph_path: str | None = None

    @property
    def success(self) -> bool:
        """Return whether all modules and assembly succeeded."""
        modules_succeeded = all(
            outcome.status in (ModuleStatus.BUILT, ModuleStatus.SKIPPED)
            for outcome in self.outcomes
        )
        assembly_succeeded = self.assembly_passed is not False
        return modules_succeeded and assembly_succeeded

    def to_payload(self) -> dict[str, object]:
        """Return the project build result as an ordered payload dictionary."""
        return {
            "modules": [outcome.to_dict() for outcome in self.outcomes],
            "assembly_passed": self.assembly_passed,
            "assembly_failures": self.assembly_failures,
            "dependency_graph_path": self.dependency_graph_path,
            "success": self.success,
        }
