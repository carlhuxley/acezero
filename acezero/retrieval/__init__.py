# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
CGR³ (Context Graph Retrieve-Rank-Reason) Service Layer.

This module provides context-aware knowledge retrieval for ACEZero.
Any code generation consumer (TDD agent, IDE plugin, CLI) can use this
service to retrieve institutional knowledge with intelligent reasoning.

Key components:
- InstitutionalKnowledgeService: Main entry point for all consumers
- ContextGraphRetriever: CGR³ pipeline implementation
- RetrievalContext: Context about the current request
- RankedBullet: Bullet with context-aware scoring and verdict

Adds reasoning on top of semantic retrieval.
"""

from acezero.retrieval.cgr3_retriever import ContextGraphRetriever
from acezero.retrieval.schemas import (
    KnowledgeResponse,
    RankedBullet,
    ReasoningVerdict,
    RetrievalContext,
)
from acezero.retrieval.service import InstitutionalKnowledgeService, get_knowledge_service

__all__ = [
    # Schemas
    "RetrievalContext",
    "RankedBullet",
    "ReasoningVerdict",
    "KnowledgeResponse",
    # Retriever
    "ContextGraphRetriever",
    # Service
    "InstitutionalKnowledgeService",
    "get_knowledge_service",
]
