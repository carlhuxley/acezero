# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Cost, attempts and survival of each ACE build.

Spec: features/build_cost.feature. Pure and stdlib only: costs are only
what a provider reported, never estimated.
"""

from collections import Counter
from datetime import datetime
from decimal import Decimal


def cycle_cost(usage):
    """Return the summed usage and reported cost for a cycle."""
    usage_totals = {
        "input_tokens": 0,
        "output_tokens": 0,
        "llm_calls": 0,
        "priced_calls": 0,
    }
    cost_usd = None

    for usage_entry in usage:
        for field in usage_totals:
            value = getattr(usage_entry, field, None)
            if type(value) is int and value >= 0:
                usage_totals[field] += value

        reported_cost = _finite_decimal(
            getattr(usage_entry, "cost_usd", None)
        )
        if reported_cost is None:
            continue
        if cost_usd is None:
            cost_usd = Decimal(0)
        cost_usd += reported_cost

    rounded_cost_usd = (
        None
        if cost_usd is None or usage_totals["priced_calls"] == 0
        else float(cost_usd.quantize(Decimal("0.000001")))
    )
    return {**usage_totals, "cost_usd": rounded_cost_usd}


def _nonnegative_int(value):
    """Return a nonnegative integer value, or zero when it is unusable."""
    return value if type(value) is int and value >= 0 else 0


def _finite_decimal(value):
    """Return a finite decimal value for supported numeric inputs."""
    if type(value) not in (int, float, Decimal):
        return None
    try:
        value = Decimal(str(value))
    except (TypeError, ValueError, ArithmeticError):
        return None
    return value if value.is_finite() else None


def build_totals(cycles):
    """Return aggregate outcomes, usage, costs, and elapsed time for cycles."""
    totals = {
        "cycles": 0,
        "passed": 0,
        "already_satisfied": 0,
        "failed": 0,
        "green_attempts": 0,
        "first_pass": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "llm_calls": 0,
        "priced_calls": 0,
        "unrecorded_cycles": 0,
        "cost_usd": None,
        "elapsed_seconds": 0.0,
    }
    cost_usd = None
    elapsed_seconds_total = Decimal(0)
    cost_complete = True

    for cycle in cycles:
        totals["cycles"] += 1
        success = cycle.get("success") is True
        already_satisfied = cycle.get("already_satisfied") is True
        green_attempts = _nonnegative_int(cycle.get("green_attempts", 0))
        llm_calls = _nonnegative_int(cycle.get("llm_calls", 0))
        priced_calls = _nonnegative_int(cycle.get("priced_calls", 0))

        if already_satisfied:
            totals["already_satisfied"] += 1
        elif success:
            totals["passed"] += 1
            if green_attempts == 1:
                totals["first_pass"] += 1
        else:
            totals["failed"] += 1

        totals["green_attempts"] += green_attempts
        for field in ("input_tokens", "output_tokens"):
            totals[field] += _nonnegative_int(cycle.get(field, 0))
        totals["llm_calls"] += llm_calls
        totals["priced_calls"] += priced_calls

        elapsed_seconds = _finite_decimal(cycle.get("elapsed_seconds", 0))
        if elapsed_seconds is not None and elapsed_seconds >= 0:
            elapsed_seconds_total += elapsed_seconds

        if llm_calls > priced_calls:
            cost_complete = False

        reported_cost = _finite_decimal(cycle.get("cost_usd"))
        if reported_cost is None:
            if "llm_calls" not in cycle:
                totals["unrecorded_cycles"] += 1
            continue

        if cost_usd is None:
            cost_usd = Decimal(0)
        cost_usd += reported_cost

    if totals["priced_calls"] == 0:
        cost_usd = None
    totals["cost_usd"] = (
        None if cost_usd is None else float(cost_usd.quantize(Decimal("0.000001")))
    )
    totals["elapsed_seconds"] = float(elapsed_seconds_total.quantize(Decimal("0.1")))
    has_cycles = totals["cycles"] > 0
    has_reported_cost = cost_usd is not None
    totals["cost_complete"] = (
        cost_complete
        and totals["unrecorded_cycles"] == 0
        and has_cycles
        and has_reported_cost
    )
    totals["cost_per_passed_cycle"] = (
        None
        if cost_usd is None or totals["passed"] == 0
        else float(
            (cost_usd / totals["passed"]).quantize(Decimal("0.000001"))
        )
    )
    return totals


def format_totals(totals):
    """Return a formatted summary of aggregate build totals."""
    cost_usd = totals["cost_usd"]
    cost = "cost unknown" if cost_usd is None else f"${cost_usd:.4f}"
    token_total = totals["input_tokens"] + totals["output_tokens"]
    outcome_summary = (
        f'{totals["passed"]} passed, '
        f'{totals["already_satisfied"]} already satisfied, '
        f'{totals["failed"]} failed'
    )
    unpriced_call_count = (
        0
        if cost_usd is None
        else max(0, totals["llm_calls"] - totals["priced_calls"])
    )
    if unpriced_call_count:
        unpriced_summary = (
            f' ({unpriced_call_count} of {totals["llm_calls"]} calls unpriced)'
        )
    else:
        unpriced_summary = ""
    cycle_label = "cycle" if totals["cycles"] == 1 else "cycles"
    attempt_label = (
        "GREEN attempt" if totals["green_attempts"] == 1 else "GREEN attempts"
    )
    unrecorded_cycles = totals["unrecorded_cycles"]
    if (
        unrecorded_cycles
        and totals["llm_calls"] == 0
        and totals["priced_calls"] == 0
    ):
        unrecorded_label = "cycle" if unrecorded_cycles == 1 else "cycles"
        verb = "predates" if unrecorded_cycles == 1 else "predate"
        unrecorded_summary = (
            f"; {unrecorded_cycles} {unrecorded_label} {verb} cost recording"
        )
    else:
        unrecorded_summary = ""
    return (
        f'{totals["cycles"]} {cycle_label} ({outcome_summary}), '
        f'{totals["green_attempts"]} {attempt_label}, '
        f'{token_total} tokens, {cost}{unpriced_summary}{unrecorded_summary}'
    )


def survival(old_source, new_source):
    """Return generated and surviving nonblank, non-SPDX line counts."""
    def code_lines(source):
        if source is None:
            source = ""
        lines = []
        for line in source.splitlines():
            stripped_line = line.strip()
            if stripped_line and not stripped_line.startswith("# SPDX-"):
                lines.append(stripped_line)
        return lines

    old_lines = code_lines(old_source)
    new_lines = code_lines(new_source)
    new_counts = Counter(new_lines)
    surviving_lines = sum(1 for line in old_lines if new_counts[line])
    return {
        "generated_lines": len(old_lines),
        "surviving_lines": surviving_lines,
    }


def changed_survival(old_source, new_source, current_source):
    """Return counts for generated lines and those surviving in current source."""
    def code_lines(source):
        if source is None:
            source = ""
        return [
            line.strip()
            for line in source.splitlines()
            if line.strip() and not line.strip().startswith("# SPDX-")
        ]

    old_lines = code_lines(old_source)
    old_counts = Counter(old_lines)
    generated_lines = []
    for line in code_lines(new_source):
        if old_counts[line]:
            old_counts[line] -= 1
        else:
            generated_lines.append(line)

    # [R14]: a generated copy survives only while current has more copies of
    # the line than before did, so each surviving copy is matched once.
    before_counts = Counter(old_lines)
    current_counts = Counter(code_lines(current_source))
    generated_counts = Counter(generated_lines)
    surviving_lines = sum(
        min(count, max(0, current_counts[line] - before_counts[line]))
        for line, count in generated_counts.items()
    )
    return {"generated_lines": len(generated_lines), "surviving_lines": surviving_lines}


def feature_report(snapshot, cycles, current_files, *, now):
    """Return feature age, generated-file survival, and cost per surviving line."""
    finished_at = datetime.fromisoformat(snapshot["finished_at"])
    files = {}
    generated_lines = 0
    surviving_lines = 0

    for path, file_snapshot in snapshot["files"].items():
        generated_source = file_snapshot["after"]
        current_source = current_files.get(path, "")
        file_survival = changed_survival(
            file_snapshot.get("before"), generated_source, current_source
        )
        if file_survival["generated_lines"] == 0:
            continue
        files[path] = file_survival
        generated_lines += file_survival["generated_lines"]
        surviving_lines += file_survival["surviving_lines"]

    totals = snapshot.get("totals")
    if totals is None:
        totals = build_totals(cycles)
    cost_usd = totals["cost_usd"]
    cost_per_surviving_line = (
        None
        if cost_usd is None or surviving_lines == 0
        else round(cost_usd / surviving_lines, 6)
    )
    return {
        "feature": snapshot.get("feature", ""),
        "model": snapshot.get("model"),
        "success": snapshot.get("success", False),
        "finished_at": snapshot["finished_at"],
        "age_days": (now - finished_at).days,
        "files": files,
        "generated_lines": generated_lines,
        "surviving_lines": surviving_lines,
        "survival": (
            None
            if generated_lines == 0
            else round(surviving_lines / generated_lines, 2)
        ),
        "totals": totals,
        "cost_per_surviving_line": cost_per_surviving_line,
    }


def _format_survival(surviving, generated):
    """Format a line-survival count and percentage."""
    percentage = surviving / generated if generated else 0
    return f"{surviving}/{generated} lines survive ({percentage:.0%})"


def format_report(report):
    """Return a formatted feature report."""
    finished_at = datetime.fromisoformat(report["finished_at"])
    model = "-" if report["model"] is None else report["model"]
    age_days = report["age_days"]
    day_label = "day" if age_days == 1 else "days"
    outcome = "passed" if report["success"] else "failed"
    lines = [
        f'{report["feature"]}  {model}  built '
        f'{finished_at.date().isoformat()} ({age_days} {day_label} ago)  {outcome}',
        f'  {format_totals(report["totals"])}',
    ]

    for path, file_survival in sorted(report["files"].items()):
        generated = file_survival["generated_lines"]
        surviving = file_survival["surviving_lines"]
        lines.append(f"  {path}: {_format_survival(surviving, generated)}")

    generated = report["generated_lines"]
    surviving = report["surviving_lines"]
    cost = report["cost_per_surviving_line"]
    cost_text = None if cost is None else f"${cost:.6f} per surviving line"
    if generated == 0:
        lines.append("  overall: no generated lines")
    else:
        overall = f"  overall: {_format_survival(surviving, generated)}"
        if cost_text is not None:
            overall += f", {cost_text}"
        lines.append(overall)
    return "\n".join(lines)
