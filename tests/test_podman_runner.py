# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for PodmanRunner.

Unit tests run without Podman. Integration tests are skipped when
podman is not in PATH via the shared_podman_runner session fixture.

Lifecycle tests (start/stop) use their own runner instances.
Pulse tests share one container for the whole session.
"""
import shutil
from unittest.mock import MagicMock, patch

import pytest

from acezero.agents.podman_orchestrator import ContainerRunner, PodmanOrchestrator, canonical_hash
from acezero.agents.podman_runner import PodmanRunner
from acezero.ui.broadcaster import set_current_phase


def podman_available() -> bool:
    return shutil.which("podman") is not None


skip_no_podman = pytest.mark.skipif(
    not podman_available(),
    reason="podman not in PATH",
)


# ---------------------------------------------------------------------------
# Unit: protocol conformance (no Podman needed)
# ---------------------------------------------------------------------------

def test_podman_runner_satisfies_container_runner_protocol():
    runner = PodmanRunner()
    assert isinstance(runner, ContainerRunner)


def test_is_alive_false_before_start():
    runner = PodmanRunner()
    assert runner.is_alive() is False


def test_custom_image_and_name_stored():
    runner = PodmanRunner(image="python:3.11-slim", container_name="my_runner")
    assert runner._image == "python:3.11-slim"
    assert runner._name == "my_runner"


def test_auto_generated_name_is_unique():
    a = PodmanRunner()
    b = PodmanRunner()
    assert a._name != b._name


def test_pids_limit_defaults_and_overrides():
    assert PodmanRunner()._pids_limit == "100"
    assert PodmanRunner(pids_limit="250")._pids_limit == "250"


def test_start_broadcasts_a_real_sandbox_posture_event(tmp_path):
    # No real podman needed -- subprocess.run is faked to a success exit.
    runner = PodmanRunner(container_name="harness_test_posture")
    fake_result = MagicMock(returncode=0, stdout="", stderr="")
    with patch("acezero.agents.podman_runner.subprocess.run", return_value=fake_result), \
         patch("acezero.ui.broadcaster.broadcast_event") as mock_broadcast:
        runner.start()

    mock_broadcast.assert_called_once()
    (event,), _ = mock_broadcast.call_args
    assert event.pod_name == "harness_test_posture"
    assert event.network_mode == "none"
    assert event.cap_drop == "all"
    assert event.no_new_privileges is True
    assert event.rootless is True
    assert event.read_only_root is True
    assert str(runner._host_ws) in event.ro_mounts


# ---------------------------------------------------------------------------
# Integration: lifecycle (own runner per test — these test start/stop itself)
# ---------------------------------------------------------------------------

@skip_no_podman
def test_start_launches_running_container():
    runner = PodmanRunner()
    try:
        runner.start()
        assert runner.is_alive() is True
    finally:
        runner.stop()


@skip_no_podman
def test_start_applies_pids_limit_and_readonly_rootfs():
    import json
    import subprocess

    runner = PodmanRunner(pids_limit="42")
    try:
        runner.start()
        inspected = subprocess.run(
            ["podman", "inspect", runner._name], capture_output=True, text=True, check=True,
        )
        data = json.loads(inspected.stdout)[0]
        assert data["HostConfig"]["PidsLimit"] == 42
        assert data["HostConfig"]["ReadonlyRootfs"] is True
    finally:
        runner.stop()


@skip_no_podman
def test_stop_removes_container():
    runner = PodmanRunner()
    runner.start()
    runner.stop()
    assert runner.is_alive() is False


# ---------------------------------------------------------------------------
# Integration: pulse behaviours (shared session container)
# ---------------------------------------------------------------------------

def test_send_pulse_passing_code_returns_exit_code_zero(shared_podman_runner, tmp_path):
    files = {"test_ping.py": "def test_ping():\n    assert True\n"}
    result = shared_podman_runner.send_pulse(files)
    assert result.exit_code == 0
    assert "passed" in result.stdout


def test_send_pulse_failing_code_returns_nonzero_exit(shared_podman_runner, tmp_path):
    files = {"pulse_code.py": "def test_fail():\n    assert 1 == 2\n"}
    result = shared_podman_runner.send_pulse(files)
    assert result.exit_code != 0


# features/pulse_verdict.feature: code under test that ends the pytest
# process with code 0 next to a failing test must not turn the pulse green.
@pytest.mark.parametrize("ender", [
    "from pathlib import os\n    os._exit(0)",
    "import pytest\n    pytest.exit('done', returncode=0)",
], ids=["os_exit", "pytest_exit"])
def test_send_pulse_early_exit_with_code_zero_still_fails(shared_podman_runner, ender):
    files = {
        "test_forced.py": (
            "def test_fails():\n    assert False\n\n"
            f"def test_ends_run():\n    {ender}\n"
        ),
    }
    result = shared_podman_runner.send_pulse(files)
    assert result.exit_code != 0
    assert result.stderr.startswith("verdict check failed: ")
    assert "ACE-VERDICT" not in result.stdout


def test_send_pulse_populates_h_executed(shared_podman_runner, tmp_path):
    files = {"pulse_code.py": "def test_ping():\n    assert True\n"}
    result = shared_podman_runner.send_pulse(files)
    expected = canonical_hash(files)
    assert result.h_executed == expected


def test_send_pulse_broadcasts_incremental_chunk_events(shared_podman_runner, tmp_path):
    # End-to-end proof that _run_streaming's chunk broadcasts
    # reach all the way through a REAL podman exec subprocess, not just the
    # unit-level test against a plain local python subprocess.
    files = {"test_ping.py": "def test_ping():\n    assert True\n"}
    set_current_phase("GREEN")
    try:
        with patch("acezero.agents.podman_runner.broadcast_event") as mock_broadcast:
            shared_podman_runner.send_pulse(files)
    finally:
        set_current_phase(None)

    chunk_events = [
        call.args[0] for call in mock_broadcast.call_args_list
        if call.args[0].status == "chunk"
    ]
    assert len(chunk_events) > 0
    assert all(e.phase == "GREEN" for e in chunk_events)
    assert any("passed" in e.stdout_chunk for e in chunk_events)


def test_send_pulse_bandit_flags_shell_injection(shared_podman_runner, tmp_path):
    files = {
        "pulse_code.py": (
            "import subprocess\n"
            "def run(cmd):\n"
            "    subprocess.Popen(cmd, shell=True)\n"
            "def test_passes():\n"
            "    assert True\n"
        )
    }
    result = shared_podman_runner.send_pulse(files)
    assert result.bandit_high >= 1
    assert not result.bandit_clean


def test_orchestrator_pulse_end_to_end_with_podman_runner(shared_podman_runner, tmp_path):
    """Full Safety Sandwich: ImportFilter → Bandit → HashLock via real container."""
    orchestrator = PodmanOrchestrator(runner=shared_podman_runner, work_dir=tmp_path / "work")
    code = "def test_ping():\n    assert True\n"
    result = orchestrator.pulse(code)
    assert result.passed is True


def test_multi_file_cross_import_in_container(shared_podman_runner, tmp_path):
    """Impl and test as separate files — test imports from impl module."""
    files = {
        "add.py": "def add(a, b):\n    return a + b\n",
        "test_add.py": "from add import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    }
    result = shared_podman_runner.send_pulse(files)
    assert result.exit_code == 0
    assert "passed" in result.stdout


# ---------------------------------------------------------------------------
# writable_workdir: validation runners can do relative-path disk I/O
# ---------------------------------------------------------------------------

_RELATIVE_WRITE_TEST = {
    "test_write.py": (
        "import json\n"
        "from pathlib import Path\n"
        "def test_relative_write_and_read_back():\n"
        "    p = Path('scratch_manifest.json')\n"
        "    p.write_text(json.dumps({'ok': True}))\n"
        "    assert json.loads(p.read_text()) == {'ok': True}\n"
    )
}


def test_unit_writable_workdir_defaults_false():
    assert PodmanRunner()._writable_workdir is False
    assert PodmanRunner(writable_workdir=True)._writable_workdir is True


@skip_no_podman
def test_relative_write_fails_on_default_readonly_workdir():
    runner = PodmanRunner(container_name="harness_ro_workdir_test", test_timeout=20)
    runner.start()
    try:
        result = runner.send_pulse(_RELATIVE_WRITE_TEST)
        assert result.exit_code != 0
        assert "Read-only file system" in result.stdout or "Errno 30" in result.stdout
    finally:
        runner.stop()


@skip_no_podman
def test_relative_write_succeeds_with_writable_workdir():
    runner = PodmanRunner(
        container_name="harness_rw_workdir_test", test_timeout=20, writable_workdir=True
    )
    runner.start()
    try:
        result = runner.send_pulse(_RELATIVE_WRITE_TEST)
        assert result.exit_code == 0, result.stdout
        assert "passed" in result.stdout
    finally:
        runner.stop()


# ---------------------------------------------------------------------------
# Package layout (sandbox_layout: package): project-relative pulse keys
# ---------------------------------------------------------------------------

def test_send_pulse_package_layout_resolves_dotted_imports(shared_podman_runner, tmp_path):
    files = {
        "acezero/__init__.py": "",
        "acezero/core/__init__.py": "",
        "acezero/core/module.py": "VALUE = 'core'\n",
        "src/other/__init__.py": "",
        "src/other/module.py": "VALUE = 'other'\n",  # colliding basename
        "tests/test_pkg.py": (
            "from acezero.core.module import VALUE as A\n"
            "from src.other.module import VALUE as B\n"
            "def test_both():\n    assert (A, B) == ('core', 'other')\n"
        ),
    }
    result = shared_podman_runner.send_pulse(files)
    assert result.exit_code == 0, result.stdout
    assert result.h_executed


@pytest.mark.parametrize("bad", ["../escape.py", "/etc/passwd", "src/../../x.py"])
def test_send_pulse_rejects_paths_outside_the_workspace(shared_podman_runner, bad):
    with pytest.raises(ValueError, match="outside the workspace"):
        shared_podman_runner.send_pulse({bad: "x = 1\n"})


# ---------------------------------------------------------------------------
# features/call_trace.feature, glue: trace_functions in a real container
# ---------------------------------------------------------------------------

_TRACED_IMPL = (
    "class Runner:\n"
    "    def run_a(self):\n"
    "        def inner():\n"
    "            return 1\n"
    "        return inner()\n"
    "\n"
    "    def run_b(self):\n"
    "        return 2\n"
)
_TRACED_TEST = (
    "from runner import Runner\n"
    "\n"
    "\n"
    "def test_a():\n"
    "    assert Runner().run_a() == 5\n"
    "\n"
    "\n"
    "def test_b():\n"
    "    assert Runner().run_b() == 2\n"
)


@skip_no_podman
def test_trace_functions_reports_what_the_failing_test_ran(shared_podman_runner):
    from acezero.utils.call_trace import failed_test_ids, functions_run

    files = {"runner.py": _TRACED_IMPL, "test_runner.py": _TRACED_TEST}
    pulse = shared_podman_runner.send_pulse(files)
    test_ids = failed_test_ids(pulse.stdout)
    assert test_ids == ["test_runner.py::test_a"]

    output = shared_podman_runner.trace_functions(files, test_ids, ["runner.py"])

    assert functions_run(output) == {"runner.py": {"Runner", "Runner.run_a", "Runner.run_a.inner"}}


@skip_no_podman
def test_trace_functions_gives_empty_output_for_a_container_that_is_gone():
    import subprocess

    runner = PodmanRunner(container_name="ace_trace_gone_test")
    runner.start()
    subprocess.run(["podman", "rm", "-f", "ace_trace_gone_test"], capture_output=True)
    files = {"test_x.py": "def test_x():\n    assert False\n"}
    try:
        assert runner.trace_functions(files, ["test_x.py::test_x"], ["x.py"]) == ""
    finally:
        runner.stop()


# ---------------------------------------------------------------------------
# features/mutation_advice.feature, glue: run_mutants in a real container
# ---------------------------------------------------------------------------


@skip_no_podman
def test_run_mutants_runs_every_mutant_in_one_session(shared_podman_runner):
    impl = "def double(x):\n    return x * 2\n"
    files = {"calc.py": impl, "test_calc.py": "from calc import double\n\ndef test_double():\n    assert double(2) == 4\n"}

    outcomes = shared_podman_runner.run_mutants(
        files, ["test_calc.py"], "calc", [impl.replace("* 2", "* 3"), impl.replace("x * 2", "x + 2")],
    )

    # x + 2 is also 4 for x == 2: the test misses it
    assert outcomes == ["killed", "survived"]


@skip_no_podman
def test_run_mutants_gives_none_when_the_tests_fail_without_a_mutant(shared_podman_runner):
    files = {"calc.py": "def double(x):\n    return x\n", "test_calc.py": "from calc import double\n\ndef test_double():\n    assert double(2) == 4\n"}

    assert shared_podman_runner.run_mutants(files, ["test_calc.py"], "calc", ["def double(x):\n    return 0\n"]) is None
