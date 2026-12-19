# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The skill catalog and role-to-skill mappings used by interview workflows."""


SKILLS = (
    "red_exact",
    "red_self_contained",
    "green_new",
    "green_patch",
    "green_retry",
    "locate",
    "refactor_scope",
    "long_reply",
    "trace_format",
    "rule_following",
)

ROLE_SKILLS = {
    "red": ("red_exact", "red_self_contained", "rule_following"),
    "green": ("green_new", "green_patch", "green_retry", "rule_following"),
    "refactor": ("refactor_scope", "green_patch", "long_reply"),
    "locate": ("locate",),
}

ROLE_MUST_PASS = {
    "red": ("passes_reference",),
    "refactor": ("in_scope",),
}


def _normalize_check_score(value):
    """Convert a check value to its bounded numeric score."""
    if value is True:
        return 1.0
    if value is False:
        return 0.0
    if isinstance(value, (int, float)):
        return max(0.0, min(1.0, float(value)))
    raise ValueError("check values must be booleans or numbers")


def task_result(task, checks, *, cost_usd, seconds):
    """Return the scored result for a task's checks."""
    if task["skill"] not in SKILLS:
        raise ValueError("skill is not in SKILLS")

    task_checks = task["checks"]
    if not task_checks:
        raise ValueError("task must have checks")

    missing = []
    failed = []
    scores = []
    for check in task_checks:
        if check not in checks:
            missing.append(check)
            failed.append(check)
            scores.append(0.0)
            continue

        score = _normalize_check_score(checks[check])
        scores.append(score)
        if score < 1.0:
            failed.append(check)

    score = round(sum(scores) / len(scores), 3)
    return {
        "id": task["id"],
        "skill": task["skill"],
        "score": score,
        "passed": all(value == 1.0 for value in scores),
        "missing": missing,
        "failed": failed,
        "cost_usd": cost_usd,
        "seconds": seconds,
    }


def model_profile(model, version, results):
    """Return an aggregated profile for a model's task results."""
    if not results:
        raise ValueError("results must not be empty")

    results_by_skill = {}
    for result in results:
        results_by_skill.setdefault(result["skill"], []).append(result)

    skills = {}
    for skill, skill_results in results_by_skill.items():
        skill_score = round(
            sum(result["score"] for result in skill_results) / len(skill_results),
            3,
        )
        failed_checks = {}
        for result in skill_results:
            for check in result.get("failed", []):
                failed_checks[check] = failed_checks.get(check, 0) + 1

        skills[skill] = {
            "score": skill_score,
            "tasks": len(skill_results),
            "passed": sum(result["passed"] for result in skill_results),
            "cost_usd": round(sum(result["cost_usd"] for result in skill_results), 6),
            "seconds": round(sum(result["seconds"] for result in skill_results), 1),
            "failed_checks": failed_checks,
        }

    score = round(sum(skill["score"] for skill in skills.values()) / len(skills), 3)
    return {
        "model": model,
        "version": version,
        "skills": skills,
        "score": score,
        "cost_usd": round(sum(result["cost_usd"] for result in results), 6),
        "seconds": round(sum(result["seconds"] for result in results), 1),
        "strengths": sorted(
            skill for skill, summary in skills.items() if summary["score"] >= 0.8
        ),
        "weaknesses": sorted(
            skill for skill, summary in skills.items() if summary["score"] < 0.5
        ),
    }


def pick_model(profiles, role, *, min_score=0.8, require=(), must_pass=None):
    """Return the least-cost qualifying model at the newest profile version."""
    try:
        role_skills = ROLE_SKILLS[role]
    except KeyError:
        raise ValueError("unknown role") from None

    profiles = tuple(profiles)
    if not profiles:
        return None

    highest_version = max(profile["version"] for profile in profiles)
    required_skills = set(role_skills) | set(require)
    required_checks = set(
        ROLE_MUST_PASS.get(role, ()) if must_pass is None else must_pass
    )
    candidates = []

    for profile in profiles:
        if profile["version"] != highest_version:
            continue

        skills = profile["skills"]
        meets_requirements = True
        for skill in required_skills:
            if skill not in skills:
                meets_requirements = False
                break

            summary = skills[skill]
            if summary["score"] < min_score or required_checks.intersection(
                summary.get("failed_checks", {})
            ):
                meets_requirements = False
                break

        if not meets_requirements:
            continue

        total_cost = sum(skills[skill]["cost_usd"] for skill in required_skills)
        candidates.append((total_cost, profile["model"]))

    if not candidates:
        return None
    return min(candidates)[1]


def within_budget(spent, estimate, cap=1.0):
    """Return whether the spent amount plus its estimate fits within the cap."""
    projected_spend = spent + estimate
    return projected_spend <= cap


def compare_table(profiles):
    """Return a formatted comparison table for model profiles."""
    profiles = tuple(profiles)
    skills = [
        skill
        for skill in SKILLS
        if any(skill in profile["skills"] for profile in profiles)
    ]
    first_column_width = max(
        len("score"),
        len("cost"),
        *(len(skill) for skill in skills),
    )
    def format_skill_cell(profile, skill):
        if skill not in profile["skills"]:
            return "-"
        summary = profile["skills"][skill]
        cell = f"{summary['score']:.2f}"
        planned = profile.get("planned", {}).get(skill)
        if planned is not None and summary["tasks"] < planned:
            cell += f" ({summary['tasks']}/{planned})"
        return cell

    skill_cells = {
        skill: [format_skill_cell(profile, skill) for profile in profiles]
        for skill in skills
    }

    score_cells = [f"{profile['score']:.2f}" for profile in profiles]
    cost_cells = [f"${profile['cost_usd']:.2f}" for profile in profiles]
    model_widths = [
        max(
            len(profile["model"]),
            6,
            *(len(cells[index]) for cells in skill_cells.values()),
            len(score_cells[index]),
            len(cost_cells[index]),
        )
        for index, profile in enumerate(profiles)
    ]

    def format_row(label, cells):
        padded_cells = [
            cell.ljust(width)
            for cell, width in zip(cells, model_widths, strict=True)
        ]
        return (
            label.ljust(first_column_width)
            + "  "
            + "  ".join(padded_cells)
        ).rstrip()

    lines = [
        format_row("", [profile["model"] for profile in profiles])
    ]

    for skill in skills:
        lines.append(format_row(skill, skill_cells[skill]))

    lines.append(format_row("score", score_cells))

    lines.append(format_row("cost", cost_cells))

    return "\n".join(lines) + "\n"
