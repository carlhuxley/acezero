# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Define the canonical phases used by phase routing."""

from acezero.utils.cycle_routing import validate_ladder

PHASES = ("red", "green", "refactor")


def validate_phase_models(raw) -> list[str]:
    """Return messages for problems in phase model ladders."""
    if type(raw) is not dict:
        return ["phase_models must be a mapping of phase to ladder"]

    messages = []
    phases = ", ".join(PHASES)
    for phase, ladder in raw.items():
        if phase not in PHASES:
            messages.append(
                f"phase_models: '{phase}' is not a phase ace tdd runs ({phases})"
            )
        messages.extend(
            f"phase_models.{phase}: {message}"
            for message in validate_ladder(ladder)
        )

    return messages


def rung_for(ladder, attempt) -> str:
    """Return the rung for an attempt, staying on the last rung."""
    if not ladder:
        raise ValueError("ladder must not be empty")
    if attempt < 0:
        raise ValueError("attempt must not be negative")
    if attempt >= len(ladder):
        attempt = len(ladder) - 1
    return ladder[attempt]


def refactor_outcome(passed, output) -> str:
    """Return the classification of a refactor outcome."""
    if output.startswith("REFACTOR: no changes proposed"):
        return "no-op"
    if output.startswith("REFACTOR skipped"):
        return "skipped"
    return "kept" if passed else "failed"


def refactor_continues(outcome) -> bool:
    """Return whether a refactor outcome should continue to the next rung."""
    if type(outcome) is not str or outcome not in (
        "skipped",
        "failed",
        "kept",
        "no-op",
    ):
        raise ValueError(
            f"unknown refactor outcome type: {type(outcome).__name__}"
        )
    return outcome in ("skipped", "failed")


def cap_top_rung(plan, ladder, top_cycles, cap) -> list[str]:
    """Return the plan with its top rung capped when applicable."""
    if cap == 0 or top_cycles < cap or len(ladder) == 1:
        return list(plan)

    top_rung = ladder[-1]
    plan_without_top_rung = [rung for rung in plan if rung != top_rung]
    if not plan_without_top_rung:
        return [ladder[-2]]
    return plan_without_top_rung


def _trace_format_score(profile):
    """Return a numeric trace-format score, if one is available."""
    skills = profile.get("skills")
    if not isinstance(skills, dict):
        return None

    trace_format = skills.get("trace_format")
    if not isinstance(trace_format, dict):
        return None

    score = trace_format.get("score")
    return score if isinstance(score, (int, float)) else None


def trace_warnings(green_ladder, profiles, *, trace, min_score=0.8) -> list[str]:
    """Return trace-format warnings for low-scoring green rungs."""
    if not trace:
        return []

    warnings = []
    for rung in green_ladder:
        profile = next(
            (
                item
                for item in profiles
                if isinstance(item, dict) and item.get("model") == rung
            ),
            None,
        )
        if profile is None:
            continue

        score = _trace_format_score(profile)
        if score is None or score >= min_score:
            continue

        warnings.append(
            f"{rung}: its interview scored {score:.2f} on trace_format, "
            "and cognitive_trace is on"
        )
    return warnings
