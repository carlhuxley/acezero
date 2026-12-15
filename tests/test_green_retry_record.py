# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.language_pod import PhaseResult
from tests.test_python_language_pod import make_patch_pod, spec


def test_patch_pod_without_recorded_attempts_has_no_previous_attempt_kwargs(tmp_path):
    pod = make_patch_pod(tmp_path)
    key = str(spec(tmp_path).implementation_file)

    assert pod._previous_attempts_kwargs(key) == {}


def test_failed_green_attempt_records_unified_diff_for_cycle_two(tmp_path):
    pod = make_patch_pod(tmp_path)
    target = spec(tmp_path, cycle=2)
    key = str(spec(tmp_path).implementation_file)

    pod._record_green_attempt(
        target,
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )

    assert pod._previous_attempts_kwargs(key) == {
        "previous_attempts": [
            "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"
        ]
    }


D1 = "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"


def test_stripped_whole_file_reply_is_diffed_as_if_it_ended_with_a_newline(tmp_path):
    pod = make_patch_pod(tmp_path)
    key = str(spec(tmp_path).implementation_file)

    pod._record_green_attempt(
        spec(tmp_path, cycle=2), key,
        "def foo():\n    return 1\n", "def foo():\n    return 2",
        PhaseResult(passed=False, output="1 failed", error=None),
    )

    assert pod._previous_attempts_kwargs(key) == {"previous_attempts": [D1]}


def test_last_line_without_newline_does_not_run_into_next_diff_line(tmp_path):
    pod = make_patch_pod(tmp_path)
    key = str(spec(tmp_path).implementation_file)

    pod._record_green_attempt(
        spec(tmp_path, cycle=2), key,
        "def foo():\n    return 1", "def foo():\n    return 2",
        PhaseResult(passed=False, output="1 failed", error=None),
    )

    assert pod._previous_attempts_kwargs(key) == {"previous_attempts": [D1]}


def test_failed_green_attempts_for_cycle_two_are_kept_oldest_first(tmp_path):
    pod = make_patch_pod(tmp_path)
    target = spec(tmp_path, cycle=2)
    key = str(target.implementation_file)

    pod._record_green_attempt(
        target,
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )
    pod._record_green_attempt(
        target,
        key,
        "",
        "def foo():\n    return 99\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )

    assert pod._previous_attempts_kwargs(key) == {
        "previous_attempts": [
            "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n",
            "--- a/order.py\n+++ b/order.py\n@@ -0,0 +1,2 @@\n+def foo():\n+    return 99\n",
        ]
    }


def test_passing_green_attempt_clears_recorded_failed_attempts(tmp_path):
    pod = make_patch_pod(tmp_path)
    target = spec(tmp_path, cycle=2)
    key = str(target.implementation_file)

    pod._record_green_attempt(
        target,
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )
    pod._record_green_attempt(
        target,
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=True, output="1 passed", error=None),
    )

    assert pod._previous_attempts_kwargs(key) == {}


def test_previous_attempt_kwargs_list_mutation_does_not_change_recorded_diffs(tmp_path):
    pod = make_patch_pod(tmp_path)
    target = spec(tmp_path, cycle=2)
    key = str(target.implementation_file)
    d1 = "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"

    pod._record_green_attempt(
        target,
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )
    pod._previous_attempts_kwargs(key)["previous_attempts"].append("x")

    assert pod._previous_attempts_kwargs(key) == {"previous_attempts": [d1]}


def test_previous_attempt_kwargs_are_isolated_between_file_keys(tmp_path):
    pod = make_patch_pod(tmp_path)
    target = spec(tmp_path, cycle=2)
    key = str(target.implementation_file)

    pod._record_green_attempt(
        target,
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )

    assert pod._previous_attempts_kwargs("other.py") == {}


def test_new_cycle_clears_failed_green_attempts_for_file_key(tmp_path):
    pod = make_patch_pod(tmp_path)
    key = str(spec(tmp_path).implementation_file)

    pod._patch_mode_for_cycle(spec(tmp_path, cycle=2), "def foo():\n    return 1\n")
    pod._record_green_attempt(
        spec(tmp_path, cycle=2),
        key,
        "def foo():\n    return 1\n",
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )
    pod._patch_mode_for_cycle(spec(tmp_path, cycle=3), "def foo():\n    return 1\n")

    assert pod._previous_attempts_kwargs(key) == {}


def test_same_cycle_patch_mode_preserves_recorded_failed_attempt(tmp_path):
    pod = make_patch_pod(tmp_path)
    target = spec(tmp_path, cycle=2)
    key = str(target.implementation_file)
    implementation = "def foo():\n    return 1\n"

    pod._patch_mode_for_cycle(target, implementation)
    pod._record_green_attempt(
        target,
        key,
        implementation,
        "def foo():\n    return 2\n",
        PhaseResult(passed=False, output="1 failed", error=None),
    )
    pod._patch_mode_for_cycle(spec(tmp_path, cycle=2), implementation)

    assert pod._previous_attempts_kwargs(key) == {
        "previous_attempts": [
            "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"
        ]
    }
