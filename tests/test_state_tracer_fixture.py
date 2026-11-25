# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""StateTracer and the trace_state fixture (features/state_tracer.feature,
"Hand-written after the build"). The functions under test are defined here
with their checkpoint comments."""

import functools
import sys

import pytest

from acezero.utils.state_tracer import StateTracer


def enqueue(q, item):
    q.append(item)
    queue_length = len(q)  # state: enqueued
    return queue_length


def lock(steps):
    is_locked = False  # state: lock_check
    steps.append("after the checkpoint")
    return is_locked


def drain(q):
    total = 0
    while q:
        total += q.pop()  # state: drained_one
    # state: empty
    return total


def finish_up(log):
    log.append("done")
    # state: finished


def early_exit(flag):
    if flag:
        return "early"
    reached = True  # state: late
    return reached


def raises_before_return():
    value = 1
    if value:
        raise RuntimeError("boom")
    # state: never


@functools.wraps(enqueue)
def wrapped_enqueue(q, item):
    return enqueue(q, item)


def test_a_matching_checkpoint_passes_and_restores_the_trace_function(trace_state):
    before = sys.gettrace()
    tracer = StateTracer()
    tracer.expect(enqueue, {"enqueued": {"queue_length": 2}})

    assert enqueue([1], 2) == 2
    assert tracer.finish() is None
    assert sys.gettrace() is before
    assert tracer.observed == {"enqueued": {"queue_length": 2}}


def test_the_fixture_checks_a_checkpoint(trace_state):
    trace_state.expect(enqueue, {"enqueued": {"queue_length": 2}})

    enqueue([1], 2)

    assert trace_state.observed == {"enqueued": {"queue_length": 2}}


def test_a_diverging_checkpoint_halts_the_function_with_the_exact_message():
    tracer = StateTracer()
    tracer.expect(lock, {"lock_check": {"is_locked": True}})
    steps = []

    with pytest.raises(AssertionError) as exc_info:
        lock(steps)
    message = tracer.finish()

    assert str(exc_info.value) == "Checkpoint 'lock_check': expected is_locked=True, actual is_locked=False"
    assert steps == []
    assert message is None


def test_a_checkpoint_in_a_loop_is_checked_on_each_pass():
    tracer = StateTracer()
    tracer.expect(drain, {"drained_one": {"total": 3}})

    with pytest.raises(AssertionError) as exc_info:
        drain([1, 3])
    tracer.finish()

    # First pass: total is 3 (pops 3); second pass: 4.
    assert str(exc_info.value) == "Checkpoint 'drained_one': expected total=3, actual total=4"


def test_before_and_return_checkpoints():
    tracer = StateTracer()
    tracer.expect(drain, {"empty": {"total": 4, "q": []}})
    tracer.expect(finish_up, {"finished": {"log": ["done"]}})

    drain([1, 3])
    finish_up([])

    assert tracer.finish() is None
    assert tracer.observed == {"empty": {"total": 4, "q": []}, "finished": {"log": ["done"]}}


def test_an_unreached_checkpoint_fails_at_finish():
    tracer = StateTracer()
    tracer.expect(early_exit, {"late": {"reached": True}})

    early_exit(True)

    assert tracer.finish() == "Checkpoint 'late' was never reached"


def test_a_function_that_raises_does_not_check_its_return_checkpoint():
    tracer = StateTracer()
    tracer.expect(raises_before_return, {"never": {"value": 2}})

    with pytest.raises(RuntimeError):
        raises_before_return()

    assert tracer.finish() == "Checkpoint 'never' was never reached"


def test_a_wrapped_function_is_unwrapped():
    tracer = StateTracer()
    tracer.expect(wrapped_enqueue, {"enqueued": {"queue_length": 1}})

    wrapped_enqueue([], 1)

    assert tracer.finish() is None


def test_an_unknown_label_is_refused():
    tracer = StateTracer()

    with pytest.raises(ValueError) as exc_info:
        tracer.expect(enqueue, {"queued": {"queue_length": 1}})
    tracer.finish()

    assert str(exc_info.value) == "no checkpoint 'queued' in enqueue"


def test_observed_holds_only_the_requested_names():
    tracer = StateTracer()
    tracer.expect(enqueue, {"enqueued": {"queue_length": 1}})

    enqueue([], "item")
    tracer.finish()

    assert tracer.observed == {"enqueued": {"queue_length": 1}}
