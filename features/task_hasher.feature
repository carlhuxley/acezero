# Built via:
#   ace tdd --feature features/task_hasher.feature \
#           --impl acezero/utils/task_hasher.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# A deterministic fingerprint for a task dict: two tasks with the same
# content hash the same whatever order their keys were inserted in, and any
# difference in content gives a different hash. A core primitive: the host
# dispatcher and the isolated agent container both compute task signatures
# with it, so it lives here, importable by both, and nothing in it may
# depend on either side.
#
# 1. Pure functions (acezero/utils/task_hasher.py, stdlib only: json, hashlib,
#    math).
#    normalize_task(task) -> dict
#      A new dict equal to task with the keys of every dict, at every depth,
#      in sorted order (Python's str ordering, so "B" sorts before "a").
#      Dicts inside lists are normalized too. Lists keep their order: a list
#      is a sequence, and ["a", "b"] and ["b", "a"] are different tasks.
#      task is never modified. Allowed values: dict with str keys, list, str,
#      int, float, bool and None; nothing else. In particular a tuple, a set
#      or bytes is an error, never converted to a list or a str, so it can
#      never collide with one.
#      Errors, raised for the first problem found in a depth-first walk that
#      visits each dict's values in sorted key order, after checking all of
#      that dict's keys:
#        TypeError("task must be a dict, got <type>")   task itself is not a dict
#        TypeError("key <key!r> at <path> is <type>, not str")
#        TypeError("unsupported type <type> at <path>")
#        ValueError("non-finite float <value> at <path>")   nan, inf or -inf
#      <type> is type(value).__name__. <path> locates the value: "$" is the
#      task, a dict value appends "." + key, a list item appends "[" + index
#      + "]", e.g. "$.payload.steps[1].args". For a bad key, <path> is the
#      dict holding it.
#    canonical_json(task) -> str
#      json.dumps(normalize_task(task), separators=(",", ":"),
#      ensure_ascii=False, allow_nan=False). It must call normalize_task, so
#      every check above applies; it never re-implements them, and never
#      relies on sort_keys in place of normalize_task.
#    task_hash(task) -> str
#      hashlib.sha256(canonical_json(task).encode("utf-8")).hexdigest(): 64
#      lowercase hex characters. It must call canonical_json.
#    Types stay distinct: 1, 1.0, True, "1" and None all hash differently.
#
# Not here:
# - Ignoring fields (e.g. a job_id that differs between otherwise identical
#   tasks). Callers pass the dict they want fingerprinted.
# - Sorting lists, or treating them as sets.
# - Any wiring into the dispatcher or the container, and signing itself:
#   this module only produces the digest.
#
# Testing strategy:
# - tests/test_task_hasher.py imports only acezero.utils.task_hasher, with one
#   plain from-import (no importlib, no hasattr checks). It must never import
#   acezero.agents.*, acezero.playbook.* or acezero.audit.*.
# - TASK below is a module-level constant; build each case from it, or write
#   the literal the row gives. Every row of an outline is its own test or
#   parametrize case.
# - Assert exact strings and digests, and pytest.raises with match= on the
#   exact message (re.escape it).
#
# TASK:
#   {"job_id": "j-1", "workspace_id": "ws-123",
#    "payload": {"module": "worker_agent.py", "retries": 2,
#                "options": {"verbose": True, "tags": ["b", "a"]}}}
#
# Import as:
#   from acezero.utils.task_hasher import canonical_json, normalize_task, task_hash

Feature: Deterministic task hashing
  As the job queue
  I want a task's hash to depend only on its content
  So that the same task always gets the same fingerprint, whatever order its keys were built in

  Scenario: A task hashes to the SHA-256 of its canonical JSON
    When canonical_json(TASK) and task_hash(TASK) are called
    Then canonical_json gives '{"job_id":"j-1","payload":{"module":"worker_agent.py","options":{"tags":["b","a"],"verbose":true},"retries":2},"workspace_id":"ws-123"}'
    And task_hash gives "1eb3aab107c80fd15724ca5d28285821c2e0d333e89ed31a821de25971b83076"

  Scenario: Key insertion order never changes the hash, at any depth
    Given TASK rebuilt with its top-level keys, its payload's keys and its options' keys each inserted in reverse order
    When task_hash is called on both
    Then both give "1eb3aab107c80fd15724ca5d28285821c2e0d333e89ed31a821de25971b83076"
    And normalize_task of each gives dicts whose keys, at every level, are in the same sorted order

  Scenario: normalize_task sorts every dict and leaves the input untouched
    When normalize_task(TASK) is called
    Then list(result) is ["job_id", "payload", "workspace_id"]
    And list(result["payload"]) is ["module", "options", "retries"]
    And list(result["payload"]["options"]) is ["tags", "verbose"]
    And result["payload"]["options"]["tags"] is ["b", "a"]
    And TASK still has its original key order and is equal to a deep copy taken before the call
    And result["payload"] is not TASK["payload"]

  Scenario Outline: Canonical form of nested structures
    When canonical_json(<task>) is called
    Then it gives '<canonical>'
    And task_hash gives "<digest>"

    Examples:
      | task                       | canonical                  | digest                                                           |
      | {}                         | {}                         | 44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a |
      | {"tags": ["a", "b"]}       | {"tags":["a","b"]}         | 5272f2592556de40109bea7c48aacc8ea045e66e0bf88a0f42a209f49bcd7578 |
      | {"tags": ["b", "a"]}       | {"tags":["b","a"]}         | b4b48c25efc8fb665cb25a9f8af2b56fbf0ec7dab2a54c91a91b0febf7bb6741 |
      | {"steps": [{"b": 1, "a": 2}]} | {"steps":[{"a":2,"b":1}]} | 063b71869e5f08bc66f2196b03afd728d82ca71408152d8778a4b7b857524522 |
      | {"a": 1, "B": 2}           | {"B":2,"a":1}              | 1b16a30c88c01fbb4fcc0385bd01a0dc71c997ffacff6ebefe8f1f529eba16d9 |
      | {"name": "café"}           | {"name":"café"}            | 645fa443126a8954fc6d871912b8fc67bc2ee8feae417efe55546251962ca74d |

  Scenario Outline: Values of different types never collide
    When task_hash({"n": <value>}) is called
    Then it gives "<digest>"

    Examples:
      | value | digest                                                           |
      | 1     | 2bfd14f43d17fc7cea24e0917a8879b4b2f880b8baeec1b9d90fbaad655e71bd |
      | 1.0   | 3b6b06ecd1c968c8e738e0f11c4bb361fca80a9a694de22fe66a05286afbd081 |
      | True  | 61ef44a6f4a056c995e96ea51b87949f11dbcf19ad48b750a24cfbc1e6453e0b |
      | None  | 5b4da02351c1c20974b216a5e3a4edb59ac51cbda6be3e9d82952b4f5beea463 |
      | "1"   | 1a2613ec93fa82b8b76d7decf6f493cff9bdf9999208caa30deb11440c1f8b43 |

  Scenario Outline: Anything that is not plain JSON data is refused
    When normalize_task, canonical_json and task_hash are each called on <task>
    Then each raises <error> with the message "<message>"

    Examples:
      | task                                          | error      | message                                       |
      | ["not", "a", "dict"]                          | TypeError  | task must be a dict, got list                 |
      | None                                          | TypeError  | task must be a dict, got NoneType             |
      | {"payload": {1: "x"}}                         | TypeError  | key 1 at $.payload is int, not str            |
      | {"payload": {("a",): "x"}}                    | TypeError  | key ('a',) at $.payload is tuple, not str     |
      | {"args": ("a", "b")}                          | TypeError  | unsupported type tuple at $.args              |
      | {"payload": {"tags": {"a", "b"}}}             | TypeError  | unsupported type set at $.payload.tags        |
      | {"payload": {"steps": [{}, {"blob": b"x"}]}}  | TypeError  | unsupported type bytes at $.payload.steps[1].blob |
      | {"timeout": float("nan")}                     | ValueError | non-finite float nan at $.timeout             |
      | {"limits": [1.5, float("inf")]}               | ValueError | non-finite float inf at $.limits[1]           |
      | {"limits": {"low": float("-inf")}}            | ValueError | non-finite float -inf at $.limits.low         |

  Scenario: The first problem in sorted key order is the one reported
    Given the task {"z": ("t",), "a": {"m": b"x"}, 2: "k"}
    When normalize_task is called on it
    Then it raises TypeError with the message "key 2 at $ is int, not str"
    And with the 2 key removed it raises TypeError with the message "unsupported type bytes at $.a.m"
