# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Parse pytest pulse reports and return a verdict with cleaned output."""

import json
from dataclasses import dataclass

REPORT_PREFIX = "ACE-VERDICT "
REQUIRED_REPORT_FIELDS = ("collected", "finished", "failed", "completed")


@dataclass(frozen=True)
class VerdictCheck:
    """`check_pulse`'s verdict: whether the run passed; why not (""
    when pytest's own exit code already failed it); and stdout without
    the report lines."""

    passed: bool
    reason: str
    stdout: str


def check_pulse(exit_code: int, stdout: str, token: str) -> VerdictCheck:
    """Return the pulse verdict and stdout without report lines."""
    kept_lines = []
    report = None

    for line in stdout.splitlines(keepends=True):
        if not line.startswith(REPORT_PREFIX):
            kept_lines.append(line)
            continue

        try:
            candidate = json.loads(line[len(REPORT_PREFIX):])
        except (ValueError, RecursionError):
            continue

        if (
            isinstance(candidate, dict)
            and candidate.get("token") == token
            and all(key in candidate for key in REQUIRED_REPORT_FIELDS)
        ):
            report = candidate

    cleaned_stdout = "".join(kept_lines)

    if exit_code != 0:
        return VerdictCheck(False, "", cleaned_stdout)
    if report is None:
        return VerdictCheck(
            False,
            "no end-of-run report: the test process ended before pytest finished",
            cleaned_stdout,
        )
    if report["completed"] is not True:
        return VerdictCheck(
            False,
            "the test run was stopped before it finished",
            cleaned_stdout,
        )

    try:
        if report["collected"] == 0:
            return VerdictCheck(False, "no tests were collected", cleaned_stdout)
        if report["failed"] > 0:
            return VerdictCheck(
                False,
                f"{report['failed']} failed test(s) although pytest exited 0",
                cleaned_stdout,
            )
        if report["finished"] != report["collected"]:
            return VerdictCheck(
                False,
                f"{report['finished']} of {report['collected']} collected tests finished",
                cleaned_stdout,
            )
    except TypeError:
        return VerdictCheck(
            False,
            "no end-of-run report: the test process ended before pytest finished",
            cleaned_stdout,
        )

    return VerdictCheck(True, "", cleaned_stdout)
