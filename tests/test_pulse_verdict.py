# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.pulse_verdict import VerdictCheck, check_pulse


def test_clean_matching_report_is_removed_from_stdout():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    assert check_pulse(
        0,
        "test_a.py::test_a PASSED\n" + ok + "2 passed\n",
        "tok",
    ) == VerdictCheck(
        passed=True,
        reason="",
        stdout="test_a.py::test_a PASSED\n2 passed\n",
    )


def test_nonzero_exit_removes_matching_report_even_with_failure_output():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    assert check_pulse(1, "F\n" + ok, "tok") == VerdictCheck(
        passed=False,
        reason="",
        stdout="F\n",
    )


def test_missing_end_of_run_report_marks_pulse_incomplete():
    check = check_pulse(0, "test_a.py::test_a FAILED\n", "tok")

    assert check.passed is False
    assert check.reason == "no end-of-run report: the test process ended before pytest finished"
    assert check.stdout == "test_a.py::test_a FAILED\n"


def test_wrong_token_report_is_removed_but_does_not_pass():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    assert check_pulse(
        0,
        ok.replace('"tok"', '"other"'),
        "tok",
    ) == VerdictCheck(
        passed=False,
        reason="no end-of-run report: the test process ended before pytest finished",
        stdout="",
    )


def test_non_json_verdict_line_is_removed_but_does_not_pass():
    assert check_pulse(
        0,
        "ACE-VERDICT not json\n",
        "tok",
    ) == VerdictCheck(
        passed=False,
        reason="no end-of-run report: the test process ended before pytest finished",
        stdout="",
    )


def test_last_matching_report_with_failed_test_fails_pulse():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    check = check_pulse(
        0,
        ok + ok.replace('"failed": 0', '"failed": 1'),
        "tok",
    )

    assert check.passed is False
    assert check.reason == "1 failed test(s) although pytest exited 0"
    assert check.stdout == ""


def test_report_missing_failed_field_is_treated_as_absent():
    check = check_pulse(
        0,
        'ACE-VERDICT {"token": "tok", "collected": 1, "finished": 1, "completed": true}\n',
        "tok",
    )

    assert check.reason == "no end-of-run report: the test process ended before pytest finished"


def test_incomplete_report_rejects_stopped_test_run():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )

    check = check_pulse(0, ok.replace('"completed": true', '"completed": false'), "tok")

    assert check.passed is False
    assert check.reason == "the test run was stopped before it finished"


def test_zero_collected_tests_fails_pulse():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    check = check_pulse(
        0,
        ok.replace('"collected": 2', '"collected": 0'),
        "tok",
    )

    assert check.passed is False
    assert check.reason == "no tests were collected"


def test_two_failed_tests_fail_even_when_pytest_exits_zero():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    check = check_pulse(0, ok.replace('"failed": 0', '"failed": 2'), "tok")

    assert check.passed is False
    assert check.reason == "2 failed test(s) although pytest exited 0"


def test_unfinished_collected_test_fails_pulse():
    report = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 1, '
        '"failed": 0, "completed": true}\n'
    )

    check = check_pulse(0, report, "tok")

    assert check.passed is False
    assert check.reason == "1 of 2 collected tests finished"


def test_stopped_run_reason_takes_precedence_over_failed_count():
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )
    report = ok.replace('"completed": true', '"completed": false').replace(
        '"failed": 0', '"failed": 1'
    )

    check = check_pulse(0, report, "tok")

    assert check.reason == "the test run was stopped before it finished"


def test_crlf_and_surrounding_text_are_preserved_while_report_is_removed():
    from acezero.utils.pulse_verdict import REPORT_PREFIX

    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, '
        '"failed": 0, "completed": true}\n'
    )

    assert check_pulse(0, "a\r\n" + ok + "b", "tok").stdout == "a\r\nb"
    assert REPORT_PREFIX == "ACE-VERDICT "
