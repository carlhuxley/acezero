# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Named state checkpoints: "# state: <label>" comments in the code under
test, and the check of a frame's locals against a test's expected state.

Spec: features/state_tracer.feature. Pure and stdlib only (never sys);
acezero/utils/state_tracer.py's StateTracer runs them under sys.settrace.
"""

import io
import re
import tokenize

_CHECKPOINT = re.compile(r"#\s*state:\s*(.*?)\s*$")
_NOT_CODE = frozenset({
    tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE,
    tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER,
})


def find_checkpoints(source, first_lineno):
    """{label: (when, line)} for each "# state: <label>" comment in one
    function's source, in source order; lines are file lines, counting
    source's first line as first_lineno. when is "after" (the comment
    follows code on its line), "before" (alone; line is the next line of
    code) or "return" (alone, with no code after it)."""
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    code_rows = sorted({token.start[0] for token in tokens if token.type not in _NOT_CODE})
    checkpoints = {}
    seen_on = {}
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        match = _CHECKPOINT.match(token.string)
        if not match:
            continue
        label = match.group(1)
        row = token.start[0]
        line = first_lineno + row - 1
        if not label.isidentifier():
            raise ValueError(f"invalid checkpoint label {label!r} on line {line}")
        if label in seen_on:
            raise ValueError(f"duplicate checkpoint {label!r} on lines {seen_on[label]} and {line}")
        seen_on[label] = line
        if row in code_rows:
            checkpoints[label] = ("after", line)
            continue
        later = [code_row for code_row in code_rows if code_row > row]
        if later:
            checkpoints[label] = ("before", first_lineno + later[0] - 1)
        else:
            checkpoints[label] = ("return", line)
    return checkpoints


def check_state(label, expected, local_vars):
    """{name: value} from local_vars for exactly the names in expected, when
    each equals its expected value; otherwise AssertionError for the first
    that differs or is not set. Reads only those names, never iterating or
    copying local_vars (a frame's f_locals)."""
    observed = {}
    for name, value in expected.items():
        if name not in local_vars:
            raise AssertionError(
                f"Checkpoint {label!r}: expected {name}={value!r}, but {name} is not set"
            )
        actual = local_vars[name]
        if actual != value:
            raise AssertionError(
                f"Checkpoint {label!r}: expected {name}={value!r}, actual {name}={actual!r}"
            )
        observed[name] = actual
    return observed
