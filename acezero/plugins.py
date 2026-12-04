# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Entry-point loading helpers for acezero plugins."""

import logging
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from importlib import metadata
from typing import Protocol


class ModelRouter(Protocol):
    """A model router that routes requests."""

    def route(
        self, candidates, task_type, audit_database_url
    ) -> object:
        """Route a request."""
        ...


class McpToolset(Protocol):
    """An MCP toolset's definitions and handlers."""

    def tool_definitions(self) -> object:
        """Return the tool definitions."""
        ...

    def handlers(self, server) -> object:
        """Return the tool handlers."""
        ...


class CuratorMode(Protocol):
    """A curator mode's callable and validation capabilities."""

    def __call__(self, config, curator, playbook_manager, audit_client) -> object:
        """Create the curator mode result."""
        ...

    def validate(self, config) -> object:
        """Validate the curator mode configuration."""
        ...



def load_plugins(group, entry_points=None):
    """Load a group's plugins, skipping failures and duplicate names."""
    if entry_points is None:
        eps = metadata.entry_points(group=group)
    else:
        eps = entry_points(group)

    logger = logging.getLogger(__name__)
    loaded = {}
    seen = set()
    for ep in eps:
        if ep.name in seen:
            logger.warning(
                "Duplicate plugin entry point for group %s: %s", group, ep.name
            )
            continue
        seen.add(ep.name)
        try:
            loaded[ep.name] = ep.load()
        except Exception as exc:
            logger.warning(
                "Could not load plugin entry point for group %s, %s: %s",
                group,
                ep.name,
                exc,
            )

    return {name: loaded[name] for name in sorted(loaded)}


MODEL_ROUTER_GROUP = "acezero.model_router"


def model_router(entry_points=None):
    """Return the configured model router, or None when none is installed."""
    if entry_points is None:
        eps = metadata.entry_points(group=MODEL_ROUTER_GROUP)
    else:
        eps = entry_points(MODEL_ROUTER_GROUP)
    eps = list(eps)

    names = sorted({ep.name for ep in eps})
    if len(names) > 1:
        raise ValueError(f"more than one model router installed: {', '.join(names)}")
    if not names:
        return None

    routers = load_plugins(MODEL_ROUTER_GROUP, lambda group: eps)
    if not routers:
        return None
    return next(iter(routers.values()))()


@dataclass
class ModelRoutingDecision:
    """A model selection and the information used to make it."""

    selected_model: str
    candidates: list
    confidence: float
    verdict: str
    is_fallback: bool
    task_type: str = None
    scored_candidates: list = dataclass_field(default_factory=list)
    reason: str = ""

    def summary_line(self):
        """Return a concise summary of the model routing decision."""
        if len(self.candidates) < 2:
            return f"Model: {self.selected_model} (no routing — single candidate)"
        if self.is_fallback:
            return (
                f"Model: {self.selected_model} "
                f"(router fallback — no audit history for {len(self.candidates)} candidates)"
            )
        other_scores = [
            f"{ref}={score:.2f}"
            for ref, score in self.scored_candidates
            if ref != self.selected_model
        ]
        other_scores_summary = (
            f"; others: {', '.join(other_scores)}" if other_scores else ""
        )
        return (
            f"Model: {self.selected_model} (router {self.verdict}, "
            f"confidence {self.confidence:.2f}{other_scores_summary})"
        )

    def to_payload(self):
        """Return the decision as an ordered, rounded payload."""
        return {
            "selected_model": self.selected_model,
            "candidates": list(self.candidates),
            "confidence": round(self.confidence, 4),
            "verdict": self.verdict,
            "is_fallback": self.is_fallback,
            "task_type": self.task_type,
            "scored_candidates": [
                [model_ref, round(score, 4)]
                for model_ref, score in self.scored_candidates
            ],
            "reason": self.reason,
        }


CURATOR_MODES_GROUP = "acezero.curator_modes"


def curator_modes(entry_points=None):
    """Return loaded curator-mode objects without invoking them."""
    if entry_points is None:
        eps = metadata.entry_points(group=CURATOR_MODES_GROUP)
    else:
        eps = entry_points(CURATOR_MODES_GROUP)
    eps = list(eps)

    logger = logging.getLogger(__name__)
    if any(ep.name == "standard" for ep in eps):
        logger.warning(
            "Ignoring curator mode entry point named standard; it is provided by core"
        )

    return load_plugins(
        CURATOR_MODES_GROUP,
        lambda group: [ep for ep in eps if ep.name != "standard"],
    )


def valid_curator_modes(entry_points=None):
    """Return the standard mode followed by the installed curator modes."""
    return ("standard", *curator_modes(entry_points))


MCP_TOOLS_GROUP = "acezero.mcp_tools"


def mcp_toolsets(entry_points=None):
    """Create toolsets from loaded factories, skipping factories that fail."""
    factories = load_plugins(MCP_TOOLS_GROUP, entry_points)
    logger = logging.getLogger(__name__)
    toolsets = []
    for name, create_toolset in factories.items():
        try:
            toolsets.append(create_toolset())
        except Exception as exc:
            logger.warning(
                "Could not create MCP toolset for group %s, %s: %s",
                MCP_TOOLS_GROUP,
                name,
                exc,
            )
    return toolsets
