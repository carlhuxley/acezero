# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
ACE audit trail - independent of the agents that write to it.

This package provides:
- AuditStore: Append-only persistence with hash chain
- the event schemas, and LocalAuditClient (acezero.audit.local_client)

Key principle: Agents can emit audit events but cannot read, modify, or delete them.
A deployment can run the store as a separate service with separate credentials.
"""


from acezero.audit.schemas import (
    AuditEvent,
    AuditEventCreate,
    AuditEventType,
    AuditQuery,
    AuditResult,
)
from acezero.audit.store import AuditStore

__all__ = [
    # Schemas
    "AuditEvent",
    "AuditEventCreate",
    "AuditEventType",
    "AuditQuery",
    "AuditResult",
    # Store
    "AuditStore",
]
