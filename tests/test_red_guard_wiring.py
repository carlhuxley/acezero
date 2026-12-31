# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""RED-guard glue (features/red_guard.feature, "Hand-written after the
build"): PythonLanguagePod.run_red applies check_red before the pulse, the
RED prompt asks for a test even when the code already passes it, and
CYCLE_COMPLETED records why each GREEN attempt failed (attempt_errors).
Also features/red_append.feature's glue: run_red appends a reply that holds
only the new test, and the RED prompt asks for just that.

Hand-written: ACE's sandbox cannot import the pod, WorkerAgent or the audit
store. Mocked worker and orchestrator; a real SQLite audit DB for the query.
"""

import sqlite3
from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod, _test_source
from acezero.agents.tdd_cycle_runner import TDDCycleRunner, attempt_error
from acezero.agents.worker_agent import WorkerAgent
from acezero.audit.local_client import LocalAuditClient
from acezero.audit.schemas import AuditEventType

EXISTING = (
    "from add import add\n\n\n"
    "def test_a():\n    assert add(1, 2) == 3\n\n\n"
    "class TestAdd:\n    def test_zero(self):\n        assert add(0, 0) == 0\n"
)
TEST_B = "\n\ndef test_b():\n    assert add(2, 2) == 4\n"


def _spec(tmp_path, existing=EXISTING):
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    test_file = tmp_path / "tests" / "test_add.py"
    if existing is not None:
        test_file.write_text(existing)
    return PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=2,
    )


def _pod(tmp_path, reply, pulse=None):
    worker = MagicMock()
    worker.generate_test.return_value = reply
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse or PhaseResult(
        passed=False, output="FAILED tests/test_add.py::test_b - assert 0 == 4"
    )
    return PythonLanguagePod(worker, tmp_path, orchestrator), orchestrator


# -- run_red -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "errors"),
    [
        (EXISTING, "no new test"),
        (
            EXISTING.replace("add(1, 2) == 3", "add(1, 2) == 4") + TEST_B,
            "changed existing tests: test_a",
        ),
        (
            EXISTING.replace("    def test_zero", "    @pytest.mark.skip\n    def test_zero")
            + TEST_B,
            "changed existing tests: TestAdd.test_zero",
        ),
        (
            EXISTING + TEST_B + TEST_B.replace("test_b", "test_c"),
            "more than one new test: test_b, test_c",
        ),
    ],
)
def test_a_rewrite_the_guard_rejects_is_never_pulsed_or_written(tmp_path, reply, errors):
    pod, orchestrator = _pod(tmp_path, reply)
    spec = _spec(tmp_path)

    result = pod.run_red(spec)

    assert result.passed is False
    assert result.output == ""
    assert result.error == (
        f"RED_INVALID: {errors} -- keep every existing test unchanged and append exactly one new test"
    )
    orchestrator.pulse.assert_not_called()
    assert spec.test_file.read_text() == EXISTING


def test_a_reply_missing_an_existing_test_cannot_drop_it(tmp_path):
    # Not every existing test is in the reply, so it is appended
    # (red_append); the class it repeats is then a duplicate.
    pod, orchestrator = _pod(
        tmp_path, EXISTING.replace("def test_a():\n    assert add(1, 2) == 3\n", "") + TEST_B
    )
    spec = _spec(tmp_path)

    result = pod.run_red(spec)

    assert result.error.startswith("RED_INVALID: duplicate tests: TestAdd.test_zero -- ")
    orchestrator.pulse.assert_not_called()
    assert spec.test_file.read_text() == EXISTING


def test_a_reply_of_only_the_new_test_is_appended_pulsed_and_written(tmp_path):
    pod, orchestrator = _pod(tmp_path, "import math\n\n\ndef test_b():\n    assert add(2, 2) == math.isqrt(16)")
    spec = _spec(tmp_path)

    result = pod.run_red(spec)

    expected = (
        EXISTING.replace("from add import add\n", "from add import add\nimport math\n")
        + "\n\ndef test_b():\n    assert add(2, 2) == math.isqrt(16)\n"
    )
    assert result.error is None
    assert orchestrator.pulse.call_args.args[0]["test_add.py"] == expected
    assert spec.test_file.read_text() == expected


def test_an_appended_reply_with_no_test_is_rejected_unwritten(tmp_path):
    pod, orchestrator = _pod(tmp_path, "def make():\n    return 1")
    spec = _spec(tmp_path)

    result = pod.run_red(spec)

    assert result.error.startswith("RED_INVALID: no new test -- ")
    orchestrator.pulse.assert_not_called()
    assert spec.test_file.read_text() == EXISTING


def test_exactly_one_new_test_is_pulsed_and_written(tmp_path):
    pod, orchestrator = _pod(tmp_path, EXISTING + TEST_B)
    spec = _spec(tmp_path)

    result = pod.run_red(spec)

    assert result.error is None
    orchestrator.pulse.assert_called_once()
    assert spec.test_file.read_text() == EXISTING + TEST_B


def test_the_first_cycle_needs_one_test(tmp_path):
    pod, orchestrator = _pod(tmp_path, "from add import add\n")

    result = pod.run_red(_spec(tmp_path, existing=None))

    assert result.error.startswith("RED_INVALID: no new test -- ")
    orchestrator.pulse.assert_not_called()


def test_a_new_test_that_passes_at_once_is_still_accepted(tmp_path):
    # TDDCycleRunner then records the cycle as already satisfied.
    pod, _ = _pod(tmp_path, EXISTING + TEST_B, pulse=PhaseResult(passed=True, output="3 passed"))

    result = pod.run_red(_spec(tmp_path))

    assert result.passed is True


def test_the_broken_red_check_reads_a_new_method_by_its_qualified_name(tmp_path):
    reply = EXISTING.replace(
        "        assert add(0, 0) == 0\n",
        "        assert add(0, 0) == 0\n\n    def test_neg(self):\n        assert add(-1, 1) == 0\n",
    )

    assert (
        _test_source(reply, "TestAdd.test_neg")
        == "def test_neg(self):\n        assert add(-1, 1) == 0"
    )
    assert _test_source(reply, "test_a") == "def test_a():\n    assert add(1, 2) == 3"
    assert _test_source(reply, "TestMissing.test_x") == "TestMissing.test_x"


def test_a_rejection_sends_red_round_again_with_the_reason(tmp_path):
    worker = MagicMock()
    worker.generate_test.side_effect = [EXISTING, EXISTING + TEST_B]
    worker.generate_implementation.return_value = "def add(a, b):\n    return a + b"
    worker.last_retrieved_bullet_ids = []
    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="FAILED tests/test_add.py::test_b - NameError"),
        PhaseResult(passed=True, output="3 passed"),
    ]
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    result = TDDCycleRunner(pod).run(_spec(tmp_path))

    retry_spec = worker.generate_test.call_args_list[1].args[0]
    assert retry_spec.error_output.startswith("RED_INVALID: no new test -- ")
    # The retried RED wrote test_b, and GREEN then passed on its first try.
    assert result.red_result.passed is False
    assert result.green_result.passed is True
    assert result.attempt_errors == [None]


# -- RED prompt ------------------------------------------------------------------


def test_the_red_prompt_asks_for_a_test_even_when_the_code_already_passes(tmp_path):
    prompt = WorkerAgent(MagicMock())._test_prompt(_spec(tmp_path), EXISTING)

    assert "Add exactly ONE new pytest test for: add two numbers" in prompt
    assert "Test this scenario and no other. If the code already does what it asks, the test will pass" in prompt
    assert "Never reply without a new test." in prompt
    # Told to fail, RED tested another scenario instead (features/red_one_scenario.feature).
    assert "FAIL" not in prompt


def test_the_red_prompt_asks_only_for_what_to_append(tmp_path):
    prompt = WorkerAgent(MagicMock())._test_prompt(_spec(tmp_path), EXISTING)

    assert f"Existing tests (already in the file):\n{EXISTING}" in prompt
    assert "Output ONLY what to append to this file" in prompt
    assert "Do not repeat the existing tests" in prompt
    assert "COMPLETE test file" not in prompt


def test_the_first_cycle_prompt_is_unchanged(tmp_path):
    prompt = WorkerAgent(MagicMock())._test_prompt(_spec(tmp_path), "")

    assert prompt.endswith("Output only valid Python code.")
    assert "append" not in prompt


# -- attempt_errors ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (PhaseResult(passed=True, output="1 passed"), None),
        (
            PhaseResult(passed=False, output="", error="TRACE_INVALID: no edge cases"),
            {"type": "TRACE_INVALID", "message": "TRACE_INVALID: no edge cases"},
        ),
        (
            PhaseResult(passed=False, output="", error="PATCH_APPLY_FAILED: block 1 not found"),
            {"type": "PATCH_APPLY_FAILED", "message": "PATCH_APPLY_FAILED: block 1 not found"},
        ),
        (
            PhaseResult(passed=False, output="", error="ForbiddenImport (helper.py): subprocess"),
            {"type": "ForbiddenImport", "message": "ForbiddenImport (helper.py): subprocess"},
        ),
        (
            PhaseResult(passed=False, output="", error="Security gate: HIGH=1 MEDIUM=0 LOW=0\n..."),
            {"type": "SECURITY_GATE", "message": "Security gate: HIGH=1 MEDIUM=0 LOW=0\n..."},
        ),
        (
            PhaseResult(passed=False, output="", error="Error: no such container abc"),
            {"type": "ABORT", "message": "Error: no such container abc"},
        ),
        (
            PhaseResult(passed=False, output="1 failed: assert 0 == 4", error=""),
            {"type": "TEST_FAILED", "message": "1 failed: assert 0 == 4"},
        ),
        (
            PhaseResult(passed=False, output="1 failed", error="DeprecationWarning noise"),
            {"type": "TEST_FAILED", "message": "1 failed"},
        ),
        (
            PhaseResult(passed=False, output="", error="openrouter: 429 rate limited"),
            {"type": "OTHER", "message": "openrouter: 429 rate limited"},
        ),
    ],
)
def test_attempt_error_types_each_failure_by_its_code(result, expected):
    assert attempt_error(result) == expected


def test_messages_are_capped_keeping_the_start_of_an_error_and_the_end_of_output():
    error = attempt_error(PhaseResult(passed=False, output="", error="TRACE_INVALID: " + "x" * 600))
    failed = attempt_error(PhaseResult(passed=False, output="y" * 600 + " 1 failed"))

    assert error["message"] == ("TRACE_INVALID: " + "x" * 600)[:500]
    assert failed["message"] == ("y" * 600 + " 1 failed")[-500:]


class ScriptedGreenPod:
    def __init__(self, *green):
        self._green = list(green)

    def run_red(self, spec):
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec, escalate=False):
        return self._green.pop(0)

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_cycle_completed_lists_every_attempt_and_is_queryable_by_type(tmp_path):
    audit = LocalAuditClient(f"sqlite:///{tmp_path}/audit.db")
    pod = ScriptedGreenPod(
        PhaseResult(passed=False, output="", error="TRACE_INVALID: no gaps stated"),
        PhaseResult(passed=False, output="1 failed: assert 0 == 4"),
        PhaseResult(passed=True, output="1 passed"),
    )

    result = TDDCycleRunner(pod, audit_client=audit, max_green_attempts=3).run(_spec(tmp_path))

    assert result.attempt_errors == [
        {"type": "TRACE_INVALID", "message": "TRACE_INVALID: no gaps stated"},
        {"type": "TEST_FAILED", "message": "1 failed: assert 0 == 4"},
        None,
    ]
    conn = sqlite3.connect(tmp_path / "audit.db")
    rows = conn.execute(
        "SELECT a.value->>'$.message' FROM audit_events e, "
        "json_each(e.payload, '$.attempt_errors') a "
        "WHERE e.event_type = ? AND a.value->>'$.type' = 'TRACE_INVALID'",
        (AuditEventType.CYCLE_COMPLETED.name,),
    ).fetchall()
    assert rows == [("TRACE_INVALID: no gaps stated",)]


def test_a_cycle_with_no_green_attempt_has_no_attempt_errors(tmp_path):
    audit = MagicMock()

    class SatisfiedPod(ScriptedGreenPod):
        def run_red(self, spec):
            return PhaseResult(passed=True, output="1 passed")

    TDDCycleRunner(SatisfiedPod(), audit_client=audit).run(_spec(tmp_path))

    (call,) = [
        c
        for c in audit.emit_simple.call_args_list
        if c.kwargs["event_type"] == AuditEventType.CYCLE_COMPLETED
    ]
    assert call.kwargs["payload"]["attempt_errors"] == []


_PYTEST_FAILURE_WITH_WARNINGS = """\
tests/test_x.py::test_ok PASSED
tests/test_x.py::test_strips FAILED
=================================== FAILURES ===================================
_________________________________ test_strips __________________________________
tests/test_x.py:9: in test_strips
    assert result == "hi-there"
E   AssertionError: assert 'hi,-there!' == 'hi-there'
E
E     - hi-there
=============================== warnings summary ===============================
""" + "acezero/storage/schemas.py:396: PydanticDeprecatedSince20: Support for ...\n" * 12 + """\
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
FAILED tests/test_x.py::test_strips - AssertionError: assert 'hi,-there!' == 'hi-th...
=================== 1 failed, 1 passed, 12 warnings in 0.05s ===================
"""


def test_a_test_failure_records_what_failed_not_the_trailing_warnings():
    """features/pytest_failure_digest.feature: the end of this output is
    only warnings and the count; the recorded message keeps the assertion."""
    recorded = attempt_error(PhaseResult(passed=False, output=_PYTEST_FAILURE_WITH_WARNINGS))

    assert recorded == {
        "type": "TEST_FAILED",
        "message": (
            "test_strips (tests/test_x.py:9)\n"
            "E   AssertionError: assert 'hi,-there!' == 'hi-there'\n"
            "E     - hi-there\n"
            "1 failed, 1 passed, 12 warnings in 0.05s"
        ),
    }
