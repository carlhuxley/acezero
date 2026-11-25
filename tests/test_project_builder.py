# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/cli/project_builder.py.

ModuleArchitect, ModuleTDDBuilder and the Podman assembly run are all injected
as fakes -- no LLM / container.
"""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.iterative_module_build import dependency_context
from acezero.cli.module_status_store import MODULE_STATUS_RELPATH
from acezero.cli.project_assembly import run_assembly
from acezero.cli.project_builder import (
    ModuleStatus,
    ProjectBuilder,
)
from acezero.cli.project_options import ProjectOptions
from acezero.contracts.module_architect import FunctionSpec, IntegrationTest, ModuleContract
from acezero.contracts.module_contract_schema import ContractDocument
from acezero.contracts.project_architect import ModuleSpec, ProjectPlan


def _contract(name: str) -> ModuleContract:
    return ModuleContract(
        id=f"{name}-1",
        name=name,
        description=f"the {name} module",
        shared_state="",
        functions=[FunctionSpec(f"{name}_fn", "() -> int", "does a thing")],
        integration_tests=[IntegrationTest(f"{name}_works", "", [f"{name}_fn()"], "True")],
        complexity=1,
    )


class FakeArchitect:
    def __init__(self, fail: set[str] | None = None):
        self.fail = fail or set()
        self.seen: list[tuple[str, object]] = []
        self.seen_contract_yaml: list[str | None] = []

    def generate_module_contract(
        self, *, requirement, context=None, contract_yaml=None, existing_code=None,
    ):
        self.seen.append((requirement, context))
        self.seen_contract_yaml.append(contract_yaml)
        name = requirement.split()[1]  # "the <name> module"
        if name in self.fail:
            return SimpleNamespace(success=False, contract=None, error="architect boom")
        return SimpleNamespace(success=True, contract=_contract(name), error=None)


class FakeBuilder:
    def __init__(self, fail: set[str] | None = None):
        self.fail = fail or set()
        self.seen_deps: list[dict[str, str]] = []
        self.seen_known_project_modules: list[set[str]] = []

    def build_module(
        self, contract, dep_modules=None, known_project_modules=None, entry=False,
    ):
        self.seen_deps.append(dep_modules or {})
        self.seen_known_project_modules.append(known_project_modules or set())
        ok = contract.name not in self.fail
        return SimpleNamespace(
            success=ok,
            module_code=f"def {contract.name}_fn():\n    return 1\n",
            total_cycles=2,
            error=None if ok else "green failed",
            learned_bullets=["b1", "b2"] if ok else [],
        )


class FlakyBuilder:
    """Fails a module's first build, succeeds on the next attempt --
    models the shape of a bug Reflector/Curator's fresh bullets actually fix."""

    def __init__(self, fail_first: set[str] | None = None):
        self.fail_first = fail_first or set()
        self.attempts: dict[str, int] = {}

    def build_module(
        self, contract, dep_modules=None, known_project_modules=None, entry=False,
    ):
        n = self.attempts.get(contract.name, 0) + 1
        self.attempts[contract.name] = n
        if contract.name in self.fail_first and n == 1:
            return SimpleNamespace(
                success=False, module_code="", total_cycles=1,
                error="green failed", learned_bullets=[],
            )
        return SimpleNamespace(
            success=True, module_code=f"def {contract.name}_fn():\n    return 1\n",
            total_cycles=1, error=None, learned_bullets=["b1"],
        )


class ConstantEmittingBuilder:
    """Every module it builds defines the same top-level constant -- models
    the #56 shape (two independently-built modules each needing "the data
    file path" as a constant)."""

    def build_module(
        self, contract, dep_modules=None, known_project_modules=None, entry=False,
    ):
        code = f"DATA_FILE: str = 'shared.json'\ndef {contract.name}_fn():\n    return 1\n"
        return SimpleNamespace(success=True, module_code=code, total_cycles=1, error=None)


class SiblingCallingBuilder:
    """Emits `web` code that calls core_fn() regardless of what the plan
    declared — models the #30 'plan under-specified the DAG' shape."""

    def __init__(self):
        self.calls: list[tuple[str, set[str]]] = []

    def build_module(
        self, contract, dep_modules=None, known_project_modules=None, entry=False,
    ):
        self.calls.append((contract.name, set(dep_modules or {})))
        code = (
            "def web_fn():\n    return core_fn() + 1\n"
            if contract.name == "web"
            else f"def {contract.name}_fn():\n    return 1\n"
        )
        return SimpleNamespace(success=True, module_code=code, total_cycles=1, error=None)


def _plan(*modules: ModuleSpec) -> ProjectPlan:
    return ProjectPlan(spec="x", modules=list(modules))


@pytest.fixture
def dirs(tmp_path):
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    return tmp_path, src, tests


def _builder(dirs, *, architect, builder, assembler=lambda t, s, **kw: (True, [])):
    return ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=lambda: architect,
        builder_factory=lambda: builder,
        assembler=assembler,
    )


def test_builds_modules_in_topological_order(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("api", "the api module", depends_on=("db",)),
        ModuleSpec("db", "the db module"),
    )
    arch = FakeArchitect()
    pb = _builder(dirs, architect=arch, builder=FakeBuilder())
    result = pb.build(plan, root, src, tests)

    assert [o.name for o in result.outcomes] == ["db", "api"]
    assert all(o.status is ModuleStatus.BUILT for o in result.outcomes)
    assert (src / "db.py").exists() and (src / "api.py").exists()


def test_a_modules_contract_yaml_reaches_the_architect_call(dirs):
    """Issue #57 follow-up: a --from-spec-dir module's formal contract text
    must reach ModuleArchitect, not just its one-line description."""
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("db", "the db module", contract_yaml="module: db\ndepends_on: []\n"),
        ModuleSpec("api", "the api module", depends_on=("db",), contract_yaml=None),
    )
    arch = FakeArchitect()
    pb = _builder(dirs, architect=arch, builder=FakeBuilder())
    result = pb.build(plan, root, src, tests)

    assert arch.seen_contract_yaml == ["module: db\ndepends_on: []\n", None]
    assert (tests / "test_db.py").exists() and (tests / "test_api.py").exists()
    assert result.assembly_passed is True
    assert result.success


def test_downstream_module_is_blocked_when_a_dependency_fails(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("api", "the api module", depends_on=("db",)),
        ModuleSpec("db", "the db module"),
    )
    pb = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder(fail={"db"}))
    result = pb.build(plan, root, src, tests, stop_on_failure=True)

    by_name = {o.name: o for o in result.outcomes}
    assert by_name["db"].status is ModuleStatus.FAILED
    assert by_name["api"].status is ModuleStatus.BLOCKED
    assert result.assembly_passed is None  # not run when a module failed
    assert result.success is False


def test_keep_going_still_attempts_independent_modules(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("a", "the a module"),
        ModuleSpec("b", "the b module"),
        ModuleSpec("c", "the c module", depends_on=("a",)),
    )
    pb = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder(fail={"a"}))
    result = pb.build(plan, root, src, tests, stop_on_failure=False)

    by_name = {o.name: o for o in result.outcomes}
    assert by_name["a"].status is ModuleStatus.FAILED
    assert by_name["b"].status is ModuleStatus.BUILT       # independent, still built
    assert by_name["c"].status is ModuleStatus.BLOCKED     # depends on failed a


def test_resume_skips_modules_whose_files_exist(dirs):
    root, src, tests = dirs
    src.mkdir()
    tests.mkdir()
    (src / "db.py").write_text("x = 1\n")
    (tests / "test_db.py").write_text("def test_x(): pass\n")
    plan = _plan(ModuleSpec("db", "the db module"), ModuleSpec("api", "the api module", depends_on=("db",)))
    arch = FakeArchitect()
    pb = _builder(dirs, architect=arch, builder=FakeBuilder())
    result = pb.build(plan, root, src, tests, resume=True)

    by_name = {o.name: o for o in result.outcomes}
    assert by_name["db"].status is ModuleStatus.SKIPPED
    assert by_name["api"].status is ModuleStatus.BUILT
    assert [r for r, _ in arch.seen] == ["the api module"]  # db never sent to architect


def test_a_failed_module_is_retried_once_automatically(dirs):
    """Issue #52: a failure already ran Reflector/Curator, writing fresh
    playbook bullets diagnosing it -- retry once with that guidance instead
    of stopping immediately."""
    root, src, tests = dirs
    plan = _plan(ModuleSpec("db", "the db module"))
    fb = FlakyBuilder(fail_first={"db"})
    pb = _builder(dirs, architect=FakeArchitect(), builder=fb)
    result = pb.build(plan, root, src, tests, stop_on_failure=True)

    assert result.outcomes[0].status is ModuleStatus.BUILT
    assert fb.attempts["db"] == 2


def test_a_permanently_failing_module_is_only_retried_once(dirs):
    root, src, tests = dirs
    plan = _plan(ModuleSpec("db", "the db module"))
    fb = FakeBuilder(fail={"db"})
    pb = _builder(dirs, architect=FakeArchitect(), builder=fb)
    result = pb.build(plan, root, src, tests, stop_on_failure=True)

    assert result.outcomes[0].status is ModuleStatus.FAILED
    assert len(fb.seen_deps) == 2  # one retry, not an unbounded loop


def test_module_status_is_persisted_after_build(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("db", "the db module"),
        ModuleSpec("api", "the api module", depends_on=("db",)),
    )
    pb = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder(fail={"api"}))
    pb.build(plan, root, src, tests, stop_on_failure=False)

    status = json.loads((root / MODULE_STATUS_RELPATH).read_text())
    assert status == {"db": "built", "api": "failed"}


def test_resume_rebuilds_a_module_that_previously_failed(dirs):
    """A stale src/test file pair left behind by a failed build must not be
    treated as a pass just because --resume sees files on disk (issue #52)."""
    root, src, tests = dirs
    src.mkdir()
    tests.mkdir()
    (src / "db.py").write_text("# broken from a prior failed attempt\n")
    (tests / "test_db.py").write_text("def test_x(): assert False\n")
    (root / MODULE_STATUS_RELPATH).parent.mkdir(parents=True, exist_ok=True)
    (root / MODULE_STATUS_RELPATH).write_text(json.dumps({"db": "failed"}))

    plan = _plan(ModuleSpec("db", "the db module"))
    arch = FakeArchitect()
    pb = _builder(dirs, architect=arch, builder=FakeBuilder())
    result = pb.build(plan, root, src, tests, resume=True)

    assert result.outcomes[0].status is ModuleStatus.BUILT
    assert arch.seen  # rebuilt for real, not skipped
    assert "db_fn" in (src / "db.py").read_text()  # stale content replaced


def test_later_modules_get_prior_modules_as_context(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("db", "the db module"),
        ModuleSpec("api", "the api module", depends_on=("db",)),
    )
    arch = FakeArchitect()
    pb = _builder(dirs, architect=arch, builder=FakeBuilder())
    pb.build(plan, root, src, tests)

    contexts = dict(arch.seen)
    assert contexts["the db module"] is None                 # nothing built yet
    assert contexts["the api module"] is not None            # db.py scanned into context


def test_later_modules_get_prior_shared_constants_as_context(dirs):
    """Regression for #56: a sibling module's already-defined constant
    (e.g. DATA_FILE) is surfaced to the next module's architect, so it can
    reuse the same value instead of independently picking a different one."""
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("storage", "the storage module"),
        ModuleSpec("api", "the api module", depends_on=("storage",)),
    )
    arch = FakeArchitect()
    pb = _builder(dirs, architect=arch, builder=ConstantEmittingBuilder())
    pb.build(plan, root, src, tests)

    contexts = dict(arch.seen)
    assert contexts["the storage module"] is None
    api_ctx = contexts["the api module"]
    assert api_ctx is not None
    assert any(
        c.name == "DATA_FILE" and c.value == "'shared.json'" for c in api_ctx.constants
    )


def test_declared_dependency_sources_are_handed_to_the_builder(dirs):
    """The builder gets the source of each *declared* upstream module so it
    can import from it instead of reimplementing (issue #28)."""
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("api", "the api module", depends_on=("db",)),
        ModuleSpec("db", "the db module"),
    )
    fb = FakeBuilder()
    _builder(dirs, architect=FakeArchitect(), builder=fb).build(plan, root, src, tests)

    assert fb.seen_deps[0] == {}                       # db: nothing built yet
    assert set(fb.seen_deps[1]) == {"db"}              # api: db's source only
    assert "db_fn" in fb.seen_deps[1]["db"]


def test_known_project_modules_includes_every_built_module_not_just_declared_deps(dirs):
    """Regression for #53's transitive-sibling bug: `api` only declares
    `service`, but `known_project_modules` must still include `storage`
    (built earlier, not api's declared dependency) so third-party-package
    inference downstream doesn't mistake it for a PyPI package."""
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("storage", "the storage module"),
        ModuleSpec("service", "the service module", depends_on=("storage",)),
        ModuleSpec("api", "the api module", depends_on=("service",)),
    )
    fb = FakeBuilder()
    _builder(dirs, architect=FakeArchitect(), builder=fb).build(plan, root, src, tests)

    by_order = dict(zip(["storage", "service", "api"], fb.seen_known_project_modules, strict=True))
    assert by_order["storage"] == set()
    assert by_order["service"] == {"storage"}
    assert by_order["api"] == {"storage", "service"}  # not just {"service"}


def test_transitive_dependency_sources_are_handed_to_the_builder(dirs):
    """Regression: api only declares service, but service itself imports
    from storage -- api's validation sandbox needs storage.py mounted too,
    or `from storage import ...` inside service.py raises ModuleNotFoundError
    the moment api's code (transitively) runs it. Same failure this
    resume hit live once #53 stopped masking it as a missing-package error."""
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("storage", "the storage module"),
        ModuleSpec("service", "the service module", depends_on=("storage",)),
        ModuleSpec("api", "the api module", depends_on=("service",)),
    )
    fb = FakeBuilder()
    _builder(dirs, architect=FakeArchitect(), builder=fb).build(plan, root, src, tests)

    by_order = dict(zip(["storage", "service", "api"], fb.seen_deps, strict=True))
    assert set(by_order["api"]) == {"storage", "service"}  # not just {"service"}


def test_undeclared_sibling_call_adds_the_edge_and_rebuilds(dirs):
    """A module that calls a built sibling it never declared gets the edge
    added and is rebuilt with that sibling wired in (issue #30)."""
    root, src, tests = dirs
    # build_order is lexical (no deps): core, then web. web's code calls core_fn().
    plan = _plan(
        ModuleSpec("web", "the web module"),
        ModuleSpec("core", "the core module"),
    )
    fb = SiblingCallingBuilder()
    result = _builder(dirs, architect=FakeArchitect(), builder=fb).build(plan, root, src, tests)

    web_deps = [deps for name, deps in fb.calls if name == "web"]
    assert web_deps == [set(), {"core"}]          # built once bare, then rebuilt with core
    assert all(o.status is ModuleStatus.BUILT for o in result.outcomes)


def test_declared_sibling_call_does_not_trigger_a_rebuild(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("web", "the web module", depends_on=("core",)),
        ModuleSpec("core", "the core module"),
    )
    fb = SiblingCallingBuilder()
    _builder(dirs, architect=FakeArchitect(), builder=fb).build(plan, root, src, tests)
    assert [name for name, _ in fb.calls if name == "web"] == ["web"]   # built once


def test_undeclared_sibling_deps_detects_a_bare_call(dirs, tmp_path):
    from acezero.cli.project_builder import _undeclared_sibling_deps

    core = tmp_path / "core.py"
    core.write_text("def core_fn():\n    return 1\n")
    web = tmp_path / "web.py"
    web.write_text("def web_fn():\n    return core_fn()\n")
    spec = ModuleSpec("web", "the web module")
    missing = _undeclared_sibling_deps(
        web, spec, {"web": spec, "core": ModuleSpec("core", "c")}, [core]
    )
    assert missing == {"core"}


def test_preexisting_src_files_are_not_used_as_context(dirs):
    """A greenfield first module must not pick up unrelated files already in src/."""
    root, src, tests = dirs
    src.mkdir()
    (src / "unrelated.py").write_text("def legacy_helper():\n    return 1\n")
    plan = _plan(ModuleSpec("thing", "the thing module"))
    arch = FakeArchitect()
    _builder(dirs, architect=arch, builder=FakeBuilder()).build(plan, root, src, tests)
    assert dict(arch.seen)["the thing module"] is None


def test_assembly_failure_makes_the_result_unsuccessful(dirs):
    root, src, tests = dirs
    plan = _plan(ModuleSpec("db", "the db module"))
    pb = _builder(
        dirs, architect=FakeArchitect(), builder=FakeBuilder(),
        assembler=lambda t, s, **kw: (False, ["2 failed"]),
    )
    result = pb.build(plan, root, src, tests)
    assert all(o.status is ModuleStatus.BUILT for o in result.outcomes)
    assert result.assembly_passed is False
    assert result.success is False


def test_dependency_graph_is_persisted_into_the_target_project(dirs):
    """Task B: the graph of the code this run built is a deliverable of the
    *target* project (root), not acezero's own .ace/ directory."""
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("api", "the api module", depends_on=("db",)),
        ModuleSpec("db", "the db module"),
    )
    pb = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder())
    result = pb.build(plan, root, src, tests)

    manifest_path = root / ".ace" / "architecture_graph.json"
    doc_path = root / "docs" / "ARCHITECTURE_GRAPH.md"
    assert manifest_path.exists()
    assert doc_path.exists()
    assert result.dependency_graph_path == ".ace/architecture_graph.json"
    assert result.to_payload()["dependency_graph_path"] == ".ace/architecture_graph.json"

    import json

    data = json.loads(manifest_path.read_text())
    assert set(data["modules"]) == {"src/api.py", "src/db.py"}
    assert "api_fn" in data["modules"]["src/api.py"]["provides"]
    assert "```mermaid" in doc_path.read_text()


def test_dependency_graph_is_not_persisted_when_nothing_built(dirs):
    root, src, tests = dirs
    plan = _plan(
        ModuleSpec("api", "the api module", depends_on=("db",)),
        ModuleSpec("db", "the db module"),
    )
    pb = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder(fail={"db"}))
    result = pb.build(plan, root, src, tests, stop_on_failure=True)

    assert result.dependency_graph_path is None
    assert not (root / ".ace" / "architecture_graph.json").exists()


def test_dependency_graph_persistence_failure_does_not_fail_the_build(dirs):
    root, src, tests = dirs
    plan = _plan(ModuleSpec("db", "the db module"))
    pb = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder())

    with patch("acezero.utils.dependency_graph.scan", side_effect=RuntimeError("boom")):
        result = pb.build(plan, root, src, tests)

    assert result.outcomes[0].status is ModuleStatus.BUILT
    assert result.dependency_graph_path is None


def test_module_outcome_records_learned_bullet_count(dirs):
    root, src, tests = dirs
    plan = _plan(ModuleSpec("db", "the db module"))
    result = _builder(dirs, architect=FakeArchitect(), builder=FakeBuilder()).build(
        plan, root, src, tests
    )
    assert result.outcomes[0].learned == 2
    assert result.outcomes[0].to_dict()["learned"] == 2


def test_learn_is_wired_when_a_playbook_id_is_given():
    pb = ProjectBuilder(
        options=ProjectOptions(llm_client=object(), playbook_id="test_proj_33_learn_wire"),
    )
    assert pb._reflector is not None
    assert pb._curator is not None
    assert pb._playbook_manager is not None


def test_no_learn_flag_loads_the_playbook_but_no_reflector():
    pb = ProjectBuilder(
        options=ProjectOptions(
            llm_client=object(),
            playbook_id="test_proj_33_skip",
            skip_learn=True,
        ),
    )
    assert pb._reflector is None and pb._curator is None
    assert pb._playbook_manager is not None  # still read prior bullets


def test_no_playbook_id_means_no_learn_machinery():
    pb = ProjectBuilder(options=ProjectOptions(llm_client=object()))
    assert pb._reflector is None
    assert pb._playbook_manager is None


def test_emits_project_build_completed_audit_event(dirs, tmp_path):
    from acezero.audit.local_client import LocalAuditClient
    from acezero.audit.schemas import AuditEventType
    from acezero.audit.store import AuditQuery

    root, src, tests = dirs
    audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path / 'a.db'}")
    pb = ProjectBuilder(
        options=ProjectOptions(llm_client=object(), model_id="m"),
        audit_client=audit,
        architect_factory=lambda: FakeArchitect(),
        builder_factory=lambda: FakeBuilder(),
        assembler=lambda t, s, **kw: (True, []),
    )
    pb.build(_plan(ModuleSpec("db", "the db module")), root, src, tests)
    events = audit._store.query(
        AuditQuery(event_types=[AuditEventType.PROJECT_BUILD_COMPLETED], limit=10)
    ).events
    assert len(events) == 1
    assert events[0].payload["build_order"] == ["db"]
    assert events[0].payload["success"] is True


# ---------------------------------------------------------------------------
# Per-role model wiring (#40) — exercises the real _default_architect /
# _default_builder factories (no architect_factory/builder_factory override).
# ---------------------------------------------------------------------------

def test_default_builder_uses_the_worker_repair_and_escalation_clients():
    architect_llm = SimpleNamespace(model="architect")
    worker_llm = SimpleNamespace(model="worker")
    repair_llm = SimpleNamespace(model="repair")
    escalation_llm = SimpleNamespace(model="escalation")

    pb = ProjectBuilder(
        options=ProjectOptions(
            llm_client=architect_llm,
            model_id="architect-model",
            worker_llm=worker_llm,
            worker_model_id="worker-model",
            repair_llm=repair_llm,
            repair_model_id="repair-model",
            escalation_llm=escalation_llm,
            escalation_model_id="escalation-model",
        ),
    )
    with patch("acezero.contracts.module_tdd_builder.ModuleTDDBuilder") as MockBuilder:
        pb._default_builder()
    args, kwargs = MockBuilder.call_args
    assert args[0] is worker_llm
    assert args[2] == "worker-model"
    assert kwargs["repair_llm_client"] is repair_llm
    assert kwargs["escalation_llm_client"] is escalation_llm
    assert kwargs["escalation_model_id"] == "escalation-model"


def test_default_architect_uses_the_architect_tier_client_not_worker():
    architect_llm = SimpleNamespace(model="architect")
    worker_llm = SimpleNamespace(model="worker")
    pb = ProjectBuilder(
        options=ProjectOptions(
            llm_client=architect_llm,
            model_id="architect-model",
            worker_llm=worker_llm,
        ),
    )
    with patch("acezero.contracts.module_architect.ModuleArchitect") as MockArchitect:
        pb._default_architect()
    assert MockArchitect.call_args[0][0] is architect_llm


def test_repair_client_falls_back_to_worker_when_not_configured():
    worker_llm = SimpleNamespace(model="worker")
    pb = ProjectBuilder(options=ProjectOptions(llm_client=object(), worker_llm=worker_llm))
    with patch("acezero.contracts.module_tdd_builder.ModuleTDDBuilder") as MockBuilder:
        pb._default_builder()
    assert MockBuilder.call_args[1]["repair_llm_client"] is worker_llm


def test_worker_and_repair_fall_back_to_the_base_llm_when_nothing_is_configured():
    base_llm = object()
    pb = ProjectBuilder(options=ProjectOptions(llm_client=base_llm, model_id="base-model"))
    with patch("acezero.contracts.module_tdd_builder.ModuleTDDBuilder") as MockBuilder:
        pb._default_builder()
    args, kwargs = MockBuilder.call_args
    assert args[0] is base_llm
    assert args[2] == "base-model"
    assert kwargs["repair_llm_client"] is base_llm
    assert kwargs["escalation_llm_client"] is None


def test_escalation_client_is_disabled_by_default():
    pb = ProjectBuilder(options=ProjectOptions(llm_client=object()))
    assert pb._escalation_llm is None


class TestAssemblySandboxImage:
    """run_assembly infers third-party imports across every module's real
    source and installs them into a derived sandbox image (#53). subprocess
    is mocked throughout -- no real podman needed."""

    def test_sandbox_image_build_failure_short_circuits_with_a_clear_message(self, tmp_path):
        from acezero.agents.sandbox_image_builder import SandboxImageBuildError

        src, tests = tmp_path / "src", tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "api.py").write_text("from flask import Flask\napp = Flask(__name__)\n")
        (tests / "test_api.py").write_text("def test_x(): pass\n")

        with patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            side_effect=SandboxImageBuildError("no matching distribution"),
        ):
            passed, failures = run_assembly(tests, src)
        assert passed is False
        assert any("sandbox image build failed" in f for f in failures)

    def test_inferred_packages_exclude_sibling_modules(self, tmp_path):
        src, tests = tmp_path / "src", tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "storage.py").write_text("def load_data(): return {}\n")
        (src / "api.py").write_text("from flask import Flask\nimport storage\n")
        (tests / "test_api.py").write_text("def test_x(): pass\n")

        with (
            patch(
                "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
                return_value="localhost/ace-harness-deps:abc123",
            ) as ensure,
            patch("acezero.agents.podman_runner.PodmanRunner") as runner_cls,
            patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orch_cls,
        ):
            orch_cls.return_value.pulse.return_value = MagicMock(passed=True, error="")
            run_assembly(tests, src)

        assert ensure.call_args[0][0] == frozenset({"flask"})  # not "storage"
        assert runner_cls.call_args.kwargs["image"] == "localhost/ace-harness-deps:abc123"


# --- Iterative path routing (issue #59) -------------------------------------

_TWO_SCENARIO_FEATURE = """Feature: widget
  Scenario: first behavior
    Given a widget
    When it is used
    Then it works

  Scenario: second behavior
    Given a widget
    When it is used twice
    Then it still works
"""


class FakeIterativeRunner:
    def __init__(self, result=None, raise_on_run=None):
        self._result = result
        self._raise_on_run = raise_on_run
        self.run_calls: list[dict] = []

    def run(self, **kwargs):
        self.run_calls.append(kwargs)
        if self._raise_on_run:
            raise self._raise_on_run
        return self._result


class FakeOrchestrator:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


def _cycle(success=True, error=None, learned_bullets=None):
    return SimpleNamespace(success=success, error=error, learned_bullets=learned_bullets or [])


def _iter_result(success=True, complete=True, iterations=2, cycles=None):
    cycles = cycles if cycles is not None else [_cycle(), _cycle()]
    return SimpleNamespace(success=success, complete=complete, iterations=iterations, cycles=cycles)


def _plan_with_feature(root, name="widget"):
    feature_path = root / f"{name}.feature"
    feature_path.write_text(_TWO_SCENARIO_FEATURE)
    return _plan(ModuleSpec(name, f"the {name} module", feature_path=feature_path)), feature_path


class TestIterativePathRouting:
    def test_module_with_feature_path_never_touches_architect_or_builder(self, dirs):
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        arch = FakeArchitect()
        builder = FakeBuilder()
        runner = FakeIterativeRunner(result=_iter_result())
        orchestrator = FakeOrchestrator()
        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            architect_factory=lambda: arch,
            builder_factory=lambda: builder,
            iterative_runner_factory=lambda src_dir, test_dir, **kw: (runner, orchestrator),
        )
        result = pb.build(plan, root, src, tests)

        assert result.outcomes[0].status is ModuleStatus.BUILT
        assert arch.seen == []
        assert builder.seen_deps == []
        assert len(runner.run_calls) == 1

    def test_iterative_runner_receives_correct_paths_and_scenarios(self, dirs):
        root, src, tests = dirs
        plan, feature_path = _plan_with_feature(root)
        runner = FakeIterativeRunner(result=_iter_result())
        orchestrator = FakeOrchestrator()
        seen_dirs = []

        def factory(src_dir, test_dir, **kw):
            seen_dirs.append((src_dir, test_dir))
            return runner, orchestrator

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        assert seen_dirs == [(src, tests)]
        call = runner.run_calls[0]
        assert call["test_file"] == tests / "test_widget.py"
        assert call["impl_file"] == src / "widget.py"
        assert len(call["gherkin_scenarios"]) == 2
        assert "widget" in call["requirement"]
        assert feature_path.read_text() in call["gherkin_context"]

    def test_orchestrator_is_stopped_after_a_successful_run(self, dirs):
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        orchestrator = FakeOrchestrator()
        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (FakeIterativeRunner(result=_iter_result()), orchestrator),
        )
        pb.build(plan, root, src, tests)
        assert orchestrator.stopped is True

    def test_orchestrator_is_stopped_even_when_run_raises(self, dirs):
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        orchestrator = FakeOrchestrator()
        runner = FakeIterativeRunner(raise_on_run=RuntimeError("boom"))
        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (runner, orchestrator),
        )
        with pytest.raises(RuntimeError, match="boom"):
            pb.build(plan, root, src, tests)
        assert orchestrator.stopped is True

    def test_incomplete_iterative_result_is_a_failed_outcome(self, dirs):
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        result = _iter_result(
            success=False, complete=False, iterations=1,
            cycles=[_cycle(success=False, error="RED never went GREEN")],
        )
        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (FakeIterativeRunner(result=result), FakeOrchestrator()),
        )
        out = pb.build(plan, root, src, tests)
        assert out.outcomes[0].status is ModuleStatus.FAILED
        assert "RED never went GREEN" in out.outcomes[0].error

    def test_learned_bullets_are_summed_across_cycles(self, dirs):
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        result = _iter_result(cycles=[_cycle(learned_bullets=["a", "b"]), _cycle(learned_bullets=["c"])])
        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (FakeIterativeRunner(result=result), FakeOrchestrator()),
        )
        out = pb.build(plan, root, src, tests)
        assert out.outcomes[0].learned == 3

    def test_stale_files_from_a_previous_attempt_are_cleared_before_rerun(self, dirs):
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        src.mkdir(parents=True, exist_ok=True)
        tests.mkdir(parents=True, exist_ok=True)
        (src / "widget.py").write_text("STALE\n")
        (tests / "test_widget.py").write_text("STALE\n")

        def factory(src_dir, test_dir, **kw):
            # By the time the runner is constructed, stale files must already be gone.
            assert not (src_dir / "widget.py").exists()
            assert not (test_dir / "test_widget.py").exists()
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

    def test_module_without_feature_path_is_unaffected(self, dirs):
        root, src, tests = dirs
        plan = _plan(ModuleSpec("db", "the db module"))
        arch = FakeArchitect()
        builder = FakeBuilder()
        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            architect_factory=lambda: arch,
            builder_factory=lambda: builder,
            iterative_runner_factory=lambda s, t: (_ for _ in ()).throw(
                AssertionError("iterative path must not be used")
            ),
        )
        result = pb.build(plan, root, src, tests)
        assert result.outcomes[0].status is ModuleStatus.BUILT


class TestDefaultIterativeRunnerCGR3Wiring:
    """acezero#66: WorkerAgent's retrieval_service (gap 1) and
    RetrievalContext signal (gap 2), as wired by ProjectBuilder's own
    _default_iterative_runner -- mirrors acezero/cli/factory.py::build_agent's
    equivalent tests in tests/test_cli_factory.py."""

    def _worker(self, pb, dirs):
        _, src, tests = dirs
        pb._project_root = dirs[0]
        runner, _orchestrator = pb._default_iterative_runner(src, tests)
        return runner._pod._worker

    def test_cgr3_retrieval_off_by_default(self, dirs):
        pb = ProjectBuilder(options=ProjectOptions(llm_client=MagicMock()))
        worker = self._worker(pb, dirs)
        assert worker._retrieval_service is None

    def test_cgr3_retrieval_true_wires_a_real_retrieval_service(self, dirs):
        from acezero.retrieval.service import InstitutionalKnowledgeService

        pb = ProjectBuilder(
            options=ProjectOptions(
                llm_client=MagicMock(),
                playbook_id="checkout-svc",
                cgr3_retrieval=True,
            ),
        )
        worker = self._worker(pb, dirs)
        assert isinstance(worker._retrieval_service, InstitutionalKnowledgeService)
        assert worker._retrieval_service.default_playbook_id == "checkout-svc"

    def test_worker_receives_team_id_project_id_and_project_path(self, dirs):
        root, _, _ = dirs
        pb = ProjectBuilder(
            options=ProjectOptions(
                llm_client=MagicMock(),
                playbook_id="checkout-svc",
                team_id="payments",
            ),
        )
        worker = self._worker(pb, dirs)
        assert worker._team_id == "payments"
        assert worker._project_id == "checkout-svc"
        assert worker._project_path == str(root)

    def test_worker_context_fields_default_to_none_without_team_or_playbook_id(self, dirs):
        pb = ProjectBuilder(options=ProjectOptions(llm_client=MagicMock()))
        worker = self._worker(pb, dirs)
        assert worker._team_id is None
        assert worker._project_id is None


class TestDefaultIterativeRunnerEscalationWiring:
    """Repair-ceiling escalation (#40, extended to this path): ProjectBuilder
    already accepts/stores escalation_llm/escalation_model_id (used today
    only by _default_builder, the batch path) -- _default_iterative_runner
    must thread the same fields into both the PythonLanguagePod and the
    IterativeTDDRunner it constructs."""

    def test_no_escalation_configured_by_default(self, dirs):
        _, src, tests = dirs
        pb = ProjectBuilder(options=ProjectOptions(llm_client=MagicMock()))
        pb._project_root = dirs[0]
        runner, _orchestrator = pb._default_iterative_runner(src, tests)

        assert runner._pod._escalation_llm_client is None
        assert runner._runner_kwargs["escalation_llm_client"] is None
        assert runner._runner_kwargs["escalation_model_id"] is None

    def test_escalation_llm_reaches_the_pod_and_the_runner(self, dirs):
        _, src, tests = dirs
        escalation_llm = MagicMock()
        pb = ProjectBuilder(
            options=ProjectOptions(
                llm_client=MagicMock(),
                escalation_llm=escalation_llm,
                escalation_model_id="stronger-model",
            ),
        )
        pb._project_root = dirs[0]
        runner, _orchestrator = pb._default_iterative_runner(src, tests)

        assert runner._pod._escalation_llm_client is escalation_llm
        assert runner._runner_kwargs["escalation_llm_client"] is escalation_llm
        assert runner._runner_kwargs["escalation_model_id"] == "stronger-model"


_SIMPLE_CONTRACT = """
module: widget
public_api:
  - name: Widget
    kind: frozen_dataclass
    fields:
      - name: size
        type: int
"""

_DEPENDENT_CONTRACT = """
module: gadget
depends_on: [widget]
public_api:
  - name: Gadget
    kind: concrete_class
    constructor:
      params:
        - name: widget
          type: Widget
"""


def _scaffolded_module(name, contract_yaml, feature_path, depends_on=()):
    return ModuleSpec(
        name, f"the {name} module", depends_on=depends_on, feature_path=feature_path,
        contract_yaml=contract_yaml, parsed_contract=ContractDocument.from_yaml(contract_yaml),
    )


class TestContractScaffoldingIntegration:
    """#70: a module whose contract_yaml validates against
    module_contract_schema.ContractDocument gets pre-seeded with a
    deterministic scaffold, forced patch mode (independent of #71's
    diff_editing opt-in -- the lock requires it), and a ProtectedShape lock.
    A module without one still gets use_patch_mode (per #71, defaulting to
    ProjectBuilder's own diff_editing setting) but no protected_shape --
    already covered by TestIterativePathRouting above, which uses plain
    ModuleSpecs with no parsed_contract."""

    def test_impl_file_is_pre_seeded_with_the_scaffold_before_the_first_cycle(self, dirs):
        root, src, tests = dirs
        feature_path = root / "widget.feature"
        feature_path.write_text(_TWO_SCENARIO_FEATURE)
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, feature_path)
        plan = _plan(module)
        seen_impl_source = {}

        def factory(src_dir, test_dir, **kwargs):
            seen_impl_source["text"] = (src_dir / "widget.py").read_text()
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        assert "class Widget:" in seen_impl_source["text"]
        assert "@dataclass(frozen=True)" in seen_impl_source["text"]

    def test_scaffolded_module_forces_patch_mode_and_a_protected_shape(self, dirs):
        root, src, tests = dirs
        feature_path = root / "widget.feature"
        feature_path.write_text(_TWO_SCENARIO_FEATURE)
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, feature_path)
        plan = _plan(module)
        seen_kwargs = {}

        def factory(src_dir, test_dir, **kwargs):
            seen_kwargs.update(kwargs)
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        assert seen_kwargs["use_patch_mode"] is True
        assert seen_kwargs["protected_shape"] is not None
        assert "Widget" in seen_kwargs["protected_shape"].classes

    def test_non_scaffolded_module_passes_no_protected_shape_and_defaults_patch_mode_off(self, dirs):
        # #71: a non-scaffolded module never gets a ProtectedShape (nothing
        # was pre-seeded for the lock to protect), and use_patch_mode
        # defaults to False absent --diff-editing -- same whole-file
        # regeneration as before this issue's fix, just now an explicit
        # kwarg instead of simply never being passed.
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        seen_kwargs = {}

        def factory(src_dir, test_dir, **kwargs):
            seen_kwargs.update(kwargs)
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)
        assert seen_kwargs["use_patch_mode"] is False
        assert seen_kwargs.get("protected_shape") is None

    def test_non_scaffolded_module_respects_diff_editing_opt_in(self, dirs):
        # #71: ace project had no --diff-editing flag at all -- every
        # non-scaffolded iterative-path module always did whole-file
        # regeneration regardless of .ace/config.yaml's diff_editing
        # setting. ProjectBuilder(diff_editing=True) is this opt-in's
        # wiring point (cmd_project passes config.diff_editing through).
        root, src, tests = dirs
        plan, _ = _plan_with_feature(root)
        seen_kwargs = {}

        def factory(src_dir, test_dir, **kwargs):
            seen_kwargs.update(kwargs)
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object(), diff_editing=True),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)
        assert seen_kwargs["use_patch_mode"] is True
        assert seen_kwargs.get("protected_shape") is None

    def test_scaffolded_module_forces_patch_mode_even_without_diff_editing_opt_in(self, dirs):
        # #70's lock requires patch mode to mean anything -- it's forced
        # regardless of the user's --diff-editing preference, not merely
        # the default when diff_editing is unset.
        root, src, tests = dirs
        feature_path = root / "widget.feature"
        feature_path.write_text(_TWO_SCENARIO_FEATURE)
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, feature_path)
        plan = _plan(module)
        seen_kwargs = {}

        def factory(src_dir, test_dir, **kwargs):
            seen_kwargs.update(kwargs)
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object(), diff_editing=False),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)
        assert seen_kwargs["use_patch_mode"] is True

    def test_cross_module_dependency_exports_are_resolved_into_real_imports(self, dirs):
        root, src, tests = dirs
        widget_feature = root / "widget.feature"
        widget_feature.write_text(_TWO_SCENARIO_FEATURE)
        gadget_feature = root / "gadget.feature"
        gadget_feature.write_text(_TWO_SCENARIO_FEATURE.replace("widget", "gadget"))

        widget = _scaffolded_module("widget", _SIMPLE_CONTRACT, widget_feature)
        gadget = _scaffolded_module(
            "gadget", _DEPENDENT_CONTRACT, gadget_feature, depends_on=("widget",),
        )
        plan = _plan(widget, gadget)
        seen_impl_source = {}

        def factory(src_dir, test_dir, **kwargs):
            impl_path = src_dir / "gadget.py"
            if impl_path.exists():
                seen_impl_source["text"] = impl_path.read_text()
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        assert "from widget import Widget" in seen_impl_source["text"]

    def test_dependency_that_does_not_validate_is_skipped_not_an_error(self, dirs):
        root, src, tests = dirs
        widget_feature = root / "widget.feature"
        widget_feature.write_text(_TWO_SCENARIO_FEATURE)
        gadget_feature = root / "gadget.feature"
        gadget_feature.write_text(_TWO_SCENARIO_FEATURE.replace("widget", "gadget"))

        # feature_path set (stays on the iterative path, no architect/builder
        # involved) but no parsed_contract -- models a plain, schema-less
        # contract_yaml that doesn't validate.
        plain_widget = ModuleSpec("widget", "the widget module", feature_path=widget_feature)
        gadget = _scaffolded_module(
            "gadget", _DEPENDENT_CONTRACT, gadget_feature, depends_on=("widget",),
        )
        plan = _plan(plain_widget, gadget)
        seen_impl_source = {}

        def factory(src_dir, test_dir, **kwargs):
            impl_path = src_dir / "gadget.py"
            if impl_path.exists():
                seen_impl_source["text"] = impl_path.read_text()
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        assert "from widget import" not in seen_impl_source["text"]


class TestScaffoldedModuleWithNoFeatureFile:
    """Fixing #70: a schema-driven module with NO hand-written .feature
    file must still route to the scaffolded iterative path (via
    module_contract_features.synthesize_feature_from_contract), never fall
    back to the batch path (ModuleTDDBuilder), which has no scaffolding/
    lock concept at all."""

    def test_routes_to_iterative_not_batch(self, dirs):
        root, src, tests = dirs
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, None)
        plan = _plan(module)

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()),
            architect_factory=lambda: (_ for _ in ()).throw(AssertionError("batch path must not be used")),
            builder_factory=lambda: (_ for _ in ()).throw(AssertionError("batch path must not be used")),
        )
        result = pb.build(plan, root, src, tests)
        assert result.outcomes[0].status is ModuleStatus.BUILT

    def test_scaffold_and_patch_mode_and_protected_shape_still_apply(self, dirs):
        root, src, tests = dirs
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, None)
        plan = _plan(module)
        seen = {}

        def factory(src_dir, test_dir, **kwargs):
            seen["impl"] = (src_dir / "widget.py").read_text()
            seen["kwargs"] = kwargs
            return FakeIterativeRunner(result=_iter_result()), FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        assert "class Widget:" in seen["impl"]
        assert seen["kwargs"]["use_patch_mode"] is True
        assert seen["kwargs"]["protected_shape"] is not None

    def test_synthesized_scenarios_are_passed_to_the_runner(self, dirs):
        root, src, tests = dirs
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, None)
        plan = _plan(module)
        runner = FakeIterativeRunner(result=_iter_result())

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (runner, FakeOrchestrator()),
        )
        pb.build(plan, root, src, tests)

        call = runner.run_calls[0]
        assert len(call["gherkin_scenarios"]) >= 1
        assert "widget" in call["gherkin_context"]

    def test_a_real_feature_file_still_wins_over_synthesis(self, dirs):
        root, src, tests = dirs
        feature_path = root / "widget.feature"
        feature_path.write_text(_TWO_SCENARIO_FEATURE)
        module = _scaffolded_module("widget", _SIMPLE_CONTRACT, feature_path)
        plan = _plan(module)
        runner = FakeIterativeRunner(result=_iter_result())

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=lambda s, t, **kw: (runner, FakeOrchestrator()),
        )
        pb.build(plan, root, src, tests)

        call = runner.run_calls[0]
        assert feature_path.read_text() in call["gherkin_context"]


class TestRenderDependencyContext:
    """#76: iterative_module_build.dependency_context derives the same
    import-line + method-cheat-sheet text #73 added for the batch path,
    but reads each dependency's real already-built source from disk --
    topological build order guarantees it exists -- instead of a parsed
    contract, so it works for any dependency, scaffolded or not."""

    def test_no_dependencies_returns_none(self, tmp_path):
        module = ModuleSpec("widget", "d")
        assert dependency_context(module, tmp_path) is None

    def test_dependency_not_yet_built_is_skipped_not_an_error(self, tmp_path):
        module = ModuleSpec("gadget", "d", depends_on=("widget",))
        assert dependency_context(module, tmp_path) is None

    def test_renders_both_import_lines_and_method_cheat_sheet(self, tmp_path):
        (tmp_path / "discovery_tree.py").write_text(
            "class DiscoveryTree:\n"
            "    def attach(self, parent_id: str, node) -> 'DiscoveryTree':\n"
            "        pass\n"
        )
        module = ModuleSpec("replay_env", "d", depends_on=("discovery_tree",))
        context = dependency_context(module, tmp_path)
        assert "from discovery_tree import DiscoveryTree" in context
        assert "DiscoveryTree.attach(parent_id: str, node) -> 'DiscoveryTree'" in context
        assert "do NOT reimplement their functions" in context
        assert "never import a method name as if it were a free function" in context

    def test_dependency_with_only_free_functions_omits_method_block(self, tmp_path):
        (tmp_path / "manifest_io.py").write_text("def load():\n    pass\n")
        module = ModuleSpec("widget", "d", depends_on=("manifest_io",))
        context = dependency_context(module, tmp_path)
        assert "from manifest_io import load" in context
        assert "own methods" not in context

    def test_build_module_iterative_passes_rendered_context_to_the_runner(self, dirs):
        # Mirrors test_cross_module_dependency_exports_are_resolved_into_real_imports's
        # two-scaffolded-module setup -- widget builds (and is pre-seeded
        # with its scaffold) before gadget, so gadget's own build sees
        # widget's real file already on disk.
        root, src, tests = dirs
        widget_contract = """
module: widget
public_api:
  - name: Widget
    kind: frozen_dataclass
    fields:
      - name: size
        type: int
    methods:
      - name: grow
        signature: "grow(self, amount: int) -> None"
"""
        widget_feature = root / "widget.feature"
        widget_feature.write_text(_TWO_SCENARIO_FEATURE)
        gadget_feature = root / "gadget.feature"
        gadget_feature.write_text(_TWO_SCENARIO_FEATURE.replace("widget", "gadget"))

        widget = _scaffolded_module("widget", widget_contract, widget_feature)
        gadget = _scaffolded_module(
            "gadget", _DEPENDENT_CONTRACT, gadget_feature, depends_on=("widget",),
        )
        plan = _plan(widget, gadget)
        seen = {}

        def factory(src_dir, test_dir, **kwargs):
            runner = FakeIterativeRunner(result=_iter_result())
            seen.setdefault("runners", []).append(runner)
            return runner, FakeOrchestrator()

        pb = ProjectBuilder(
            options=ProjectOptions(llm_client=object()),
            iterative_runner_factory=factory,
        )
        pb.build(plan, root, src, tests)

        gadget_runner = seen["runners"][1]  # build order: widget, then gadget
        call = gadget_runner.run_calls[0]
        assert "from widget import Widget" in call["dependency_context"]
        assert "Widget.grow(amount: int) -> None" in call["dependency_context"]


def test_learn_gate_factory_wires_the_gate_into_module_builders(monkeypatch):
    """curator_mode "dream" for `ace project`: ProjectBuilder calls
    learn_gate_factory(curator, playbook_manager) once and hands the gate to
    every ModuleTDDBuilder it creates."""
    from acezero.cli.project_builder import ProjectBuilder

    gate = object()
    calls = []

    class _PM:
        def get_playbook(self, playbook_id):
            return object()  # exists, so open_playbook does not seed

        def get_or_create_playbook(self, playbook_id):
            return None

    monkeypatch.setattr("acezero.playbook.manager.PlaybookManager", lambda *a, **k: _PM())
    llm = MagicMock()
    builder = ProjectBuilder(
        options=ProjectOptions(llm_client=llm, playbook_id="proj"),
        learn_gate_factory=lambda curator, pm: calls.append((curator, pm)) or gate,
    )
    assert len(calls) == 1 and calls[0][0] is builder._curator
    assert builder._default_builder()._learn_gate is gate
