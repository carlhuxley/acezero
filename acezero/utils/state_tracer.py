# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""StateTracer: checks named state checkpoints while the code under test runs,
under sys.settrace. The trace_state fixture in tests/conftest.py yields one.

Spec: features/state_tracer.feature ("Hand-written after the build"):
ACE's import filter blocks sys, so this glue is written by hand around the
pure acezero/utils/state_checkpoints.py.
"""

import inspect
import sys

from acezero.utils.state_checkpoints import check_state, find_checkpoints


class StateTracer:
    """Checks the state checkpoints `expect` registers while the test
    runs; `finish` reports any expected checkpoint that was never
    reached."""

    def __init__(self):
        """A tracer that watches nothing until `expect` is called."""
        # label -> the requested names' values the last time it was checked.
        self.observed = {}
        self.failed = False
        self._watched = {}  # code object -> [(label, when, line, expected)]
        self._labels = []  # every expected label, in expect order
        self._reached = set()
        self._previous = None
        self._installed = False

    def expect(self, func, checkpoints):
        """Check func's checkpoints {label: {name: value}} each time func
        runs past them, from now until the test ends."""
        func = inspect.unwrap(func)
        lines, first_lineno = inspect.getsourcelines(func)
        found = find_checkpoints("".join(lines), first_lineno)
        for label in checkpoints:
            if label not in found:
                raise ValueError(f"no checkpoint {label!r} in {func.__name__}")
        entries = self._watched.setdefault(func.__code__, [])
        for label, expected in checkpoints.items():
            when, line = found[label]
            entries.append((label, when, line, expected))
            self._labels.append(label)
        if not self._installed:
            self._previous = sys.gettrace()
            sys.settrace(self._global_trace)
            self._installed = True

    def finish(self):
        """Restore the previous trace function. Returns the failure message
        for the first expected checkpoint never reached, or None (also when
        the test already failed on a checkpoint)."""
        if self._installed:
            sys.settrace(self._previous)
            self._installed = False
        if self.failed:
            return None
        for label in self._labels:
            if label not in self._reached:
                return f"Checkpoint {label!r} was never reached"
        return None

    def _global_trace(self, frame, event, arg):
        # Called on each 'call'; None leaves every other function untraced.
        entries = self._watched.get(frame.f_code)
        if entries is None:
            return None
        previous_line = None
        raising = False

        def local_trace(frame, event, arg):
            nonlocal previous_line, raising
            if event == "line":
                raising = False
                for label, when, line, expected in entries:
                    # "after": a new event in this frame means its line ran.
                    if (when == "after" and previous_line == line) or (
                        when == "before" and frame.f_lineno == line
                    ):
                        self._check(label, expected, frame)
                previous_line = frame.f_lineno
            elif event == "exception":
                raising = True
            elif event == "return" and not raising:
                for label, when, line, expected in entries:
                    if (when == "after" and previous_line == line) or when == "return":
                        self._check(label, expected, frame)
            return local_trace

        return local_trace

    def _check(self, label, expected, frame):
        # An AssertionError raised here propagates from the traced line and
        # halts the function; CPython then removes the trace function.
        try:
            self.observed[label] = check_state(label, expected, frame.f_locals)
        except AssertionError:
            self.failed = True
            raise
        self._reached.add(label)
