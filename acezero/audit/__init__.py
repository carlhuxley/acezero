# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
ACE Audit Service - Independent audit trail following the audit trail independence principle.

This package provides:
- AuditStore: Append-only persistence with hash chain
- the event schemas, and LocalAuditClient (acezero.audit.local_client)

Key principle: Agents can emit audit events but cannot read, modify, or delete them.
The audit service runs as a separate deployment with separate credentials.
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
