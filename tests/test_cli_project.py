# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for `ace project` (acezero/cli/main.py::cmd_project).

ProjectArchitect / ProjectBuilder / the LLM client are patched -- these check
cmd_project's own control flow.
"""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.main import _build_parser, cmd_project
from acezero.contracts.project_architect import ModuleSpec, ProjectPlan


def _args(**overrides):
    defaults = {
        "spec": None,
        "from_spec_dir": None,
        "project": Path("."),
        "model": None,
        "plan_only": False,
        "yes": True,
        "resume": False,
        "keep_going": False,
        "verbose": False,
        "playbook_id": None,
        "no_learn": True,
        "diff_editing": False,
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    spec = tmp_path / "app.spec"
    spec.write_text("build a todo app")
    return tmp_path, spec


def _plan():
    return ProjectPlan(
        spec="build a todo app",
        modules=[
            ModuleSpec("store", "persistence"),
            ModuleSpec("api", "http layer", depends_on=("store",)),
        ],
    )


def _patch_deps(plan=None, plan_ok=True, build_result=None):
    plan = plan or _plan()
    architect = MagicMock()
    architect.plan.return_value = SimpleNamespace(
        success=plan_ok, plan=plan if plan_ok else None, error=None if plan_ok else "bad spec",
    )
    builder = MagicMock()
    builder.build.return_value = build_result or SimpleNamespace(
        outcomes=[
            SimpleNamespace(name="store", status=_S("built"), cycles=1, error=None),
            SimpleNamespace(name="api", status=_S("built"), cycles=2, error=None),
        ],
        assembly_passed=True,
        assembly_failures=[],
        dependency_graph_path=None,
        success=True,
    )
    return (
        patch("acezero.contracts.project_architect.ProjectArchitect", return_value=architect),
        patch("acezero.cli.project_builder.ProjectBuilder", return_value=builder),
        patch("acezero.cli.factory.default_llm_client", return_value=SimpleNamespace(provider="ollama", model="q")),
        architect,
        builder,
    )


class _S(str):
    """Tiny stand-in for ModuleStatus (has .value)."""
    @property
    def value(self):
        return str(self)


class TestErrorPaths:
    def test_missing_spec_file(self, tmp_path, capsys):
        rc = cmd_project(_args(spec=tmp_path / "nope.spec", project=tmp_path))
        assert rc == 1
        assert "spec file not found" in capsys.readouterr().err

    def test_neither_spec_nor_spec_dir_given(self, tmp_path, capsys):
        rc = cmd_project(_args(spec=None, from_spec_dir=None, project=tmp_path))
        assert rc == 1
        assert "exactly one of" in capsys.readouterr().err

    def test_both_spec_and_spec_dir_given(self, project, capsys):
        root, spec = project
        rc = cmd_project(_args(spec=spec, from_spec_dir=root, project=root))
        assert rc == 1
        assert "exactly one of" in capsys.readouterr().err

    def test_missing_spec_dir(self, tmp_path, capsys):
        rc = cmd_project(_args(from_spec_dir=tmp_path / "nope", project=tmp_path))
        assert rc == 1
        assert "spec directory not found" in capsys.readouterr().err

    def test_missing_project_dir(self, project, capsys):
        _, spec = project
        rc = cmd_project(_args(spec=spec, project=Path("/does/not/exist")))
        assert rc == 1
        assert "project directory not found" in capsys.readouterr().err

    def test_planning_failure_returns_1(self, project, capsys):
        root, spec = project
        pa, pb, pl, *_ = _patch_deps(plan_ok=False)
        with pa, pb, pl:
            rc = cmd_project(_args(spec=spec, project=root))
        assert rc == 1
        assert "could not plan" in capsys.readouterr().err


@pytest.fixture
def structured_project(tmp_path):
    """A --from-spec-dir project: contracts/*.contract.yml, no free-text spec."""
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    contracts = tmp_path / "specs" / "contracts"
    contracts.mkdir(parents=True)
    (contracts / "db.contract.yml").write_text("module: db\ndepends_on: []\ndescription: storage\n")
    (contracts / "api.contract.yml").write_text(
        "module: api\ndepends_on: [db]\ndescription: http layer\n"
    )
    return tmp_path, tmp_path / "specs"


class TestFromSpecDir:
    def test_builds_the_plan_without_calling_the_llm_architect(self, structured_project, capsys):
        root, spec_dir = structured_project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl:
            rc = cmd_project(_args(from_spec_dir=spec_dir, project=root, plan_only=True))
        assert rc == 0
        architect.plan.assert_not_called()
        out = capsys.readouterr().out
        assert "db" in out and "api" in out
        assert str(spec_dir) in out

    def test_builds_and_reports_like_the_free_text_path(self, structured_project):
        root, spec_dir = structured_project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl:
            rc = cmd_project(_args(from_spec_dir=spec_dir, project=root))
        assert rc == 0
        builder.build.assert_called_once()
        plan_arg = builder.build.call_args[0][0]
        assert plan_arg.build_order == ["db", "api"]

    def test_sets_the_broadcaster_project_root(self, structured_project):
        # Regression: found live, running ace project from a different CWD
        # than --project -- broadcast_event() calls (which carry no
        # project_root of their own) must reach the real --project, not
        # wherever the process happens to be running from.
        root, spec_dir = structured_project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl, patch("acezero.ui.broadcaster.set_project_root") as mock_set:
            cmd_project(_args(from_spec_dir=spec_dir, project=root))
        mock_set.assert_called_once_with(root.resolve())

    def test_diff_editing_flag_forwarded_to_project_builder(self, structured_project):
        # ace project had no --diff-editing flag at all -- it was
        # hardcoded off for every non-scaffolded iterative-path module
        # regardless of .ace/config.yaml's diff_editing setting.
        root, spec_dir = structured_project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb as ProjectBuilderClass, pl:
            rc = cmd_project(_args(from_spec_dir=spec_dir, project=root, diff_editing=True))
        assert rc == 0
        kwargs = vars(ProjectBuilderClass.call_args.kwargs["options"])
        assert kwargs["diff_editing"] is True

    def test_no_diff_editing_flag_leaves_it_off(self, structured_project):
        root, spec_dir = structured_project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb as ProjectBuilderClass, pl:
            rc = cmd_project(_args(from_spec_dir=spec_dir, project=root))
        assert rc == 0
        kwargs = vars(ProjectBuilderClass.call_args.kwargs["options"])
        assert kwargs["diff_editing"] is False

    def test_project_config_dependency_settings_forwarded_to_project_builder(self, structured_project):
        # [R7]: features/dependency_policy.feature, "ace project passes
        # both settings from the project config" (written by hand: ace tdd's
        # sandbox has no podman for cmd_project to reach).
        root, spec_dir = structured_project
        (root / ".ace").mkdir()
        (root / ".ace" / "config.yaml").write_text(
            "import_allow: [subprocess]\nallowed_packages: [yaml]\n"
        )
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb as ProjectBuilderClass, pl:
            rc = cmd_project(_args(from_spec_dir=spec_dir, project=root))
        assert rc == 0
        kwargs = vars(ProjectBuilderClass.call_args.kwargs["options"])
        assert list(kwargs["import_allow"]) == ["subprocess"]
        assert list(kwargs["allowed_packages"]) == ["yaml"]

    def test_malformed_contract_yaml_is_reported_and_does_not_build(self, structured_project, capsys):
        root, spec_dir = structured_project
        (spec_dir / "contracts" / "bad.contract.yml").write_text("description: no module key\n")
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl:
            rc = cmd_project(_args(from_spec_dir=spec_dir, project=root))
        assert rc == 1
        builder.build.assert_not_called()
        assert "could not load structured spec" in capsys.readouterr().err


class TestPlanOnly:
    def test_plan_only_prints_dag_and_does_not_build(self, project, capsys):
        root, spec = project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl:
            rc = cmd_project(_args(spec=spec, project=root, plan_only=True))
        assert rc == 0
        builder.build.assert_not_called()
        out = capsys.readouterr().out
        assert "store" in out and "api" in out


class TestBuild:
    def test_builds_and_reports(self, project, capsys):
        root, spec = project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl:
            rc = cmd_project(_args(spec=spec, project=root))
        assert rc == 0
        builder.build.assert_called_once()
        _, kwargs = builder.build.call_args
        assert kwargs["stop_on_failure"] is True
        assert kwargs["resume"] is False

    def test_keep_going_flips_stop_on_failure(self, project):
        root, spec = project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl:
            cmd_project(_args(spec=spec, project=root, keep_going=True))
        _, kwargs = builder.build.call_args
        assert kwargs["stop_on_failure"] is False

    def test_declining_the_prompt_aborts(self, project, capsys):
        root, spec = project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, pl, patch("acezero.cli.main._confirm", return_value=False):
            rc = cmd_project(_args(spec=spec, project=root, yes=False))
        assert rc == 1
        builder.build.assert_not_called()
        assert "aborted" in capsys.readouterr().out

    def test_reports_dependency_graph_path_when_set(self, project, capsys):
        root, spec = project
        good = SimpleNamespace(
            outcomes=[SimpleNamespace(name="store", status=_S("built"), cycles=1, error=None)],
            assembly_passed=True, assembly_failures=[],
            dependency_graph_path=".ace/architecture_graph.json", success=True,
        )
        pa, pb, pl, architect, builder = _patch_deps(build_result=good)
        with pa, pb, pl:
            rc = cmd_project(_args(spec=spec, project=root))
        assert rc == 0
        out = capsys.readouterr().out
        assert f"Dependency graph: {root / '.ace/architecture_graph.json'}" in out

    def test_unsuccessful_build_returns_1(self, project):
        root, spec = project
        bad = SimpleNamespace(
            outcomes=[], assembly_passed=False, assembly_failures=["x"],
            dependency_graph_path=None, success=False,
        )
        pa, pb, pl, architect, builder = _patch_deps(build_result=bad)
        with pa, pb, pl:
            rc = cmd_project(_args(spec=spec, project=root))
        assert rc == 1


class TestModelOverride:
    def test_model_flag_builds_client_from_ref(self, project):
        root, spec = project
        pa, pb, pl, architect, builder = _patch_deps()
        with pa, pb, patch(
            "acezero.cli.factory.llm_client_from_ref",
            return_value=SimpleNamespace(provider="openrouter", model="qwen/qwen3-coder"),
        ) as from_ref:
            cmd_project(_args(spec=spec, project=root, model="openrouter/qwen/qwen3-coder"))
        from_ref.assert_called_once_with("openrouter/qwen/qwen3-coder")

    def test_bad_model_ref_rejected(self, project, capsys):
        root, spec = project
        rc = cmd_project(_args(spec=spec, project=root, model="justqwen"))
        assert rc == 1
        assert "<provider>/<model>" in capsys.readouterr().err


def _write_config(project_root: Path, yaml_text: str) -> None:
    ace_dir = project_root / ".ace"
    ace_dir.mkdir(exist_ok=True)
    (ace_dir / "config.yaml").write_text(yaml_text)


def _fake_from_ref(ref: str):
    """Stand-in for llm_client_from_ref: derives a distinguishable .model
    from the ref's second path segment, so different config fields resolve
    to distinguishable fake clients."""
    return SimpleNamespace(provider="openrouter", model=ref.split("/", 1)[1])


class TestRouting:
    """Model routing / role-based selection / escalation wiring."""

    def test_routes_via_the_registered_router_when_two_or_more_candidate_models(self, project, monkeypatch):
        # features/model_router_plugin.feature: the router comes from the
        # acezero.model_router plugin point.
        import acezero.plugins as plugins
        from tests.conftest import FakeEntryPoint, fake_entry_points

        root, spec = project
        _write_config(root, "candidate_models:\n  - openrouter/qwen/q1\n  - ollama/q2\n")
        pa, pb, pl, architect, builder = _patch_deps()
        router = MagicMock()
        router.route.return_value.selected_model = "ollama/q2"
        router.route.return_value.to_payload.return_value = {"selected_model": "ollama/q2"}
        monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("fake", value=lambda: router)))
        with pa, pb, pl, \
             patch("acezero.cli.factory.llm_client_from_ref", side_effect=_fake_from_ref):
            cmd_project(_args(spec=spec, project=root))
        router.route.assert_called_once()

    def test_model_flag_suppresses_routing(self, project, monkeypatch):
        import acezero.plugins as plugins
        from tests.conftest import FakeEntryPoint, fake_entry_points

        root, spec = project
        _write_config(root, "candidate_models:\n  - openrouter/qwen/q1\n  - ollama/q2\n")
        pa, pb, pl, architect, builder = _patch_deps()
        router = MagicMock()
        monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("fake", value=lambda: router)))
        with pa, pb, pl, \
             patch("acezero.cli.factory.llm_client_from_ref", side_effect=_fake_from_ref):
            cmd_project(_args(spec=spec, project=root, model="openrouter/override"))
        router.route.assert_not_called()

    def test_distinct_architect_and_worker_models_reach_the_builder(self, project):
        root, spec = project
        _write_config(root, "architect_model: openrouter/big\nworker_model: openrouter/small\n")
        pa, _, pl, architect, builder = _patch_deps()
        with pa, pl, \
             patch("acezero.cli.project_builder.ProjectBuilder", return_value=builder) as PB, \
             patch("acezero.cli.factory.llm_client_from_ref", side_effect=_fake_from_ref):
            cmd_project(_args(spec=spec, project=root))
        kwargs = vars(PB.call_args.kwargs["options"])
        assert kwargs["llm_client"].model == "big"  # architect_llm
        assert kwargs["worker_llm"].model == "small"
        # repair falls back to worker_model when repair_model is unset
        assert kwargs["repair_llm"].model == "small"

    def test_model_flag_suppresses_config_architect_and_worker_models(self, project):
        root, spec = project
        _write_config(root, "architect_model: openrouter/big\nworker_model: openrouter/small\n")
        pa, _, pl, architect, builder = _patch_deps()
        with pa, pl, \
             patch("acezero.cli.project_builder.ProjectBuilder", return_value=builder) as PB, \
             patch("acezero.cli.factory.llm_client_from_ref", side_effect=_fake_from_ref):
            cmd_project(_args(spec=spec, project=root, model="openrouter/override"))
        kwargs = vars(PB.call_args.kwargs["options"])
        assert kwargs["llm_client"].model == "override"
        assert kwargs["worker_llm"].model == "override"

    def test_escalation_model_stays_independent_of_model_flag(self, project):
        root, spec = project
        _write_config(root, "escalation_model: openrouter/strong\n")
        pa, _, pl, architect, builder = _patch_deps()
        with pa, pl, \
             patch("acezero.cli.project_builder.ProjectBuilder", return_value=builder) as PB, \
             patch("acezero.cli.factory.llm_client_from_ref", side_effect=_fake_from_ref):
            cmd_project(_args(spec=spec, project=root, model="openrouter/override"))
        kwargs = vars(PB.call_args.kwargs["options"])
        assert kwargs["escalation_llm"].model == "strong"

    def test_no_escalation_model_means_none_reaches_the_builder(self, project):
        root, spec = project
        pa, _, pl, architect, builder = _patch_deps()
        with pa, pl, \
             patch("acezero.cli.project_builder.ProjectBuilder", return_value=builder) as PB, \
             patch("acezero.cli.factory.llm_client_from_ref", side_effect=_fake_from_ref):
            cmd_project(_args(spec=spec, project=root))
        kwargs = vars(PB.call_args.kwargs["options"])
        assert kwargs["escalation_llm"] is None


def test_parser_wires_project_subcommand():
    ns = _build_parser().parse_args(
        ["project", "s.spec", "--plan-only", "-y", "--resume", "--model", "ollama/q:7b"]
    )
    assert ns.command == "project"
    assert ns.plan_only and ns.yes and ns.resume
    assert ns.model == "ollama/q:7b"


def test_parser_wires_from_spec_dir_and_makes_spec_optional():
    ns = _build_parser().parse_args(["project", "--from-spec-dir", "specs/", "--project", "p"])
    assert ns.spec is None
    assert ns.from_spec_dir == Path("specs/")
    assert ns.project == Path("p")
