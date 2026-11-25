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
