# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Issue #115 glue: the `entry` setting (.ace/config.yaml, `ace project
--entry`) marks the module run as `python <entry>.py`. ProjectBuilder builds
it with build_module(..., entry=True) and adds a script run to assembly.
Hand-written: ace tdd's sandbox cannot reach cmd_project. The script run
itself was checked against the real Podman sandbox on 2026-11-15 (a module
missing `import argparse` passes assembly without it and fails with it)."""

from types import SimpleNamespace

import pytest

from acezero.cli.config import ProjectConfig
from acezero.cli.main import cmd_project
from acezero.cli.project_assembly import ENTRY_SMOKE_TEST, entry_smoke_test
from acezero.cli.project_builder import ProjectBuilder
from acezero.cli.project_options import ProjectOptions
from acezero.contracts.project_architect import ModuleSpec, ProjectPlan
from tests.test_cli_project import _args, _patch_deps
from tests.test_project_builder import FakeArchitect


class EntryRecordingBuilder:
    def __init__(self):
        self.entry_by_module: dict[str, bool] = {}

    def build_module(self, contract, dep_modules=None, known_project_modules=None, **kw):
        self.entry_by_module[contract.name] = kw.get("entry", False)
        code = f"def {contract.name}_fn():\n    return 1\n"
        return SimpleNamespace(success=True, module_code=code, total_cycles=1, error=None)


def _build(tmp_path, entry):
    calls = []

    def assembler(test_dir, src_dir, **kw):
        calls.append(kw)
        return True, []

    builder = EntryRecordingBuilder()
    project = ProjectBuilder(
        options=ProjectOptions(llm_client=object(), entry=entry),
        architect_factory=lambda: FakeArchitect(),
        builder_factory=lambda: builder,
        assembler=assembler,
    )
    plan = ProjectPlan(spec="x", modules=[
        ModuleSpec("core", "the core module"),
        ModuleSpec("cli", "the cli module", depends_on=("core",)),
    ])
    project.build(plan, tmp_path, tmp_path / "src", tmp_path / "tests")
    return builder.entry_by_module, calls


def test_only_the_entry_module_is_built_with_entry_true_and_assembly_runs_it(tmp_path):
    entry_by_module, calls = _build(tmp_path, "cli")

    assert entry_by_module == {"core": False, "cli": True}
    assert calls == [{"extra_tests": {ENTRY_SMOKE_TEST: entry_smoke_test("cli")}}]


def test_without_an_entry_nothing_changes(tmp_path):
    entry_by_module, calls = _build(tmp_path, "")

    assert entry_by_module == {"core": False, "cli": False}
    assert calls == [{"extra_tests": {}}]


def test_an_entry_the_plan_lacks_adds_no_script_run(tmp_path):
    _, calls = _build(tmp_path, "main")

    assert calls == [{"extra_tests": {}}]


def test_the_script_run_is_a_valid_pytest_file_naming_the_entry():
    source = entry_smoke_test("backup_scheduler")

    compile(source, ENTRY_SMOKE_TEST, "exec")
    assert "'backup_scheduler.py'" in source
    assert "'--help'" in source
    assert ENTRY_SMOKE_TEST.startswith("test_")


def test_config_loads_entry_and_rejects_a_non_module_name(tmp_path):
    (tmp_path / ".ace").mkdir()
    config_file = tmp_path / ".ace" / "config.yaml"
    assert ProjectConfig.load(tmp_path).entry == ""

    config_file.write_text("entry: backup_scheduler\n")
    assert ProjectConfig.load(tmp_path).entry == "backup_scheduler"

    config_file.write_text("entry: backup-scheduler.py\n")
    with pytest.raises(ValueError, match="entry: 'backup-scheduler.py' is not a module name"):
        ProjectConfig.load(tmp_path)


@pytest.fixture
def spec_project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    spec = tmp_path / "spec.md"
    spec.write_text("a tool\n")
    return tmp_path, spec


def _cmd(root, spec, **overrides):
    pa, pb, pl, architect, builder = _patch_deps()
    with pa, pb as ProjectBuilderClass, pl:
        rc = cmd_project(_args(spec=spec, project=root, **overrides))
    return rc, vars(ProjectBuilderClass.call_args.kwargs["options"]) if ProjectBuilderClass.call_args else None


def test_cmd_project_forwards_the_config_entry_and_the_flag_beats_it(spec_project):
    root, spec = spec_project
    (root / ".ace").mkdir()
    (root / ".ace" / "config.yaml").write_text("entry: store\n")

    rc, kwargs = _cmd(root, spec)
    assert rc == 0 and kwargs["entry"] == "store"

    rc, kwargs = _cmd(root, spec, entry="api")
    assert rc == 0 and kwargs["entry"] == "api"


def test_cmd_project_warns_when_the_plan_has_no_entry_module(spec_project, capsys):
    root, spec = spec_project

    rc, kwargs = _cmd(root, spec, entry="missing")

    assert rc == 0 and kwargs["entry"] == "missing"
    assert ("warning: the plan has no module named missing; "
            "the entry-module checks will not run") in capsys.readouterr().err


def test_cmd_project_rejects_a_non_module_entry(spec_project, capsys):
    root, spec = spec_project

    rc, kwargs = _cmd(root, spec, entry="cli.py")

    assert rc == 1 and kwargs is None
    assert "error: --entry 'cli.py' is not a module name" in capsys.readouterr().err
