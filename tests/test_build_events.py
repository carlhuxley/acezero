# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import importlib.util
from datetime import UTC, datetime
from pathlib import Path

from acezero.ui.build_events import KINDS, SCHEMA_VERSION, BuildEventLog, read_events


def test_build_event_logs_use_unique_timestamped_filenames(tmp_path):
    fixed_time = datetime(2026, 11, 18, 16, 44, 19, 123000, tzinfo=UTC)
    def clock():
        return fixed_time

    first = BuildEventLog(tmp_path, "build_events", run_id="r1", clock=clock)
    first_path = tmp_path / ".ace/runs/build_events.20261118T164419Z.events.jsonl"
    assert first.path == first_path
    assert first_path.exists()
    assert first_path.read_text() == ""
    assert first.run_id == "r1"

    second = BuildEventLog(tmp_path, "build_events", run_id="r1", clock=clock)
    third = BuildEventLog(tmp_path, "build_events", run_id="r1", clock=clock)

    assert second.path == tmp_path / ".ace/runs/build_events.20261118T164419Z-2.events.jsonl"
    assert third.path == tmp_path / ".ace/runs/build_events.20261118T164419Z-3.events.jsonl"
    assert first_path.read_text() == ""


def test_build_event_logs_ensure_runs_ignore_is_appended_once(tmp_path):
    first = BuildEventLog(tmp_path, "build_events")
    ignore_path = tmp_path / ".ace/runs/.gitignore"
    assert ignore_path.read_text() == "*.events.jsonl\n"

    second = BuildEventLog(tmp_path, "build_events")
    assert ignore_path.read_text() == "*.events.jsonl\n"
    first.close()
    second.close()

    patch_project = tmp_path / "patch-project"
    patch_ignore = patch_project / ".ace/runs/.gitignore"
    patch_ignore.parent.mkdir(parents=True, exist_ok=True)
    patch_ignore.write_text("*.patch")

    log = BuildEventLog(patch_project, "build_events")
    assert patch_ignore.read_text() == "*.patch\n*.events.jsonl\n"
    log.close()


def test_build_event_log_emits_ordered_events_with_emit_times(tmp_path):
    import json

    times = iter(
        [
            datetime(2026, 11, 18, 16, 44, 19, 0, tzinfo=UTC),
            datetime(2026, 11, 18, 16, 44, 19, 250000, tzinfo=UTC),
            datetime(2026, 11, 18, 16, 44, 20, 500000, tzinfo=UTC),
        ]
    )
    log = BuildEventLog(tmp_path, "f", run_id="r1", clock=lambda: next(times))

    log.emit("build_start", data={"model": "m"})
    lines = log.path.read_text().splitlines()
    assert len(lines) == 1
    first = json.loads(lines[0])
    assert list(first) == [
        "schema",
        "run_id",
        "seq",
        "time",
        "kind",
        "scenario",
        "cycle",
        "phase",
        "data",
    ]
    assert first == {
        "schema": 1,
        "run_id": "r1",
        "seq": 0,
        "time": "2026-11-18T16:44:19.250+00:00",
        "kind": "build_start",
        "scenario": None,
        "cycle": None,
        "phase": None,
        "data": {"model": "m"},
    }

    log.emit("phase_end", scenario="S one", cycle=2, phase="GREEN")
    lines = log.path.read_text().splitlines()
    assert len(lines) == 2
    second = json.loads(lines[1])
    assert second["seq"] == 1
    assert second["time"] == "2026-11-18T16:44:20.500+00:00"
    assert second["scenario"] == "S one"
    assert second["cycle"] == 2
    assert second["phase"] == "GREEN"
    assert second["data"] == {}

    log.close()


def test_build_event_log_preserves_path_long_code_and_unicode_data(tmp_path):
    import json

    log = BuildEventLog(tmp_path, "f", run_id="r1")
    code = "x = 1\n" * 20000
    log.emit(
        "test_code",
        data={"path": Path("tests/test_x.py"), "code": code, "note": "café"},
    )

    text = log.path.read_text()
    event = json.loads(text)
    assert event["data"] == {
        "path": "tests/test_x.py",
        "code": code,
        "note": "café",
    }
    assert "café" in text and r"caf\u00e9" not in text
    log.close()


def test_build_event_log_rejects_unknown_kind_without_consuming_sequence(tmp_path):
    import json

    import pytest

    log = BuildEventLog(tmp_path, "f", run_id="r1")

    with pytest.raises(ValueError) as exc_info:
        log.emit("phase_begin")
    assert str(exc_info.value) == "unknown build event kind: 'phase_begin'"
    assert log.path.read_text() == ""

    log.emit("build_start")
    event = json.loads(log.path.read_text())
    assert event["seq"] == 0
    log.close()


def test_build_event_log_disables_cleanly_when_ace_is_a_file(tmp_path, caplog):
    ace_path = tmp_path / ".ace"
    ace_path.write_text("not a directory")
    def clock():
        return datetime(2026, 11, 18, 16, 44, 19, tzinfo=UTC)
    caplog.set_level("WARNING", logger="acezero.ui.build_events")

    log = BuildEventLog(tmp_path, "f", run_id="r1", clock=clock)
    warnings = [
        record
        for record in caplog.records
        if record.name == "acezero.ui.build_events" and record.levelname == "WARNING"
    ]
    assert len(warnings) == 1

    log.emit("build_start")
    log.close()
    log.close()

    warnings = [
        record
        for record in caplog.records
        if record.name == "acezero.ui.build_events" and record.levelname == "WARNING"
    ]
    assert len(warnings) == 1


def test_build_event_log_disables_after_write_failure_and_closes_context_file(
    tmp_path, caplog
):
    class FailingWriter:
        def __init__(self):
            self.write_calls = 0

        def write(self, text):
            self.write_calls += 1
            raise OSError("disk full")

        def flush(self):
            pass

        def close(self):
            pass

    caplog.set_level("WARNING", logger="acezero.ui.build_events")
    log = BuildEventLog(tmp_path, "f", run_id="r1")
    original_file = log._file
    failing_writer = FailingWriter()
    log._file = failing_writer

    log.emit("build_start")
    log.emit("build_end")

    warnings = [
        record
        for record in caplog.records
        if record.name == "acezero.ui.build_events" and record.levelname == "WARNING"
    ]
    assert len(warnings) == 1
    assert failing_writer.write_calls == 1

    log.close()
    log.emit("build_end")
    assert failing_writer.write_calls == 1
    warnings = [
        record
        for record in caplog.records
        if record.name == "acezero.ui.build_events" and record.levelname == "WARNING"
    ]
    assert len(warnings) == 1
    original_file.close()

    with BuildEventLog(tmp_path, "managed", run_id="r1") as managed_log:
        managed_file = managed_log._file
    assert managed_file.closed


def test_read_events_skips_incomplete_tail_and_blank_lines(tmp_path):
    import json

    log = BuildEventLog(tmp_path, "f", run_id="r1")
    for kind in ("build_start", "phase_start", "build_end"):
        log.emit(kind)
    log.close()

    parsed_lines = [json.loads(line) for line in log.path.read_text().splitlines()]
    assert [event["seq"] for event in parsed_lines] == [0, 1, 2]
    assert read_events(log.path) == parsed_lines

    log.path.write_text(log.path.read_text() + '{"schema": 1, "seq": 3, "ki')
    assert read_events(log.path) == parsed_lines

    lines = log.path.read_text().splitlines()
    lines.insert(1, "")
    log.path.write_text("\n".join(lines))
    assert read_events(log.path) == parsed_lines


def test_read_events_rejects_non_object_lines_and_newer_schema(tmp_path):
    import json

    import pytest

    valid_event = json.dumps({"schema": 1, "kind": "build_start"})
    corrupt_path = tmp_path / "corrupt.events.jsonl"
    corrupt_path.write_text(f'{valid_event}\nnot json\n{valid_event}\n')
    with pytest.raises(ValueError) as exc_info:
        read_events(corrupt_path)
    assert str(exc_info.value) == f"{corrupt_path}:2: not a JSON object"

    array_path = tmp_path / "array.events.jsonl"
    array_path.write_text("[1, 2]\n")
    with pytest.raises(ValueError) as exc_info:
        read_events(array_path)
    assert str(exc_info.value) == f"{array_path}:1: not a JSON object"

    newer_path = tmp_path / "newer.events.jsonl"
    newer_path.write_text(json.dumps({"schema": 2}) + "\n")
    with pytest.raises(ValueError) as exc_info:
        read_events(newer_path)
    assert str(exc_info.value) == f"{newer_path}:1: schema 2 is newer than 1"


def test_build_event_log_r7_has_exact_methods_signatures_and_none_returns(tmp_path):
    project_root = Path(__file__).resolve().parent
    if not (project_root / "acezero" / "ui" / "build_events.py").exists():
        project_root = project_root.parent

    tree = ast.parse(
        (project_root / "acezero" / "ui" / "build_events.py").read_text()
    )
    build_event_log = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "BuildEventLog"
    )
    methods = {
        node.name: node
        for node in build_event_log.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert {
        name
        for name in methods
        if not (name.startswith("_") and not name.startswith("__"))
    } == {"__init__", "__enter__", "__exit__", "emit", "close"}

    expected_parameters = {
        "__init__": [
            ("project_root", "positional", "Path | str", None),
            ("feature_stem", "positional", "str", None),
            ("run_id", "keyword", "str | None", "None"),
            ("clock", "keyword", "Callable[[], datetime] | None", "None"),
        ],
        "emit": [
            ("kind", "positional", "str", None),
            ("scenario", "keyword", "str | None", "None"),
            ("cycle", "keyword", "int | None", "None"),
            ("phase", "keyword", "str | None", "None"),
            ("data", "keyword", "dict | None", "None"),
        ],
    }

    for method_name, expected in expected_parameters.items():
        method = methods[method_name]
        assert method.args.vararg is None
        assert method.args.kwarg is None

        positional_defaults = dict(
            zip(
                [arg.arg for arg in method.args.args[-len(method.args.defaults) :]]
                if method.args.defaults
                else [],
                method.args.defaults,
                strict=True,
            )
        )
        parameters = []
        for arg in method.args.args[1:]:
            default = positional_defaults.get(arg.arg)
            parameters.append(
                (
                    arg.arg,
                    "positional",
                    ast.unparse(arg.annotation) if arg.annotation else None,
                    ast.unparse(default) if default else None,
                )
            )
        for arg, default in zip(method.args.kwonlyargs, method.args.kw_defaults, strict=True):
            parameters.append(
                (
                    arg.arg,
                    "keyword",
                    ast.unparse(arg.annotation) if arg.annotation else None,
                    ast.unparse(default) if default else None,
                )
            )

        assert parameters == expected
        assert ast.unparse(method.returns) == "None"

    def clock():
        return datetime(2026, 11, 18, 16, 44, 19, tzinfo=UTC)
    log = BuildEventLog(tmp_path, "a.b", run_id="r1", clock=clock)
    assert log.path.name.startswith("a.b.")
    assert log.emit("build_start") is None
    assert log.close() is None


def test_build_event_log_keeps_path_project_root_when_disabled(tmp_path):
    fixed_time = datetime(2026, 11, 18, 16, 44, 19, tzinfo=UTC)

    def clock():
        return fixed_time

    log = BuildEventLog(str(tmp_path), "f", run_id="r1", clock=clock)
    assert log.project_root == tmp_path
    assert isinstance(log.project_root, Path)
    log.close()

    runs_path = tmp_path / ".ace" / "runs"
    (runs_path / ".gitignore").unlink()
    log.path.unlink()
    runs_path.rmdir()
    ace_path = tmp_path / ".ace"
    ace_path.rmdir()
    ace_path.write_text("not a directory")

    disabled_log = BuildEventLog(str(tmp_path), "f", run_id="r1", clock=clock)
    assert disabled_log.project_root == tmp_path
    assert isinstance(disabled_log.project_root, Path)


def test_build_event_module_is_stdlib_only_with_exact_public_exports():
    project_root = Path(__file__).resolve().parent
    if not (project_root / "acezero" / "ui" / "build_events.py").exists():
        project_root = project_root.parent
    source_path = project_root / "acezero" / "ui" / "build_events.py"
    tree = ast.parse(source_path.read_text())

    stdlib_root = Path(ast.__file__).resolve().parent
    imports = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    for node in imports:
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            assert node.level == 0
            modules = [node.module] if node.module else []
        for module in modules:
            assert module and not module.startswith("acezero")
            spec = importlib.util.find_spec(module.split(".", 1)[0])
            assert spec is not None
            assert spec.origin in {"built-in", "frozen"} or (
                spec.origin is not None
                and Path(spec.origin).resolve().is_relative_to(stdlib_root)
            )

    def target_names(target):
        if isinstance(target, ast.Name):
            return {target.id}
        if isinstance(target, (ast.Tuple, ast.List)):
            return set().union(*(target_names(item) for item in target.elts))
        return set()

    public_names = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            public_names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                public_names.update(target_names(target))
    assert {name for name in public_names if not name.startswith("_")} == {
        "SCHEMA_VERSION",
        "KINDS",
        "BuildEventLog",
        "read_events",
    }

    assert SCHEMA_VERSION == 1
    assert KINDS == frozenset(
        {
            "build_start",
            "build_end",
            "guard_selection",
            "phase_start",
            "phase_end",
            "prompt_context",
            "test_code",
            "code_diff",
            "pulse",
            "red_rejected",
            "cognitive_trace",
            "bullets_retrieved",
            "bullet_learned",
            "bullet_retired",
            "record_written",
            "reply_delta",
            "scenario_start",
            "scenario_end",
            "build_step",
            "mutation_advice",
            "test_planned",
        }
    )
