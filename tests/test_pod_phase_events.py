# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_failed_plain_green_exposes_attempt_and_generation_error_clears_it(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return 0\n")
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_implementation.return_value = "def add(a, b):\n    return a - b\n"
    orchestrator = MagicMock()
    failed_result = PhaseResult(passed=False, output="1 failed")
    orchestrator.pulse.return_value = failed_result
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    assert pod.last_phase_files is None

    result = pod.run_green(spec)

    assert result == failed_result
    assert pod.last_phase_files == {
        str(spec.implementation_file): "def add(a, b):\n    return a - b\n"
    }
    assert implementation_file.read_text() == "def add(a, b):\n    return 0\n"

    worker.generate_implementation.side_effect = RuntimeError("no reply")
    pod.run_green(spec)

    assert pod.last_phase_files is None


def test_failed_multi_file_patch_exposes_both_targets_without_writing(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    extra_file = tmp_path / "src" / "sub.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return 0\n")
    extra_file.write_text("def sub(a, b):\n    return 0\n")
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")

    spec = PodSpec(
        feature_requirement="add and subtract two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
        extra_target_files=[extra_file],
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_multi_file_patch.return_value = (
        "### FILE: add.py\n"
        "<<<<<<< SEARCH\n"
        "    return 0\n"
        "=======\n"
        "    return a + b\n"
        ">>>>>>> REPLACE\n"
        "### FILE: sub.py\n"
        "<<<<<<< SEARCH\n"
        "    return 0\n"
        "=======\n"
        "    return a - b\n"
        ">>>>>>> REPLACE\n"
    )
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output="1 failed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, use_patch_mode=True)

    pod.run_green(spec)

    assert list(pod.last_phase_files) == [str(implementation_file), str(extra_file)]
    assert pod.last_phase_files == {
        str(implementation_file): "def add(a, b):\n    return a + b\n",
        str(extra_file): "def sub(a, b):\n    return a - b\n",
    }
    assert implementation_file.read_text() == "def add(a, b):\n    return 0\n"
    assert extra_file.read_text() == "def sub(a, b):\n    return 0\n"


def test_failed_refactor_exposes_attempt_and_invalid_generation_clears_it(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    original_code = "def add(a, b):\n    return a + b\n"
    implementation_file.write_text(original_code)
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_refactor.return_value = (
        "def add(a, b):\n    total = a + b\n    return total\n"
    )
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output="1 failed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    pod.run_refactor(spec)

    assert pod.last_phase_files == {
        str(spec.implementation_file): "def add(a, b):\n    total = a + b\n    return total\n"
    }
    assert implementation_file.read_text() == original_code

    worker.generate_refactor.return_value = "def add(a, b):\n    return (a +\n"
    pod.run_refactor(spec)

    assert pod.last_phase_files is None


def test_passing_pre_build_and_green_send_three_pulses_in_order(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return 0\n")

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    test_file = tests_dir / "test_add.py"
    test_file.write_text("from add import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    (tests_dir / "test_a.py").write_text(
        "from add import add\n\ndef test_a():\n    assert add(2, 3) == 5\n"
    )

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    new_code = "def add(a, b):\n    return a + b\n"
    worker.generate_implementation.return_value = new_code
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    pod.pre_build_check(spec)
    result = pod.run_green(spec)

    pulse_files = [call.args[0] for call in orchestrator.pulse.call_args_list]
    assert len(pulse_files) == 3
    assert [set(files) for files in pulse_files] == [
        {"add.py", "test_a.py"},
        {"add.py", "test_add.py"},
        {"add.py", "test_a.py", "test_add.py"},
    ]
    assert pulse_files[2]["add.py"] == new_code
    assert implementation_file.read_text() == new_code
    assert result.passed is True


def test_guard_selection_records_skipped_failures_and_reuses_cached_selection(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return a + b\n")

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    test_file = tests_dir / "test_add.py"
    test_file.write_text("from add import add\n")
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tests_dir / name).write_text("from add import add\n")
    (tests_dir / "test_other.py").write_text("")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="mixed"),
        PhaseResult(passed=True, output="ok"),
        PhaseResult(passed=False, output="x" * 2500 + "END", error="AssertionError"),
        RuntimeError("sandbox down"),
        PhaseResult(passed=True, output="ok"),
        PhaseResult(passed=True, output="ok"),
    ]
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    assert pod.last_guard_selection is None

    result = pod.pre_build_check(spec)

    assert pod.last_guard_selection == {
        "target": "add.py",
        "candidates": ["test_a.py", "test_b.py", "test_c.py"],
        "guards": ["test_a.py"],
        "found_by": {
            "test_a.py": [{"module": "add", "role": "target"}],
            "test_b.py": [{"module": "add", "role": "target"}],
            "test_c.py": [{"module": "add", "role": "target"}],
        },
        "skipped": [
            {
                "path": "test_b.py",
                "error": "AssertionError",
                "output": ("x" * 2500 + "END")[-2000:],
            },
            {
                "path": "test_c.py",
                "error": "RuntimeError: sandbox down",
                "output": "",
            },
        ],
    }
    assert result.output.startswith(
        "guarding with 1 test file(s), 2 skipped: fail at baseline"
    )

    pod.last_guard_selection = None
    pod.pre_build_check(spec)

    assert pod.last_guard_selection is None


def test_guard_selection_is_empty_without_candidates_and_records_caller_imports(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return a + b\n")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    test_file = tests_dir / "test_add.py"
    test_file.write_text("from add import add\n")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    pod.pre_build_check(spec)

    assert pod.last_guard_selection == {
        "target": "add.py",
        "candidates": [],
        "guards": [],
        "found_by": {},
        "skipped": [],
    }

    (tmp_path / "src" / "calc.py").write_text(
        "from add import add\n\ndef total(xs):\n    return sum(xs)\n"
    )
    (tests_dir / "test_calc.py").write_text("from calc import total\n")
    new_worker = MagicMock()
    new_worker.llm_client = MagicMock()
    new_orchestrator = MagicMock()
    new_orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok")
    new_pod = PythonLanguagePod(new_worker, tmp_path, new_orchestrator)

    new_pod.pre_build_check(spec)

    assert new_pod.last_guard_selection["found_by"] == {
        "test_calc.py": [{"module": "calc", "role": "caller"}]
    }


def test_phase_function_ast_branch_span_limits_and_docstring_prefixes():
    import ast
    from pathlib import Path

    from acezero.agents import python_language_pod

    source = Path(python_language_pod.__file__).read_text()
    tree = ast.parse(source)
    functions = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    class BranchCounter(ast.NodeVisitor):
        def __init__(self):
            self.count = 0

        def generic_visit(self, node):
            if isinstance(
                node,
                (
                    ast.If,
                    ast.For,
                    ast.While,
                    ast.IfExp,
                    ast.BoolOp,
                    ast.ExceptHandler,
                    ast.comprehension,
                ),
            ):
                self.count += 1
            super().generic_visit(node)

        def visit_FunctionDef(self, node):
            return

        def visit_AsyncFunctionDef(self, node):
            return

        def visit_Lambda(self, node):
            return

    def branch_count(function):
        counter = BranchCounter()
        for statement in function.body:
            counter.visit(statement)
        return counter.count

    def violations(functions_to_check):
        return [
            function.name
            for function, branch_limit, span_limit in functions_to_check
            if branch_count(function) > branch_limit
            or function.end_lineno - function.lineno + 1 > span_limit
        ]

    assert ast.get_docstring(functions["_guard_tests"]).startswith(
        "Other test files that import the target module or an --edit file"
    )
    assert ast.get_docstring(functions["_baseline_passing"]).startswith(
        "The candidates that pass against the current on-disk code"
    )

    limits = {
        "run_red": (15, 74),
        "_run_green_impl": (22, 155),
        "_run_multi_file_green": (24, 144),
        "run_refactor": (18, 83),
        "pre_build_check": (9, 59),
        "recheck": (6, 47),
        "_guard_tests": (7, 56),
        "_guard_candidates": (7, 32),
        "_baseline_passing": (4, 28),
        "_baseline_guard_results": (7, 52),
    }
    assert set(limits) <= functions.keys()
    assert violations(
        (functions[name], branch_limit, span_limit)
        for name, (branch_limit, span_limit) in limits.items()
    ) == []

    sample = ast.parse(
        "def too_many_branches():\n"
        "    if a: pass\n"
        "    if b: pass\n"
        "    if c: pass\n"
        "    if d: pass\n"
        "    if e: pass\n"
        "    if f: pass\n"
        "    if g: pass\n"
    ).body[0]
    assert "too_many_branches" in violations([(sample, 6, 100)])


def test_event_sink_is_shared_with_worker_and_can_be_cleared(tmp_path):
    worker = MagicMock()
    worker.llm_client = MagicMock()
    orchestrator = MagicMock()
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    events = []

    def sink(kind, data):
        events.append((kind, data))

    assert pod.event_sink is None

    pod.set_event_sink(sink)

    assert pod.event_sink is sink
    assert worker.event_sink is sink

    pod.set_event_sink(None)

    assert pod.event_sink is None
    assert worker.event_sink is None


def test_green_pulse_raising_emits_end_event_and_sink_errors_do_not_change_result(tmp_path):
    import pytest

    def make_pod(root, pulse_result):
        implementation_file = root / "src" / "add.py"
        implementation_file.parent.mkdir(parents=True, exist_ok=True)
        implementation_file.write_text("def add(a, b):\n    return 0\n")
        tests_dir = root / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        test_file = tests_dir / "test_add.py"
        test_file.write_text("from add import add\n")
        (tests_dir / "test_a.py").write_text("from add import add\n")

        spec = PodSpec(
            feature_requirement="add two numbers",
            test_file=test_file,
            implementation_file=implementation_file,
            cycle_number=1,
        )
        worker = MagicMock()
        worker.llm_client = MagicMock()
        worker.generate_implementation.return_value = (
            "def add(a, b):\n    return a + b\n"
        )
        orchestrator = MagicMock()
        orchestrator.pulse.return_value = pulse_result
        return PythonLanguagePod(worker, root, orchestrator), spec

    raising_pod, spec = make_pod(
        tmp_path / "raising", PhaseResult(passed=True, output="unused")
    )
    raising_pod._orchestrator.pulse.side_effect = RuntimeError("container gone")
    events = []
    raising_pod.set_event_sink(lambda kind, data: events.append((kind, data)))

    with pytest.raises(RuntimeError, match="^container gone$"):
        raising_pod.run_green(spec)

    assert len(events) >= 2
    assert events[-2][0] == "pulse"
    assert events[-2][1]["stage"] == "start"
    assert events[-2][1]["purpose"] == "GREEN"
    assert events[-1][0] == "pulse"
    assert events[-1][1]["stage"] == "end"
    assert events[-1][1]["passed"] is False
    assert events[-1][1]["error"] == "RuntimeError: container gone"
    assert events[-1][1]["output"] == ""

    expected = PhaseResult(passed=True, output="1 passed")
    without_sink_pod, without_sink_spec = make_pod(
        tmp_path / "without_sink", expected
    )
    with_sink_pod, with_sink_spec = make_pod(tmp_path / "with_sink", expected)

    def raising_sink(kind, data):
        raise ValueError("sink failed")

    with_sink_pod.set_event_sink(raising_sink)

    assert with_sink_pod.run_green(with_sink_spec) == without_sink_pod.run_green(
        without_sink_spec
    )


def test_refactor_attempt_records_gate_order_for_valid_and_invalid_replies(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return a + b\n")
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_refactor.return_value = (
        "def add(a, b):\n    total = a + b\n    return total\n"
    )
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    orchestrator.last_gates = [
        {"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}
    ]
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    pod.run_refactor(spec)

    worker.generate_refactor.assert_called_once()
    assert [gate["gate"] for gate in pod.last_gates] == [
        "model reply",
        "valid Python",
        "import filter",
        "tests",
    ]

    worker.generate_refactor.return_value = "def add(a, b):\n    return (a +\n"
    pod.run_refactor(spec)

    assert pod.last_gates[0] == {
        "gate": "model reply",
        "passed": True,
        "detail": "",
    }
    assert pod.last_gates[1]["gate"] == "valid Python"
    assert pod.last_gates[1]["passed"] is False
    assert isinstance(pod.last_gates[1]["detail"], str)
    assert pod.last_gates[1]["detail"] != ""
    assert len(pod.last_gates) == 2


def test_successful_phase_pulses_emit_events_without_changing_calls(tmp_path):
    def make_pod(root):
        implementation_file = root / "src" / "add.py"
        implementation_file.parent.mkdir(parents=True, exist_ok=True)
        implementation_file.write_text("def add(a, b):\n    return 0\n")

        tests_dir = root / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        test_file = tests_dir / "test_add.py"
        test_file.write_text(
            "from add import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
        )
        (tests_dir / "test_a.py").write_text(
            "from add import add\n\ndef test_a():\n    assert add(2, 3) == 5\n"
        )

        spec = PodSpec(
            feature_requirement="add two numbers",
            test_file=test_file,
            implementation_file=implementation_file,
            cycle_number=1,
        )
        worker = MagicMock()
        worker.llm_client = MagicMock()
        worker.generate_implementation.return_value = (
            "def add(a, b):\n    return a + b\n"
        )
        orchestrator = MagicMock()
        result = PhaseResult(passed=True, output="1 passed")
        orchestrator.pulse.return_value = result
        orchestrator.describe.return_value = {"runner": "Double"}
        orchestrator.last_gates = [
            {
                "gate": "tests",
                "passed": True,
                "detail": "1 passed",
                "exit_code": 0,
            }
        ]
        return (
            PythonLanguagePod(worker, root, orchestrator),
            spec,
            orchestrator,
        )

    pod, spec, orchestrator = make_pod(tmp_path / "with_sink")
    events = []
    pod.set_event_sink(lambda kind, data: events.append((kind, data)))

    pod.pre_build_check(spec)
    pod.run_green(spec)

    assert len(events) == 6
    assert [kind for kind, _ in events] == ["pulse"] * 6
    assert [data["purpose"] for _, data in events if data["stage"] == "start"] == [
        "guard baseline",
        "pre-build check",
        "GREEN",
    ]
    green_start = events[4][1]
    assert green_start == {
        "stage": "start",
        "purpose": "GREEN",
        "files": 3,
        "tests": ["test_a.py", "test_add.py"],
        "sandbox": {"runner": "Double"},
    }
    green_end = events[5][1]
    assert green_end["stage"] == "end"
    assert green_end["passed"] is True
    assert green_end["error"] is None
    assert green_end["output"] == "1 passed"
    assert green_end["gates"] == [
        {
            "gate": "tests",
            "passed": True,
            "detail": "1 passed",
            "exit_code": 0,
        }
    ]
    assert isinstance(green_end["seconds"], float)
    assert green_end["seconds"] >= 0

    without_sink_pod, without_sink_spec, without_sink_orchestrator = make_pod(
        tmp_path / "without_sink"
    )
    without_sink_pod.pre_build_check(without_sink_spec)
    without_sink_pod.run_green(without_sink_spec)

    assert len(orchestrator.pulse.call_args_list) == len(
        without_sink_orchestrator.pulse.call_args_list
    )
    assert orchestrator.pulse.call_args_list == (
        without_sink_orchestrator.pulse.call_args_list
    )


def test_failed_attempts_share_exit_and_keep_r11_size_and_comment_contracts(tmp_path):
    import ast
    from pathlib import Path

    from acezero.agents import python_language_pod

    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return 0\n")
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=8,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_implementation.side_effect = RuntimeError("no reply")
    orchestrator = MagicMock()
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    pod._record_usage = MagicMock()

    result = pod.run_green(spec)

    assert result == PhaseResult(passed=False, output="", error="no reply")
    pod._record_usage.assert_called_once_with(spec.cycle_number)
    assert pod.last_gates == [
        {"gate": "model reply", "passed": False, "detail": "no reply"}
    ]

    worker.generate_implementation.side_effect = None
    worker.generate_implementation.return_value = (
        "import subprocess\n\ndef add(a, b):\n    return a + b\n"
    )
    usage_before = pod._record_usage.call_count
    pulses_before = orchestrator.pulse.call_count

    result = pod.run_green(spec)

    assert result.error.startswith("ForbiddenImport: ")
    assert result.retrieved_bullet_ids == []
    assert orchestrator.pulse.call_count == pulses_before
    assert pod.last_gates[-1] == {
        "gate": "import filter",
        "passed": False,
        "detail": result.error,
    }
    assert pod._record_usage.call_count == usage_before + 1
    pod._record_usage.assert_called_with(spec.cycle_number)

    pod._use_patch_mode = True
    worker.generate_patch.return_value = (
        "<<<<<<< SEARCH\nno matching text\n=======\nreplacement\n"
        ">>>>>>> REPLACE\n"
    )
    usage_before = pod._record_usage.call_count

    result = pod.run_green(spec)

    assert result.error.startswith("PATCH_APPLY_FAILED: ")
    assert pod.last_gates[-1] == {
        "gate": "patch applied",
        "passed": False,
        "detail": result.error,
    }
    assert pod._record_usage.call_count == usage_before + 1
    pod._record_usage.assert_called_with(spec.cycle_number)

    test_file.write_text("def test_old():\n    assert True\n")
    worker.generate_test.return_value = "def test_old():\n    assert False\n"
    usage_before = pod._record_usage.call_count

    result = pod.run_red(spec)

    red_error = (
        "RED_INVALID: changed existing tests: test_old; no new test -- keep "
        "every existing test unchanged and append exactly one new test"
    )
    assert result.error == red_error
    assert pod._record_usage.call_count == usage_before + 1
    pod._record_usage.assert_called_with(spec.cycle_number)
    assert pod.last_gates[-1] == {
        "gate": "red guard",
        "passed": False,
        "detail": red_error,
    }

    source = Path(python_language_pod.__file__).read_text()
    tree = ast.parse(source)
    functions = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    green = functions["_run_green_impl"]
    multi = functions["_run_multi_file_green"]
    assert green.end_lineno - green.lineno + 1 <= 135
    assert multi.end_lineno - multi.lineno + 1 <= 128
    assert "features/red_append.feature" in ast.get_source_segment(source, functions["run_red"])
    assert "features/red_guard.feature" in ast.get_source_segment(source, functions["run_red"])
    assert "losing previously-passing behaviour" in ast.get_source_segment(source, green)
    assert "features/green_no_whole_file.feature" in ast.get_source_segment(source, green)


def test_red_attempt_records_host_gates_and_malformed_reply(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return 0\n")
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = (
        "from add import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED test_add.py::test_add - assert 0 == 3\n1 failed",
    )
    orchestrator.last_gates = [
        {"gate": "tests", "passed": False, "detail": "1 failed", "exit_code": 1}
    ]
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    assert not test_file.exists()

    pod.run_red(spec)

    assert [gate["gate"] for gate in pod.last_gates][:4] == [
        "model reply",
        "import filter",
        "red guard",
        "tests",
    ]
    assert all(gate["passed"] is True for gate in pod.last_gates[:3])

    worker.generate_test.return_value = "def broken(:\n"

    result = pod.run_red(spec)

    assert pod.last_gates == [
        {"gate": "model reply", "passed": False, "detail": result.error}
    ]


def test_green_attempt_records_passing_and_rejected_gate_sequences(tmp_path):
    implementation_file = tmp_path / "src" / "add.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text("def add(a, b):\n    return 0\n")
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.cognitive_trace = False
    worker.last_retrieved_bullet_ids = []
    worker.generate_implementation.return_value = (
        "def add(a, b):\n    return a + b\n"
    )
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    orchestrator.last_gates = [
        {"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}
    ]
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    result = pod.run_green(spec)

    assert pod.last_gates == [
        {"gate": "model reply", "passed": True, "detail": ""},
        {"gate": "import filter", "passed": True, "detail": ""},
        {
            "gate": "tests",
            "passed": True,
            "detail": "1 passed",
            "exit_code": 0,
        },
    ]
    assert result.passed is True
    assert result.output == "1 passed"
    assert result.error is None
    assert result.retrieved_bullet_ids == []

    worker.generate_implementation.return_value = (
        "import subprocess\n\ndef add(a, b):\n    return a + b\n"
    )
    pulses_before_rejection = orchestrator.pulse.call_count

    result = pod.run_green(spec)

    assert pod.last_gates == [
        {"gate": "model reply", "passed": True, "detail": ""},
        {"gate": "import filter", "passed": False, "detail": result.error},
    ]
    assert orchestrator.pulse.call_count == pulses_before_rejection
    assert result.passed is False
    assert result.output == ""
    assert result.error.startswith("ForbiddenImport: ")
    assert result.retrieved_bullet_ids == []

    pod._use_patch_mode = True
    worker.generate_patch.return_value = (
        "<<<<<<< SEARCH\nno matching text\n=======\nreplacement\n"
        ">>>>>>> REPLACE\n"
    )

    result = pod.run_green(spec)

    assert pod.last_gates == [
        {"gate": "model reply", "passed": True, "detail": ""},
        {"gate": "patch applied", "passed": False, "detail": result.error},
    ]
    assert result.passed is False
    assert result.output == ""
    assert result.error.startswith("PATCH_APPLY_FAILED: ")
    assert result.retrieved_bullet_ids is None
