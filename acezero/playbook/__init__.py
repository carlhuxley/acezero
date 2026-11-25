# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Playbook — versioned collections of learned bullets.

PostgresPlaybookAdapter loads on first use (PEP 562): it pulls in the
Postgres storage models (sqlalchemy + pgvector), which file-based playbooks,
the default, never need.
"""

from acezero.playbook.manager import PlaybookManager
from acezero.playbook.retrieval import BulletRetriever

__all__ = ["PlaybookManager", "BulletRetriever", "PostgresPlaybookAdapter"]


def __getattr__(name):
    if name == "PostgresPlaybookAdapter":
        from acezero.playbook.postgres_adapter import PostgresPlaybookAdapter

        globals()[name] = PostgresPlaybookAdapter
        return PostgresPlaybookAdapter
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
