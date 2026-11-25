# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/task_hasher.py (features/task_hasher.feature).

Stdlib only: never import acezero.agents.*, acezero.playbook.* or acezero.audit.*.
"""

import re
from collections import OrderedDict, namedtuple
from copy import deepcopy
from decimal import Decimal
from enum import IntEnum

import pytest

from acezero.utils.task_hasher import canonical_json, normalize_task, task_hash

TASK = {
    "job_id": "j-1",
    "workspace_id": "ws-123",
    "payload": {
        "module": "worker_agent.py",
        "retries": 2,
        "options": {"verbose": True, "tags": ["b", "a"]},
    },
}
TASK_CANONICAL = (
    '{"job_id":"j-1","payload":{"module":"worker_agent.py",'
    '"options":{"tags":["b","a"],"verbose":true},"retries":2},"workspace_id":"ws-123"}'
)
TASK_DIGEST = "1eb3aab107c80fd15724ca5d28285821c2e0d333e89ed31a821de25971b83076"
ENTRY_POINTS = [normalize_task, canonical_json, task_hash]


def reversed_keys(value):
    """value with every dict's keys inserted in reverse order."""
    if isinstance(value, dict):
        return {key: reversed_keys(value[key]) for key in reversed(list(value))}
    return value


def key_orders(value):
    """The key order of every dict in value, depth first."""
    if isinstance(value, dict):
        return [list(value)] + [order for v in value.values() for order in key_orders(v)]
    return []


def exactly(message):
    return f"^{re.escape(message)}$"


def test_a_task_hashes_to_the_sha256_of_its_canonical_json():
    assert canonical_json(TASK) == TASK_CANONICAL
    assert task_hash(TASK) == TASK_DIGEST


def test_key_insertion_order_never_changes_the_hash_at_any_depth():
    rebuilt = reversed_keys(TASK)
    assert key_orders(rebuilt) != key_orders(TASK)

    assert task_hash(TASK) == task_hash(rebuilt) == TASK_DIGEST
    assert key_orders(normalize_task(TASK)) == key_orders(normalize_task(rebuilt))
    assert key_orders(normalize_task(TASK)) == [
        ["job_id", "payload", "workspace_id"],
        ["module", "options", "retries"],
        ["tags", "verbose"],
    ]


def test_normalize_task_sorts_every_dict_and_leaves_the_input_untouched():
    before = deepcopy(TASK)
    before_orders = key_orders(TASK)

    result = normalize_task(TASK)

    assert list(result) == ["job_id", "payload", "workspace_id"]
    assert list(result["payload"]) == ["module", "options", "retries"]
    assert list(result["payload"]["options"]) == ["tags", "verbose"]
    assert result["payload"]["options"]["tags"] == ["b", "a"]
    assert TASK == before
    assert key_orders(TASK) == before_orders
    assert result["payload"] is not TASK["payload"]


@pytest.mark.parametrize(
    ("task", "canonical", "digest"),
    [
        ({}, "{}", "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"),
        (
            {"tags": ["a", "b"]},
            '{"tags":["a","b"]}',
            "5272f2592556de40109bea7c48aacc8ea045e66e0bf88a0f42a209f49bcd7578",
        ),
        (
            {"tags": ["b", "a"]},
            '{"tags":["b","a"]}',
            "b4b48c25efc8fb665cb25a9f8af2b56fbf0ec7dab2a54c91a91b0febf7bb6741",
        ),
        (
            {"steps": [{"b": 1, "a": 2}]},
            '{"steps":[{"a":2,"b":1}]}',
            "063b71869e5f08bc66f2196b03afd728d82ca71408152d8778a4b7b857524522",
        ),
        (
            {"a": 1, "B": 2},
            '{"B":2,"a":1}',
            "1b16a30c88c01fbb4fcc0385bd01a0dc71c997ffacff6ebefe8f1f529eba16d9",
        ),
        (
            {"name": "café"},
            '{"name":"café"}',
            "645fa443126a8954fc6d871912b8fc67bc2ee8feae417efe55546251962ca74d",
        ),
    ],
)
def test_canonical_form_of_nested_structures(task, canonical, digest):
    assert canonical_json(task) == canonical
    assert task_hash(task) == digest


@pytest.mark.parametrize(
    ("value", "digest"),
    [
        (1, "2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd"),
        (1.0, "3b6b06ecd1c968c8e738e0f11c4bb361fca80a9a694de22fe66a05286afbd081"),
        (True, "61ef44a6f4a056c995e96ea51b87949f11dbcf19ad48b750a24cfbc1e6453e0b"),
        (None, "5b4da02351c1c20974b216a5e3a4edb59ac51cbda6be3e9d82952b4f5beea463"),
        ("1", "1a2613ec93fa82b8b76d7decf6f493cff9bdf9999208caa30deb11440c1f8b43"),
    ],
)
def test_values_of_different_types_never_collide(value, digest):
    assert task_hash({"n": value}) == digest


@pytest.mark.parametrize("entry_point", ENTRY_POINTS)
@pytest.mark.parametrize(
    ("task", "error", "message"),
    [
        (["not", "a", "dict"], TypeError, "task must be a dict, got list"),
        (None, TypeError, "task must be a dict, got NoneType"),
        ({"payload": {1: "x"}}, TypeError, "key 1 at $.payload is int, not str"),
        ({"payload": {("a",): "x"}}, TypeError, "key ('a',) at $.payload is tuple, not str"),
        ({"args": ("a", "b")}, TypeError, "unsupported type tuple at $.args"),
        ({"payload": {"tags": {"a", "b"}}}, TypeError, "unsupported type set at $.payload.tags"),
        (
            {"payload": {"steps": [{}, {"blob": b"x"}]}},
            TypeError,
            "unsupported type bytes at $.payload.steps[1].blob",
        ),
        ({"timeout": float("nan")}, ValueError, "non-finite float nan at $.timeout"),
        ({"limits": [1.5, float("inf")]}, ValueError, "non-finite float inf at $.limits[1]"),
        ({"limits": {"low": float("-inf")}}, ValueError, "non-finite float -inf at $.limits.low"),
    ],
)
def test_anything_that_is_not_plain_json_data_is_refused(entry_point, task, error, message):
    with pytest.raises(error, match=exactly(message)):
        entry_point(task)


def test_the_first_problem_in_sorted_key_order_is_the_one_reported():
    task = {"z": ("t",), "a": {"m": b"x"}, 2: "k"}

    with pytest.raises(TypeError, match=exactly("key 2 at $ is int, not str")):
        normalize_task(task)

    del task[2]
    with pytest.raises(TypeError, match=exactly("unsupported type bytes at $.a.m")):
        normalize_task(task)


# --- Hand-written: the allow-list the scenarios do not enumerate ---


class Level(IntEnum):
    ONE = 1


class Name(str):
    pass


Point = namedtuple("Point", "x")


@pytest.mark.parametrize("entry_point", ENTRY_POINTS)
@pytest.mark.parametrize(
    ("value", "type_name"),
    [
        (object(), "object"),
        (Decimal("1"), "Decimal"),
        (frozenset(), "frozenset"),
        (bytearray(b"x"), "bytearray"),
        (Point(1), "Point"),
        # Subclasses serialize like their base, so they would collide with it.
        (Level.ONE, "Level"),
        (Name("x"), "Name"),
        (OrderedDict(), "OrderedDict"),
    ],
)
def test_only_the_listed_types_are_allowed(entry_point, value, type_name):
    with pytest.raises(TypeError, match=exactly(f"unsupported type {type_name} at $.v")):
        entry_point({"v": value})


def test_a_task_that_is_a_dict_subclass_is_refused():
    with pytest.raises(TypeError, match=exactly("task must be a dict, got OrderedDict")):
        normalize_task(OrderedDict(TASK))


def test_a_bad_key_is_shown_by_its_repr():
    with pytest.raises(TypeError, match=exactly("key 'k' at $ is Name, not str")):
        normalize_task({Name("k"): 1})
