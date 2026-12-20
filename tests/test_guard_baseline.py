# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_named_failures_extracts_matching_pytest_summary_lines():
    import acezero.agents.python_language_pod as python_language_pod

    assert hasattr(python_language_pod, "_named_failures")
    result = python_language_pod._named_failures(
        "test_a.py::test_a PASSED\n"
        "FAILED test_b.py::test_b - assert 0 == 2\n"
        "ERROR /workspace/test_c.py\n"
        "ERROR test_d.py::test_d\n"
        "FAILED other.py::t - x\n"
        "see FAILED test_a.py\n"
        "FAILED test_b.py::test_two - boom",
        ["test_a.py", "test_b.py", "test_c.py"],
    )

    assert result == {
        "test_b.py": [
            "FAILED test_b.py::test_b - assert 0 == 2\n",
            "FAILED test_b.py::test_two - boom\n",
        ],
        "test_c.py": ["ERROR /workspace/test_c.py\n"],
    }
    assert list(result) == ["test_b.py", "test_c.py"]
    assert python_language_pod._named_failures("1 failed", ["test_a.py"]) == {}


def test_baseline_each_keeps_passing_candidates_and_records_failures_in_order(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self):
            self.calls = []
            self.pulses = [
                PhaseResult(passed=True, output="1 passed"),
                PhaseResult(passed=False, output="x" * 2500 + "END", error="AssertionError"),
                RuntimeError("sandbox down"),
            ]

        def pulse(self, files):
            self.calls.append(sorted(files))
            result = self.pulses.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

    orchestrator = OrchestratorDouble()
    pod = PythonLanguagePod(MagicMock(), tmp_path, orchestrator)
    events = []
    pod.set_event_sink(lambda kind, data: events.append((kind, data)))

    candidates = {"test_a.py": "A", "test_b.py": "B", "test_c.py": "C"}
    baseline_files = {"add.py": "implementation"}

    result = pod._baseline_each(baseline_files, candidates)

    assert result == (
        {"test_a.py": "A"},
        [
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
    )
    purposes = [
        data["purpose"]
        for kind, data in events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert purposes == [
        "guard baseline: test_a.py",
        "guard baseline: test_b.py",
        "guard baseline: test_c.py",
    ]
    assert orchestrator.calls == [
        ["add.py", "test_a.py"],
        ["add.py", "test_b.py"],
        ["add.py", "test_c.py"],
    ]


def test_named_baseline_failure_drops_only_the_named_candidate(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self):
            self.calls = []
            self.pulses = [
                PhaseResult(
                    passed=False,
                    output=(
                        "test_a.py::test_a PASSED\n"
                        "FAILED test_b.py::test_b - assert 0 == 2\n"
                        "1 failed, 2 passed"
                    ),
                    error="exit 1",
                ),
                PhaseResult(passed=True, output="2 passed"),
                PhaseResult(passed=True, output="1 passed"),
            ]

        def pulse(self, files):
            self.calls.append(sorted(files))
            return self.pulses.pop(0)

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "add.py").write_text(
        "def add(a, b):\n    return a + b\n"
    )
    (tmp_path / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    )
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / name).write_text(
            f"from add import add\n\ndef test_{name[5]}():\n"
            "    assert add(1, 1) == 2\n"
        )

    orchestrator = OrchestratorDouble()
    pod = PythonLanguagePod(MagicMock(), tmp_path, orchestrator)
    events = []
    pod.set_event_sink(lambda kind, data: events.append((kind, data)))
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "tests" / "test_add.py",
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )

    result = pod.pre_build_check(spec)

    purposes = [
        data["purpose"]
        for kind, data in events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert purposes == ["guard baseline", "guard baseline: recheck 1"]
    assert "test_a.py" in orchestrator.calls[1]
    assert "test_c.py" in orchestrator.calls[1]
    assert "test_b.py" not in orchestrator.calls[1]
    assert pod.last_guard_selection["guards"] == ["test_a.py", "test_c.py"]
    assert pod.last_guard_selection["skipped"] == [
        {
            "path": "test_b.py",
            "error": "exit 1",
            "output": "FAILED test_b.py::test_b - assert 0 == 2\n",
        }
    ]
    assert result.output.startswith(
        "guarding with 2 test file(s), 1 skipped: fail at baseline"
    )


def test_collection_error_then_recheck_failure_drops_named_files_in_sequence(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self):
            self.pulses = [
                PhaseResult(
                    passed=False,
                    output="ERROR test_a.py\nInterrupted: 1 error during collection",
                ),
                PhaseResult(
                    passed=False,
                    output="FAILED test_c.py::test_c - boom\n1 failed, 1 passed",
                ),
                PhaseResult(passed=True, output="1 passed"),
                PhaseResult(passed=True, output="1 passed"),
            ]

        def pulse(self, files):
            return self.pulses.pop(0)

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "add.py").write_text(
        "def add(a, b):\n    return a + b\n"
    )
    (tmp_path / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    )
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / name).write_text(
            f"from add import add\n\ndef test_{name[5]}():\n"
            "    assert add(1, 1) == 2\n"
        )

    pod = PythonLanguagePod(MagicMock(), tmp_path, OrchestratorDouble())
    events = []
    pod.set_event_sink(lambda kind, data: events.append((kind, data)))
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "tests" / "test_add.py",
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )

    pod.pre_build_check(spec)

    purposes = [
        data["purpose"]
        for kind, data in events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert purposes == [
        "guard baseline",
        "guard baseline: recheck 1",
        "guard baseline: recheck 2",
    ]
    assert pod.last_guard_selection["guards"] == ["test_b.py"]
    assert pod.last_guard_selection["skipped"] == [
        {"path": "test_a.py", "error": None, "output": "ERROR test_a.py\n"},
        {
            "path": "test_c.py",
            "error": None,
            "output": "FAILED test_c.py::test_c - boom\n",
        },
    ]


def test_unnamed_recheck_failure_falls_back_to_remaining_candidates(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self, initial):
            self.pulses = list(initial)
            self.calls = []

        def pulse(self, files):
            self.calls.append(sorted(files))
            if self.pulses:
                return self.pulses.pop(0)
            return PhaseResult(passed=True, output="1 passed")

    def make_project(project_root, initial):
        (project_root / "src").mkdir(parents=True)
        (project_root / "tests").mkdir()
        (project_root / "src" / "add.py").write_text(
            "def add(a, b):\n    return a + b\n"
        )
        (project_root / "tests" / "test_add.py").write_text(
            "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
        )
        for name in ("test_a.py", "test_b.py", "test_c.py"):
            (project_root / "tests" / name).write_text(
                f"from add import add\n\ndef test_{name[5]}():\n"
                "    assert add(1, 1) == 2\n"
            )

        orchestrator = OrchestratorDouble(initial)
        pod = PythonLanguagePod(MagicMock(), project_root, orchestrator)
        events = []
        pod.set_event_sink(lambda kind, data: events.append((kind, data)))
        spec = PodSpec(
            feature_requirement="add two numbers",
            test_file=project_root / "tests" / "test_add.py",
            implementation_file=project_root / "src" / "add.py",
            cycle_number=1,
        )
        return pod, orchestrator, events, spec

    first_pod, _, first_events, first_spec = make_project(
        tmp_path / "first",
        [
            PhaseResult(
                passed=False,
                output="FAILED test_b.py::test_b - x\n1 failed, 2 passed",
            ),
            PhaseResult(passed=False, output="1 failed"),
        ],
    )
    first_pod.pre_build_check(first_spec)

    first_purposes = [
        data["purpose"]
        for kind, data in first_events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert first_purposes == [
        "guard baseline",
        "guard baseline: recheck 1",
        "guard baseline: test_a.py",
        "guard baseline: test_c.py",
    ]
    assert first_pod.last_guard_selection["guards"] == ["test_a.py", "test_c.py"]

    second_pod, _, second_events, second_spec = make_project(
        tmp_path / "second",
        [PhaseResult(passed=False, output="mixed")],
    )
    second_pod.pre_build_check(second_spec)

    second_purposes = [
        data["purpose"]
        for kind, data in second_events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert second_purposes == [
        "guard baseline",
        "guard baseline: test_a.py",
        "guard baseline: test_b.py",
        "guard baseline: test_c.py",
    ]


def test_security_gate_failure_uses_individual_baseline_pulses(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self):
            self.first = True

        def pulse(self, files):
            if self.first:
                self.first = False
                return PhaseResult(
                    passed=False,
                    output="FAILED test_b.py::test_b - x",
                    error="Security gate: HIGH=1 MEDIUM=0 LOW=0",
                )
            return PhaseResult(passed=True, output="1 passed")

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "add.py").write_text(
        "def add(a, b):\n    return a + b\n"
    )
    (tmp_path / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    )
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / name).write_text(
            f"from add import add\n\ndef test_{name[5]}():\n"
            "    assert add(1, 1) == 2\n"
        )

    pod = PythonLanguagePod(MagicMock(), tmp_path, OrchestratorDouble())
    events = []
    pod.set_event_sink(lambda kind, data: events.append((kind, data)))
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "tests" / "test_add.py",
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )

    pod.pre_build_check(spec)

    purposes = [
        data["purpose"]
        for kind, data in events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert purposes == [
        "guard baseline",
        "guard baseline: test_a.py",
        "guard baseline: test_b.py",
        "guard baseline: test_c.py",
    ]


def test_guard_baseline_helpers_meet_ast_size_limits_and_scope():
    import ast
    from pathlib import Path

    source_path = next(
        parent / "acezero" / "agents" / "python_language_pod.py"
        for parent in Path(__file__).resolve().parents
        if (parent / "acezero" / "agents" / "python_language_pod.py").exists()
    )
    tree = ast.parse(source_path.read_text())

    module_functions = {
        node.name: node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    pod_class = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "PythonLanguagePod"
    )
    pod_methods = {
        node.name: node for node in pod_class.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    branch_types = (
        ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.ExceptHandler,
        ast.IfExp, ast.BoolOp, ast.Match,
    )

    def size(function):
        branches = sum(isinstance(node, branch_types) for node in ast.walk(function))
        lines = function.end_lineno - function.lineno + 1
        return branches, lines

    assert "_named_failures" in module_functions
    assert "_baseline_each" in pod_methods
    assert size(pod_methods["_baseline_guard_results"])[0] <= 12
    assert size(pod_methods["_baseline_guard_results"])[1] <= 60
    assert size(pod_methods["_baseline_each"])[0] <= 7
    assert size(pod_methods["_baseline_each"])[1] <= 40
    assert size(module_functions["_named_failures"])[0] <= 6
    assert size(module_functions["_named_failures"])[1] <= 25
    assert size(pod_methods["_guard_tests"])[0] <= 7
    assert size(pod_methods["_guard_tests"])[1] <= 56


def test_guard_digest_covers_sorted_targets_file_contents_and_sandbox():
    import hashlib
    import json

    import acezero.agents.python_language_pod as python_language_pod

    assert hasattr(python_language_pod, "_guard_digest")

    digest = python_language_pod._guard_digest(
        ["b.py", "a.py"],
        {"a.py": "x", "test_a.py": "y"},
        {"runner": "Double"},
    )
    expected = hashlib.sha256(
        json.dumps(
            {
                "targets": ["a.py", "b.py"],
                "files": {
                    "a.py": hashlib.sha256(b"x").hexdigest(),
                    "test_a.py": hashlib.sha256(b"y").hexdigest(),
                },
                "sandbox": {"runner": "Double"},
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    assert digest == expected
    assert python_language_pod._guard_digest(
        ["b.py", "a.py"],
        {"a.py": "x", "test_a.py": "z"},
        {"runner": "Double"},
    ) != digest
    assert python_language_pod._guard_digest(
        ["b.py", "a.py"],
        {"a.py": "x", "test_a.py": "y"},
        None,
    ) != digest
    assert python_language_pod._guard_digest(
        ["a.py"],
        {"a.py": "x", "test_a.py": "y"},
        {"runner": "Double"},
    ) != digest


def test_guard_baseline_cache_reuses_selection_in_a_new_pod(tmp_path):
    import json
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self, pulses):
            self.pulses = list(pulses)
            self.calls = []

        def pulse(self, files):
            self.calls.append(sorted(files))
            return self.pulses.pop(0) if self.pulses else PhaseResult(
                passed=True, output="1 passed"
            )

        def describe(self):
            return {"runner": "Double"}

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "add.py").write_text(
        "def add(a, b):\n    return a + b\n"
    )
    (tmp_path / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    )
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / name).write_text(
            f"from add import add\n\ndef test_{name[5]}():\n"
            "    assert add(1, 1) == 2\n"
        )

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "tests" / "test_add.py",
        implementation_file=tmp_path / "src" / "add.py",
        cycle_number=1,
    )
    first_orchestrator = OrchestratorDouble(
        [
            PhaseResult(
                passed=False,
                output=(
                    "test_a.py::test_a PASSED\n"
                    "FAILED test_b.py::test_b - assert 0 == 2\n"
                    "1 failed, 2 passed"
                ),
                error="exit 1",
            ),
            PhaseResult(passed=True, output="2 passed"),
            PhaseResult(passed=True, output="1 passed"),
        ]
    )
    first_pod = PythonLanguagePod(MagicMock(), tmp_path, first_orchestrator)
    first_events = []
    first_pod.set_event_sink(lambda kind, data: first_events.append((kind, data)))
    first_pod.pre_build_check(spec)

    second_orchestrator = OrchestratorDouble(
        [PhaseResult(passed=True, output="1 passed")]
    )
    second_pod = PythonLanguagePod(MagicMock(), tmp_path, second_orchestrator)
    second_events = []
    second_pod.set_event_sink(lambda kind, data: second_events.append((kind, data)))
    second_pod.pre_build_check(spec)

    baseline_purposes = [
        data["purpose"]
        for kind, data in second_events
        if kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose", "").startswith("guard baseline")
    ]
    assert baseline_purposes == []
    assert len(second_orchestrator.calls) == 1
    assert second_pod.last_guard_selection == first_pod.last_guard_selection

    cache_path = tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json"
    cache = json.loads(cache_path.read_text())
    assert cache["version"] == 1
    assert len(cache["entries"]) == 1
    entry = next(iter(cache["entries"].values()))
    assert entry["selection"] == second_pod.last_guard_selection
    assert isinstance(entry["saved"], float)


def test_guard_baseline_cache_misses_for_changed_file_and_sandbox(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class OrchestratorDouble:
        def __init__(self, runner):
            self.runner = runner
            self.pulses = [
                PhaseResult(
                    passed=False,
                    output="FAILED test_b.py::test_b - assert 0 == 2\n1 failed, 2 passed",
                    error="exit 1",
                ),
                PhaseResult(passed=True, output="2 passed"),
                PhaseResult(passed=True, output="1 passed"),
            ]

        def pulse(self, files):
            return self.pulses.pop(0)

        def describe(self):
            return {"runner": self.runner}

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    implementation = tmp_path / "src" / "add.py"
    implementation.write_text("def add(a, b):\n    return a + b\n")
    (tmp_path / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    )
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / name).write_text(
            f"from add import add\n\ndef test_{name[5]}():\n"
            "    assert add(1, 1) == 2\n"
        )

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "tests" / "test_add.py",
        implementation_file=implementation,
        cycle_number=1,
    )

    def run_baseline(runner):
        pod = PythonLanguagePod(
            MagicMock(), tmp_path, OrchestratorDouble(runner)
        )
        events = []
        pod.set_event_sink(lambda kind, data: events.append((kind, data)))
        pod.pre_build_check(spec)
        return [
            data["purpose"]
            for kind, data in events
            if kind == "pulse"
            and data.get("stage") == "start"
            and data.get("purpose", "").startswith("guard baseline")
        ]

    expected = ["guard baseline", "guard baseline: recheck 1"]
    assert run_baseline("Double") == expected

    implementation.write_text(implementation.read_text() + "# changed\n")
    assert run_baseline("Double") == expected
    assert run_baseline("Other") == expected

    import json

    cache_path = tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json"
    assert len(json.loads(cache_path.read_text())["entries"]) == 3


def test_broken_guard_baseline_cache_is_ignored_and_cache_write_failure_warns(tmp_path, caplog):
    import json
    import logging
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    class PassingOrchestrator:
        def __init__(self):
            self.calls = []

        def pulse(self, files):
            self.calls.append(sorted(files))
            return PhaseResult(passed=True, output="1 passed")

        def describe(self):
            return {"runner": "Double"}

    def make_project(root):
        (root / "src").mkdir(parents=True)
        (root / "tests").mkdir()
        (root / "src" / "add.py").write_text(
            "def add(a, b):\n    return a + b\n"
        )
        (root / "tests" / "test_add.py").write_text(
            "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
        )
        for name in ("test_a.py", "test_b.py", "test_c.py"):
            (root / "tests" / name).write_text(
                f"from add import add\n\ndef test_{name[5]}():\n"
                "    assert add(1, 1) == 2\n"
            )
        return PodSpec(
            feature_requirement="add two numbers",
            test_file=root / "tests" / "test_add.py",
            implementation_file=root / "src" / "add.py",
            cycle_number=1,
        )

    def check(root, spec):
        orchestrator = PassingOrchestrator()
        pod = PythonLanguagePod(MagicMock(), root, orchestrator)
        events = []
        pod.set_event_sink(lambda kind, data: events.append((kind, data)))
        result = pod.pre_build_check(spec)
        purposes = [
            data["purpose"]
            for kind, data in events
            if kind == "pulse"
            and data.get("stage") == "start"
            and data.get("purpose", "").startswith("guard baseline")
        ]
        return result, purposes

    spec = make_project(tmp_path)
    cache_path = tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text("not json")

    result, purposes = check(tmp_path, spec)

    assert purposes == ["guard baseline"]
    assert result.passed
    cache = json.loads(cache_path.read_text())
    assert cache["version"] == 1
    assert len(cache["entries"]) == 1

    digest, entry = next(iter(cache["entries"].items()))
    entry["selection"] = "oops"
    cache_path.write_text(json.dumps(cache))
    result, purposes = check(tmp_path, spec)

    assert purposes == ["guard baseline"]
    assert result.passed

    blocked_project = tmp_path / "blocked"
    blocked_spec = make_project(blocked_project)
    blocked_cache = blocked_project / ".ace" / "runs" / "cache"
    blocked_cache.parent.mkdir(parents=True, exist_ok=True)
    blocked_cache.write_text("not a directory")

    with caplog.at_level(logging.WARNING):
        result, _ = check(blocked_project, blocked_spec)

    assert result.passed
    warnings = [
        record for record in caplog.records
        if record.levelno == logging.WARNING
        and "guard-baseline cache" in record.getMessage()
    ]
    assert len(warnings) == 1


def test_guard_cache_write_failure_preserves_valid_cache_and_meets_source_contract(
    tmp_path, caplog
):
    import ast
    import json
    import logging
    from pathlib import Path
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    source_path = next(
        parent / "acezero" / "agents" / "python_language_pod.py"
        for parent in Path(__file__).resolve().parents
        if (parent / "acezero" / "agents" / "python_language_pod.py").exists()
    )
    source = source_path.read_text()
    tree = ast.parse(source)
    branch_types = (
        ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.ExceptHandler,
        ast.IfExp, ast.BoolOp, ast.Match,
    )
    named_functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and ("guard_cache" in node.name or "guard_digest" in node.name)
    ]
    for function in named_functions:
        assert sum(isinstance(node, branch_types) for node in ast.walk(function)) <= 8
        assert function.end_lineno - function.lineno + 1 <= 40

    guard_tests = next(
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_guard_tests"
    )
    assert sum(isinstance(node, branch_types) for node in ast.walk(guard_tests)) <= 7
    assert guard_tests.end_lineno - guard_tests.lineno + 1 <= 56
    assert any(
        isinstance(node, ast.FunctionDef) and node.name == "_guard_digest"
        for node in tree.body
    )
    assert any(
        isinstance(node, ast.Import) and any(alias.name == "os" for alias in node.names)
        for node in tree.body
    )
    # commit_to_disk is shared by every pod, in language_pod.py.
    shared_source = source_path.with_name("language_pod.py").read_text()
    commit = next(
        node for node in ast.parse(shared_source).body
        if isinstance(node, ast.FunctionDef) and node.name == "commit_to_disk"
    )
    commit_source = ast.get_source_segment(shared_source, commit)
    assert 'os.replace(tmp, dst)' in commit_source
    assert 'tmp = dst.with_suffix(".tmp")' in commit_source

    class PassingOrchestrator:
        def __init__(self):
            self.calls = []

        def pulse(self, files):
            self.calls.append(sorted(files))
            return PhaseResult(passed=True, output="1 passed")

        def describe(self):
            return {"runner": "Double"}

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    implementation = tmp_path / "src" / "add.py"
    implementation.write_text("def add(a, b):\n    return a + b\n")
    (tmp_path / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
    )
    (tmp_path / "tests" / "test_a.py").write_text(
        "from add import add\n\ndef test_a():\n    assert add(1, 1) == 2\n"
    )
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "tests" / "test_add.py",
        implementation_file=implementation,
        cycle_number=1,
    )

    first_pod = PythonLanguagePod(
        MagicMock(), tmp_path, PassingOrchestrator()
    )
    first_pod.pre_build_check(spec)

    cache_path = tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json"
    cache_bytes = cache_path.read_bytes()
    assert json.loads(cache_bytes)["version"] == 1
    assert len(json.loads(cache_bytes)["entries"]) == 1

    implementation.write_text(implementation.read_text() + "# changed\n")
    (cache_path.parent / "guard_baseline.json.tmp").mkdir()
    orchestrator = PassingOrchestrator()
    pod = PythonLanguagePod(MagicMock(), tmp_path, orchestrator)
    events = []
    pod.set_event_sink(lambda kind, data: events.append((kind, data)))

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        result = pod.pre_build_check(spec)

    assert result.passed
    assert any(
        kind == "pulse"
        and data.get("stage") == "start"
        and data.get("purpose") == "guard baseline"
        for kind, data in events
    )
    warnings = [
        record for record in caplog.records
        if record.levelno == logging.WARNING
        and "guard-baseline cache" in record.getMessage()
    ]
    assert len(warnings) == 1
    assert cache_path.read_bytes() == cache_bytes
