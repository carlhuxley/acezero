# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Per-cycle model routing: pick each TDD cycle's model from a ladder.

Spec: features/per_cycle_model_routing.feature. Pure and stdlib only; the
runner wiring that feeds it audit events lives outside ACE's sandbox.
"""


def task_type_for(*, impl_exists: bool, edit_files: int) -> str:
    """The key a build's routing history is kept under: "python/new" or
    "python/edit" by whether the implementation file exists, with "/multi"
    appended when the build also edits other files."""
    task_type = "python/edit" if impl_exists else "python/new"
    if edit_files > 0:
        task_type += "/multi"
    return task_type


def validate_ladder(ladder):
    """Return validation errors for a ladder of provider/model references."""
    if not isinstance(ladder, (list, tuple)):
        return ["ladder must be a list or tuple"]
    if not ladder:
        return ["ladder must not be empty"]

    errors = []
    seen = set()
    for index, model_ref in enumerate(ladder):
        if not isinstance(model_ref, str):
            errors.append(f"ladder[{index}] must be a string")
            continue

        parts = model_ref.split("/")
        if len(parts) < 2 or any(not part.strip() for part in parts):
            errors.append(f"ladder[{index}] {model_ref!r} must be a provider/model reference")
        if model_ref in seen:
            errors.append(f"ladder[{index}] duplicate provider/model reference {model_ref!r}")
        else:
            seen.add(model_ref)

    return errors


def _count(value):
    """value when it is a real int (not bool), else 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def cycle_attempts(event):
    """One {"model", "passed"} per GREEN attempt of a CYCLE_COMPLETED event."""
    if not isinstance(event, dict) or event.get("event_type") != "CYCLE_COMPLETED":
        return []
    payload = event.get("payload")
    if not isinstance(payload, dict) or payload.get("already_satisfied") is True:
        return []

    if "attempt_models" in payload:
        models = payload["attempt_models"]
        if not isinstance(models, (list, tuple)):
            return []
        passed = bool(payload.get("green_passed"))
    else:
        models = [event.get("actor_id")] * _count(payload.get("green_attempts"))
        passed = bool(payload.get("success"))

    last = len(models) - 1
    return [
        {"model": model, "passed": passed and index == last}
        for index, model in enumerate(models)
    ]


def model_stats(events, task_type):
    """Count attempts and passes by model for cycles of the requested task type."""
    stats = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        payload = event.get("payload", {})
        if not isinstance(payload, dict) or payload.get("task_type") != task_type:
            continue

        for attempt in cycle_attempts(event):
            model = attempt["model"]
            if not isinstance(model, str):
                continue
            counts = stats.setdefault(model, {"attempts": 0, "passes": 0})
            counts["attempts"] += 1
            if attempt["passed"]:
                counts["passes"] += 1
    return stats


def choose_start(ladder, stats, *, min_samples=5, threshold=0.5):
    """The first rung its history does not rule out, else the last rung."""
    stats = stats if isinstance(stats, dict) else {}
    skipped = []
    for index, model in enumerate(ladder):
        rung = stats.get(model)
        rung = rung if isinstance(rung, dict) else {}
        attempts = _count(rung.get("attempts"))
        if attempts == 0:
            reason = "no history"
        elif attempts < min_samples:
            reason = f"too few samples ({attempts})"
        else:
            rate = (_count(rung.get("passes")) + 1) / (attempts + 2)
            if rate < threshold:
                skipped.append(model)
                continue
            reason = f"rate {rate:.2f} over {attempts} attempts"
        return {"index": index, "model": model, "skipped": skipped, "reason": reason}

    last = len(ladder) - 1
    return {
        "index": last,
        "model": ladder[last],
        "skipped": skipped,
        "reason": "every rung below threshold",
    }


def attempt_plan(ladder, start, *, attempts_per_rung=2, max_attempts=4):
    """The model for each GREEN attempt, climbing the ladder from start."""
    if not isinstance(start, int) or isinstance(start, bool) or not 0 <= start < len(ladder):
        raise ValueError(f"start {start!r} is not a ladder index")
    if _count(attempts_per_rung) < 1:
        raise ValueError("attempts_per_rung must be a positive integer")
    if _count(max_attempts) < 1:
        raise ValueError("max_attempts must be a positive integer")

    plan = []
    for model in ladder[start:]:
        plan.extend([model] * attempts_per_rung)
    return plan[:max_attempts]


def attribution(attempt_models, green_passed):
    """Return attempt models and credit the final attempt when green passed."""
    models = list(attempt_models)
    final_model = models[-1] if models else None
    return {
        "attempt_models": models,
        "green_passed": green_passed,
        "model": final_model,
    }


def summarize_models(events):
    """Summarize cycle attempts, passes, and learned bullets by model."""
    stats = {}

    def counts_for_model(model):
        if not isinstance(model, str):
            return None
        return stats.setdefault(
            model,
            {"attempts": 0, "passes": 0, "bullets_learned": 0},
        )

    for event in events:
        if not isinstance(event, dict):
            continue

        event_type = event.get("event_type")
        if event_type == "CYCLE_COMPLETED":
            for attempt in cycle_attempts(event):
                model_counts = counts_for_model(attempt["model"])
                if model_counts is not None:
                    model_counts["attempts"] += 1
                    if attempt["passed"]:
                        model_counts["passes"] += 1
            continue

        if event_type != "PATTERN_LEARNED":
            continue

        payload = event.get("payload", {})
        if not isinstance(payload, dict):
            continue

        model = payload.get("model") or event.get("actor_id")
        model_counts = counts_for_model(model)
        if model_counts is not None:
            model_counts["bullets_learned"] += 1

    return stats
