# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Deterministic task hashing: the same task content always gives the same
SHA-256 digest, whatever order its keys were inserted in.

Spec: features/task_hasher.feature. Pure and stdlib only; the host
dispatcher and the agent container both import it.
"""

import hashlib
import json
import math

# Exact types, never isinstance: a subclass (IntEnum, OrderedDict, a str
# subclass) may serialize like its base and so collide with it.
SCALAR_TYPES = (str, int, float, bool, type(None))


def _normalize(value, path):
    kind = type(value)
    if kind is dict:
        for key in value:
            if type(key) is not str:
                raise TypeError(f"key {key!r} at {path} is {type(key).__name__}, not str")
        return {key: _normalize(value[key], f"{path}.{key}") for key in sorted(value)}
    if kind is list:
        return [_normalize(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if kind not in SCALAR_TYPES:
        raise TypeError(f"unsupported type {kind.__name__} at {path}")
    if kind is float and not math.isfinite(value):
        raise ValueError(f"non-finite float {value} at {path}")
    return value


def normalize_task(task):
    """A new dict equal to task with every dict's keys sorted, at every depth.

    Only plain JSON data is allowed; the first problem in a depth-first walk
    (each dict's keys checked before its values, in sorted key order) raises.
    """
    if type(task) is not dict:
        raise TypeError(f"task must be a dict, got {type(task).__name__}")
    return _normalize(task, "$")


def canonical_json(task):
    """The compact JSON of normalize_task(task)."""
    return json.dumps(
        normalize_task(task), separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def task_hash(task):
    """The SHA-256 hex digest of canonical_json(task)."""
    return hashlib.sha256(canonical_json(task).encode("utf-8")).hexdigest()
