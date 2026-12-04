# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import os
import shutil

import pytest

# A test marked `live` calls a real model (the claude CLI). Its result depends
# on the model's reply, so it may fail when nothing is wrong; it runs only
# when asked, with ACE_LIVE_TESTS=1, and never blocks the export or CI.
LIVE_TESTS = os.environ.get("ACE_LIVE_TESTS") == "1"


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "live: calls a real model; skipped unless ACE_LIVE_TESTS=1"
    )


def pytest_runtest_setup(item):
    if item.get_closest_marker("live") and not LIVE_TESTS:
        pytest.skip("calls a real model; set ACE_LIVE_TESTS=1 to run")


@pytest.fixture(autouse=True)
def no_seed_playbook(tmp_path, monkeypatch):
    """Start every new playbook empty, as before the seed existed, so no test
    depends on the seed ACEZero ships (features/seed_playbook.feature)."""
    monkeypatch.setattr("acezero.playbook.seed.SEED_PATH", tmp_path / "no-seed.json")


@pytest.fixture(autouse=True)
def set_audit_database_url(tmp_path, monkeypatch):
    """Point every test at a throwaway audit DB so none write to .local/audit.db."""
    monkeypatch.setenv("AUDIT_DATABASE_URL", f"sqlite:///{tmp_path / 'audit.db'}")


@pytest.fixture(autouse=True)
def set_ace_home(tmp_path, monkeypatch):
    """Give every test a throwaway ACE home (acezero/config/paths.py), so a
    PlaybookManager() with no storage_path writes there, not into the
    checkout's data/playbooks."""
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "ace_home"))


def podman_available() -> bool:
    return shutil.which("podman") is not None


@pytest.fixture(scope="session")
def shared_podman_runner():
    """One container for the whole test session — avoids per-test start/stop overhead."""
    if not podman_available():
        pytest.skip("podman not in PATH")
    from acezero.agents.podman_runner import PodmanRunner
    runner = PodmanRunner(container_name="harness_test_session")
    runner.start()
    yield runner
    runner.stop()


@pytest.fixture(scope="session")
def shared_sim_podman_runner():
    """One simulation-harness container for the whole test session. Assumes
    localhost/ace-sim-harness:latest is already built (build_simulation_image()
    in acezero/agents/simulation_podman_runner.py) -- same precedent as
    shared_podman_runner above for ace-harness/ace-ts-harness/ace-go-harness."""
    if not podman_available():
        pytest.skip("podman not in PATH")
    from acezero.agents.simulation_podman_runner import SimulationPodmanRunner
    runner = SimulationPodmanRunner(container_name="sim_harness_test_session", sim_timeout=60)
    runner.start()
    yield runner
    runner.stop()


@pytest.fixture
def trace_state():
    """A StateTracer (features/state_tracer.feature): trace_state.expect(func,
    {label: {name: value}}) checks func's "# state: <label>" checkpoints as
    it runs. Teardown restores the previous trace function, then fails on a
    checkpoint that was never reached. Writes no files."""
    from acezero.utils.state_tracer import StateTracer
    tracer = StateTracer()
    yield tracer
    message = tracer.finish()
    if message is not None:
        pytest.fail(message)


@pytest.fixture(autouse=True)
def no_ruff_unless_asked(monkeypatch):
    """features/lint_feedback.feature: builds run the project's ruff at their
    end. Tests never pick up whatever ruff is on PATH; the ones that test it
    (tests/test_lint_feedback_wiring.py) set it explicitly."""
    monkeypatch.setattr("acezero.utils.ruff_runner._ruff", lambda project_root: None)


@pytest.fixture
def mi_impl():
    """IMPL from features/missing_test_imports.feature: the module under test
    ("policy") for add_missing_imports. It imports re and defines LIMIT, glob
    and decide. A fixture, so generated tests never import or redefine it."""
    return "import re\n\nLIMIT = 3\nglob = 1\n\n\ndef decide(x):\n    return x\n"


@pytest.fixture
def mi_siblings():
    """SIBLINGS from features/missing_test_imports.feature: testkit imports
    copy and defines snapshot and make; helpers defines make, only_here and
    decide; broken does not parse. A fresh dict for every test."""
    return {
        "testkit": "import copy\n\n\ndef snapshot(v):\n    return copy.deepcopy(v)\n\n\ndef make():\n    return {}\n",
        "helpers": "def make():\n    return {}\n\n\ndef only_here():\n    return None\n\n\ndef decide(x):\n    return None\n",
        "broken": "def only_here(:\n",
    }


@pytest.fixture
def mi_stdlib():
    """STDLIB from features/missing_test_imports.feature: the standard-library
    names add_missing_imports is told about. fakestd is not real and string,
    which is, is left out, so only this set can decide."""
    return frozenset({"copy", "itertools", "json", "re", "textwrap", "fakestd"})


# features/plugins.feature: stand-ins for importlib.metadata entry points,
# imported by tests/test_plugins.py (`from tests.conftest import
# FakeEntryPoint, fake_entry_points`). Hand-written glue, so the build's
# generated test never has to define them itself.
class FakeEntryPoint:
    """An entry point with a .name whose .load() returns value, or raises
    error when one is given."""

    def __init__(self, name, value=None, error=None):
        self.name = name
        self.value = value
        self.error = error

    def load(self):
        if self.error is not None:
            raise self.error
        return self.value


def fake_entry_points(*eps):
    """A stand-in for an entry_points(group) function: returns list(eps)
    and records each group asked for in its .groups list."""

    def entry_points(group):
        entry_points.groups.append(group)
        return list(eps)

    entry_points.groups = []
    return entry_points


# features/model_router_plugin.feature: the project and the MCP tools its
# generated test drives, as hand-written glue so the test never defines
# its own fixtures.
@pytest.fixture
def routing_config(tmp_path):
    """A ProjectConfig for a tmp project with src/ and tests/."""
    from acezero.cli.config import ProjectConfig

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    return ProjectConfig(
        project_root=tmp_path,
        test_dir=tmp_path / "tests",
        src_dir=tmp_path / "src",
        playbook_id="test-project",
        max_iterations=5,
    )


@pytest.fixture
def routing_tools(tmp_path):
    """ACETools whose audit client writes to a tmp SQLite file."""
    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")
    return tools
