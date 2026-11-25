# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""pytest plugin: which functions in the target files ran.

Loaded in the sandbox as `-p _ace_calltrace` by
PodmanRunner.trace_functions (features/call_trace.feature, glue). Target
files come from ACE_TRACE_FILES, os.pathsep-separated paths relative to
ACE_TRACE_ROOT (default /workspace); a code object counts when its
co_filename is exactly one of them under that root, so a target named
runner.py does not match pytest's own _pytest/runner.py. At the end of the
session it prints one line per function it saw start, sorted:

    ACE-RAN /workspace/runner.py Runner.run_a

acezero/utils/call_trace.py's functions_run reads those lines.

Hand-written (it uses sys, which ACE's import filter blocks in generated
code; as acezero/utils/state_tracer.py). It uses sys.monitoring (Python
3.12+): a PY_START callback that returns DISABLE, so each function costs
one callback, once, whether or not it is in a target file. Measured
2026-11-12 on tests/test_patcher_basename_alias.py: 6.6 s traced against
5.9 s untraced, where `python -m trace --listfuncs` ran over 120 s.
"""

import os
import sys

_TOOL_NAME = "ace-calltrace"

_targets: frozenset[str] = frozenset()
_seen: set[tuple[str, str]] = set()
_tool_id: int | None = None


def _on_start(code, instruction_offset):
    if code.co_filename in _targets:
        _seen.add((code.co_filename, code.co_qualname))
    return sys.monitoring.DISABLE


def _free_tool_id() -> int | None:
    for tool_id in (sys.monitoring.PROFILER_ID, *range(6)):
        if sys.monitoring.get_tool(tool_id) is None:
            return tool_id
    return None


def pytest_configure(config):
    global _targets, _tool_id
    monitoring = getattr(sys, "monitoring", None)
    root = os.environ.get("ACE_TRACE_ROOT", "/workspace")
    _targets = frozenset(
        os.path.join(root, target.strip("/"))
        for target in os.environ.get("ACE_TRACE_FILES", "").split(os.pathsep)
        if target.strip("/")
    )
    if monitoring is None or not _targets:
        return
    tool_id = _free_tool_id()
    if tool_id is None:
        return
    monitoring.use_tool_id(tool_id, _TOOL_NAME)
    monitoring.register_callback(tool_id, monitoring.events.PY_START, _on_start)
    monitoring.set_events(tool_id, monitoring.events.PY_START)
    _tool_id = tool_id


def pytest_unconfigure(config):
    global _tool_id
    if _tool_id is None:
        return
    monitoring = sys.monitoring
    monitoring.set_events(_tool_id, monitoring.events.NO_EVENTS)
    monitoring.register_callback(_tool_id, monitoring.events.PY_START, None)
    monitoring.free_tool_id(_tool_id)
    _tool_id = None
    # sys.__stdout__: pytest's output capture may still hold sys.stdout.
    out = sys.__stdout__
    for filename, qualname in sorted(_seen):
        out.write(f"ACE-RAN {filename} {qualname}\n")
    out.flush()
