# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""`ace project`'s builder settings as one frozen object (#118 step 5), so a
new setting is one field here instead of one more keyword through
cmd_project, ProjectBuilder and its callers. The role properties keep
ProjectBuilder's fallbacks (issue #40): the worker defaults to the
architect-tier client, repair to the worker; escalation has none."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, kw_only=True)
class ProjectOptions:
    llm_client: Any
    model_id: str = "unknown"
    worker_llm: Any = None
    worker_model_id: str | None = None
    repair_llm: Any = None
    repair_model_id: str | None = None
    escalation_llm: Any = None
    escalation_model_id: str | None = None
    playbook_id: str | None = None
    team_id: str | None = None
    skip_learn: bool = False
    cgr3_retrieval: bool = False
    diff_editing: bool = False
    import_allow: tuple[str, ...] = ()
    allowed_packages: tuple[str, ...] = ()
    entry: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "import_allow", tuple(self.import_allow))
        object.__setattr__(self, "allowed_packages", tuple(self.allowed_packages))

    @property
    def worker_client(self) -> Any:
        return self.worker_llm or self.llm_client

    @property
    def worker_model(self) -> str | None:
        return self.worker_model_id or self.model_id

    @property
    def repair_client(self) -> Any:
        return self.repair_llm or self.worker_client

    @property
    def repair_model(self) -> str | None:
        return self.repair_model_id or self.worker_model
