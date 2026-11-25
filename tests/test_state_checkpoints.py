# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/state_checkpoints.py (features/state_tracer.feature)."""

import pytest

from acezero.utils.state_checkpoints import check_state, find_checkpoints


def test_find_checkpoints_finds_inline_enqueued_state():
    source = (
        "def enqueue(q, item):\n"
        "    q.append(item)\n"
        "    queue_length = len(q)  # state: enqueued\n"
        "    return queue_length\n"
    )
    assert find_checkpoints(source, 10) == {"enqueued": ("after", 12)}


def test_find_checkpoints_locates_standalone_comment_before_next_code_line():
    source = (
        "def enqueue(q, item):\n"
        "    q.append(item)\n"
        "    # state: appended\n"
        "\n"
        "    return len(q)\n"
    )
    assert find_checkpoints(source, 10) == {"appended": ("before", 14)}


def test_find_checkpoints_marks_trailing_standalone_comment_as_return():
    source = "def enqueue(q, item):\n    q.append(item)\n    # state: done\n"
    assert find_checkpoints(source, 10) == {"done": ("return", 12)}


def test_find_checkpoints_finds_multiple_inline_enqueue_states():
    source = (
        "def enqueue(q, item):\n"
        "    q.append(item)  #state:appended\n"
        "    n = len(q)  # state: counted\n"
        "    return n\n"
    )
    assert find_checkpoints(source, 10) == {
        "appended": ("after", 11),
        "counted": ("after", 12),
    }


def test_find_checkpoints_ignores_non_state_comment_after_enqueue():
    source = (
        "def enqueue(q, item):\n"
        "    q.append(item)  # just a comment\n"
        "    return len(q)\n"
    )
    assert find_checkpoints(source, 10) == {}


def test_find_checkpoints_finds_inline_state_in_indented_method_source():
    source = "    def push(self, item):\n        self.items.append(item)  # state: pushed\n"
    assert find_checkpoints(source, 30) == {"pushed": ("after", 31)}


def test_find_checkpoints_ignores_state_text_in_string_but_finds_real_comment():
    source = 'def f():\n    s = "# state: fake"\n    return s  # state: real\n'
    assert find_checkpoints(source, 1) == {"real": ("after", 3)}


def test_find_checkpoints_rejects_duplicate_labels_with_exact_lines():
    source = "def f():\n    a = 1  # state: same\n    b = 2\n    c = 3  # state: same\n"
    with pytest.raises(ValueError) as exc_info:
        find_checkpoints(source, 1)

    assert str(exc_info.value) == "duplicate checkpoint 'same' on lines 2 and 4"


def test_find_checkpoints_rejects_hyphenated_label_with_exact_line():
    source = "def f():\n    a = 1  # state: my-label\n"
    with pytest.raises(ValueError) as exc_info:
        find_checkpoints(source, 1)

    assert str(exc_info.value) == "invalid checkpoint label 'my-label' on line 2"


def test_find_checkpoints_rejects_label_with_spaces_with_exact_line():
    source = "def f():\n    a = 1  # state: two words\n"
    with pytest.raises(ValueError) as exc_info:
        find_checkpoints(source, 1)

    assert str(exc_info.value) == "invalid checkpoint label 'two words' on line 2"


def test_find_checkpoints_rejects_empty_label_with_exact_line():
    source = "def f():\n    a = 1  # state:\n"
    with pytest.raises(ValueError) as exc_info:
        find_checkpoints(source, 1)

    assert str(exc_info.value) == "invalid checkpoint label '' on line 2"


def test_check_state_returns_only_the_matching_queue_length():
    assert check_state(
        "enqueued",
        {"queue_length": 2},
        {"queue_length": 2, "q": [1, 2], "item": 2},
    ) == {"queue_length": 2}


def test_check_state_rejects_mismatched_lock_with_exact_message():
    with pytest.raises(AssertionError) as exc_info:
        check_state("lock_check", {"is_locked": True}, {"is_locked": False})

    assert str(exc_info.value) == (
        "Checkpoint 'lock_check': expected is_locked=True, actual is_locked=False"
    )


def test_check_state_rejects_unset_expected_lock_with_exact_message():
    with pytest.raises(AssertionError) as exc_info:
        check_state("lock_check", {"is_locked": True}, {"other": 1})

    assert str(exc_info.value) == (
        "Checkpoint 'lock_check': expected is_locked=True, but is_locked is not set"
    )


def test_check_state_rejects_mismatched_owner_with_exact_message():
    with pytest.raises(AssertionError) as exc_info:
        check_state("lock_check", {"owner": "abc"}, {"owner": "abd"})

    assert str(exc_info.value) == "Checkpoint 'lock_check': expected owner='abc', actual owner='abd'"


def test_check_state_reports_first_mismatch_in_expected_order():
    with pytest.raises(AssertionError) as exc_info:
        check_state(
            "lock_check",
            {"is_locked": True, "owner": "abc"},
            {"is_locked": False, "owner": "x"},
        )

    assert str(exc_info.value) == (
        "Checkpoint 'lock_check': expected is_locked=True, actual is_locked=False"
    )


def test_check_state_reads_only_requested_name_from_fifty_name_recording_mapping():
    class RecordingMapping:
        def __init__(self, values):
            self.values = values
            self.calls = []

        def __contains__(self, key):
            self.calls.append(("__contains__", key))
            return key in self.values

        def __getitem__(self, key):
            self.calls.append(("__getitem__", key))
            return self.values[key]

        def __iter__(self):
            self.calls.append(("__iter__",))
            return iter(self.values)

        def __len__(self):
            self.calls.append(("__len__",))
            return len(self.values)

    values = {f"name_{index}": index for index in range(49)}
    values["payload_hash"] = "abc"
    local_vars = RecordingMapping(values)

    assert check_state("processing", {"payload_hash": "abc"}, local_vars) == {
        "payload_hash": "abc"
    }
    assert local_vars.calls == [
        ("__contains__", "payload_hash"),
        ("__getitem__", "payload_hash"),
    ]


# --- Hand-written: cases outside the spec's examples ---


@pytest.mark.parametrize(
    ("source", "message"),
    [
        (
            "def f():\n    a = 1  # state: same\n    b = 2  # state: same\n",
            "duplicate checkpoint 'same' on lines 41 and 42",
        ),
        ("def f():\n    a = 1  # state: my-label\n", "invalid checkpoint label 'my-label' on line 41"),
    ],
)
def test_error_lines_are_file_lines(source, message):
    with pytest.raises(ValueError) as exc_info:
        find_checkpoints(source, 40)

    assert str(exc_info.value) == message


def test_a_standalone_checkpoint_skips_comment_lines_and_blank_lines():
    source = "def f():\n    # state: start\n    # a note\n\n    x = 1\n    return x\n"

    assert find_checkpoints(source, 1) == {"start": ("before", 5)}


def test_a_line_inside_a_string_is_not_the_next_line_of_code():
    # The docstring's lines are one token starting on line 3, so the
    # checkpoint is before line 3, not before its "# looks like a comment".
    source = 'def f():\n    # state: start\n    """Doc.\n    # looks like a comment\n    """\n'

    assert find_checkpoints(source, 1) == {"start": ("before", 3)}


def test_the_observed_values_are_the_locals():
    assert check_state("c", {"flag": 1}, {"flag": True}) == {"flag": True}
