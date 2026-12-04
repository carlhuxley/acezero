# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""pytest plugin: an end-of-run report the host checks before it accepts a pass.

Loaded in the sandbox as `-p _ace_verdict` by PodmanRunner.send_pulse
(features/pulse_isolation.feature, [R6]-[R7]). At the very end of the run
it prints one line to the real stdout:

    ACE-VERDICT {"token": "...", "collected": 3, "finished": 3, "failed": 0, "completed": true}

acezero/utils/pulse_verdict.py's check_pulse reads it
(features/pulse_verdict.feature). The token comes from ACE_VERDICT_TOKEN,
which the plugin removes from os.environ before any test module is
imported. That keeps it out of easy reach, but code in the same process can
still find it: the report stops accidental and plausible false passes
(os._exit, pytest.exit), not code written to forge one.

Hand-written: it uses os and sys, which ACE's import filter blocks in
generated code (as acezero/harness/ace_calltrace.py).
"""

import json
import os
import sys

import pytest

_token: str | None = None
_collected = 0
_finished: set[str] = set()
_failed: set[str] = set()
_completed = False


def pytest_configure(config):
    global _token
    _token = os.environ.pop("ACE_VERDICT_TOKEN", None)


def pytest_collection_finish(session):
    global _collected
    _collected = len(session.items)


def pytest_runtest_logreport(report):
    if report.failed:
        _failed.add(report.nodeid)
    if report.when == "teardown":
        _finished.add(report.nodeid)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtestloop(session):
    global _completed
    outcome = yield
    _completed = outcome.excinfo is None


def pytest_unconfigure(config):
    if _token is None:
        return
    report = {
        "token": _token,
        "collected": _collected,
        "finished": len(_finished),
        "failed": len(_failed),
        "completed": _completed,
    }
    # sys.__stdout__: pytest's output capture may still hold sys.stdout.
    out = sys.__stdout__
    out.write("ACE-VERDICT " + json.dumps(report) + "\n")
    out.flush()
