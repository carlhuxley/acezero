# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_failed_test_ids_deduplicates_pytest_summary_entries():
    from acezero.utils.call_trace import failed_test_ids

    output = """tests/test_a.py::test_x FAILED                                           [ 50%]
=========================== short test summary info ============================
FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2
FAILED tests/test_a.py::test_y
ERROR tests/test_b.py
FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2
========================= 2 failed, 1 error in 0.20s ==========================="""

    assert failed_test_ids(output) == [
        "tests/test_a.py::test_x",
        "tests/test_a.py::test_y",
    ]


def test_functions_run_groups_workspace_functions_and_filters_non_functions():
    import acezero.utils.call_trace as call_trace

    assert hasattr(call_trace, "functions_run")

    trace_output = """FAILED test_runner.py::test_a - assert 1 == 5
ACE-RAN /usr/lib/python3.12/unittest/runner.py TextTestRunner
ACE-RAN /workspace/runner.py <module>
ACE-RAN /workspace/runner.py Runner
ACE-RAN /workspace/runner.py Runner.run_a
ACE-RAN /workspace/runner.py Runner._helper.<locals>.inner
ACE-RAN /workspace/runner.py Runner.run_a.<locals>.<lambda>
ACE-RAN /workspace/acezero/cli/main.py cmd_tdd
ACE-RAN /workspace/notes.py <module>
ACE-RAN /workspacex/other.py f"""

    assert call_trace.functions_run(trace_output) == {
        "runner.py": {"Runner", "Runner.run_a", "Runner._helper.inner"},
        "acezero/cli/main.py": {"cmd_tdd"},
    }


def test_functions_run_accepts_explicit_workspace_for_scenario_trace():
    from acezero.utils.call_trace import functions_run

    trace_output = """FAILED test_runner.py::test_a - assert 1 == 5
ACE-RAN /usr/lib/python3.12/unittest/runner.py TextTestRunner
ACE-RAN /workspace/runner.py <module>
ACE-RAN /workspace/runner.py Runner
ACE-RAN /workspace/runner.py Runner.run_a
ACE-RAN /workspace/runner.py Runner._helper.<locals>.inner
ACE-RAN /workspace/runner.py Runner.run_a.<locals>.<lambda>
ACE-RAN /workspace/acezero/cli/main.py cmd_tdd
ACE-RAN /workspace/notes.py <module>
ACE-RAN /workspacex/other.py f"""

    assert functions_run(trace_output, workspace="/workspace") == {
        "runner.py": {"Runner", "Runner.run_a", "Runner._helper.inner"},
        "acezero/cli/main.py": {"cmd_tdd"},
    }


def test_mark_ran_marks_nested_defs_and_classes_reached_by_failing_test():
    import acezero.utils.call_trace as call_trace

    assert hasattr(call_trace, "mark_ran")

    outline = (
        "class Runner  (lines 1-9)\n"
        "  def run_a  (lines 2-3)\n"
        "  def run_b  (lines 4-5)\n"
        "  def _helper  (lines 6-9)\n"
        "    def inner  (lines 7-8)\n"
        "def free  (lines 10-11)\n"
        "async def fetch  (lines 12-13)\n"
    )
    ran = {
        "Runner",
        "Runner.run_a",
        "Runner._helper",
        "Runner._helper.inner",
        "fetch",
    }

    assert call_trace.mark_ran(outline, ran) == (
        "class Runner  (lines 1-9)  [ran by the failing test]\n"
        "  def run_a  (lines 2-3)  [ran by the failing test]\n"
        "  def run_b  (lines 4-5)\n"
        "  def _helper  (lines 6-9)  [ran by the failing test]\n"
        "    def inner  (lines 7-8)  [ran by the failing test]\n"
        "def free  (lines 10-11)\n"
        "async def fetch  (lines 12-13)  [ran by the failing test]\n"
    )


def test_mark_ran_does_not_mark_class_when_only_its_body_ran():
    from acezero.utils.call_trace import mark_ran

    outline = "class Config  (lines 1-3)\n  def load  (lines 2-3)\n"

    assert mark_ran(outline, {"Config"}) == (
        "class Config  (lines 1-3)\n  def load  (lines 2-3)\n"
    )


def test_mark_ran_preserves_unmatched_outline_and_empty_outline():
    from acezero.utils.call_trace import mark_ran

    assert mark_ran("def a  (lines 1-2)\n", set()) == "def a  (lines 1-2)\n"
    assert mark_ran("", {"a"}) == ""
