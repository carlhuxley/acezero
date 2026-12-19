# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Per-cycle model routing for `ace tdd` (features/per_cycle_model_routing.feature).

Hand-written glue around the ACE-built acezero/utils/cycle_routing.py: for each
cycle it picks the task type, reads that task type's history from the audit
DB, chooses the starting rung of the model ladder and plans the GREEN
attempts. IterativeTDDRunner hands the plan to that cycle's TDDCycleRunner.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from acezero.audit.schemas import AuditEventType
from acezero.utils.cycle_routing import attempt_plan, choose_start, model_stats, task_type_for
from acezero.utils.phase_routing import cap_top_rung

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CycleRoute:
    task_type: str
    plan: list[str]


def audit_stats_fn(db_path: Path | str) -> Callable[[str], dict]:
    """stats_fn over the local audit DB: model_stats of every CYCLE_COMPLETED
    event, across playbooks (a model's skill at a kind of task is not
    project-specific). A missing DB is no history."""
    path = Path(db_path)

    def stats_fn(task_type: str) -> dict:
        if not path.exists():
            return {}
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT actor_id, payload FROM audit_events WHERE event_type = ? ORDER BY id",
                (AuditEventType.CYCLE_COMPLETED.name,),
            ).fetchall()
        finally:
            conn.close()
        events = [
            {"event_type": "CYCLE_COMPLETED", "actor_id": actor_id, "payload": json.loads(payload)}
            for actor_id, payload in rows
        ]
        return model_stats(events, task_type)

    return stats_fn


class CycleRouter:
    """Plans each cycle's GREEN attempts over a model ladder.

    clients maps every ladder ref to its LLM client. With pinned_attempts
    (`ace tdd --model REF`), every cycle's plan is [REF] * pinned_attempts and
    nothing is printed or audited: today's behaviour, but each cycle still
    records its task type and attribution.
    """

    def __init__(
        self,
        ladder: list[str],
        clients: dict,
        *,
        stats_fn: Callable[[str], dict] | None = None,
        attempts_per_rung: int = 2,
        max_attempts: int = 4,
        min_samples: int = 5,
        threshold: float = 0.5,
        audit_client=None,
        playbook_id: str | None = None,
        pinned_attempts: int | None = None,
        top_rung_cycles: int = 0,
    ) -> None:
        missing = [ref for ref in ladder if ref not in clients]
        if missing:
            raise ValueError(f"ladder models without a client: {missing}")
        self.ladder = list(ladder)
        self.clients = dict(clients)
        self._stats_fn = stats_fn or (lambda task_type: {})
        self._attempts_per_rung = attempts_per_rung
        self._max_attempts = max_attempts
        self._min_samples = min_samples
        self._threshold = threshold
        self._audit_client = audit_client
        self._playbook_id = playbook_id
        self._pinned_attempts = pinned_attempts
        # features/phase_routing.feature: at most this many cycles of the
        # build may use the top rung (0 = no cap); top_cycles counts them.
        self._top_rung_cycles = top_rung_cycles
        self.top_cycles = 0

    def record_cycle(self, attempt_models: list[str]) -> None:
        """Count a cycle whose GREEN used the top rung (features/
        phase_routing.feature); a pinned router has one rung and no cap."""
        if self._pinned_attempts is None and self.ladder[-1] in attempt_models:
            self.top_cycles += 1

    @classmethod
    def pinned(cls, model_ref: str, client, *, attempts: int) -> CycleRouter:
        return cls([model_ref], {model_ref: client}, pinned_attempts=attempts)

    def route(self, cycle: int, *, impl_exists: bool, edit_files: int) -> CycleRoute:
        task_type = task_type_for(impl_exists=impl_exists, edit_files=edit_files)
        if self._pinned_attempts is not None:
            return CycleRoute(task_type, [self.ladder[0]] * self._pinned_attempts)

        start = choose_start(
            self.ladder, self._stats_fn(task_type),
            min_samples=self._min_samples, threshold=self._threshold,
        )
        plan = attempt_plan(
            self.ladder, start["index"],
            attempts_per_rung=self._attempts_per_rung, max_attempts=self._max_attempts,
        )
        capped = cap_top_rung(plan, self.ladder, self.top_cycles, self._top_rung_cycles)
        if capped != plan:
            print(f"  cycle {cycle}: {self.ladder[-1]} already used in {self.top_cycles} cycle(s), "
                  f"the top_rung_cycles cap; this cycle stops below it")
            plan = capped
            if start["model"] not in plan:
                start = {**start, "model": plan[0], "index": self.ladder.index(plan[0])}
        print(f"  cycle {cycle} {task_type}: {start['model']} ({start['reason']})")
        if self._audit_client is not None:
            try:
                self._audit_client.emit_simple(
                    event_type=AuditEventType.ROUTING_DECISION,
                    actor_id=start["model"],
                    payload={
                        "cycle": cycle,
                        "task_type": task_type,
                        "model": start["model"],
                        "reason": start["reason"],
                        "skipped": start["skipped"],
                        "plan": plan,
                    },
                    playbook_id=self._playbook_id,
                )
            except Exception as exc:  # noqa: BLE001 -- audit is best-effort, never blocks a build
                logger.warning(f"CycleRouter: routing audit emit failed: {exc}")
        return CycleRoute(task_type, plan)
