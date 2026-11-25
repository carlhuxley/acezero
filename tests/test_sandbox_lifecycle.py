# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Sandbox containers never outlive their run (features/sandbox_lifecycle.feature).

Hand-written: podman, subprocess, os and signal are blocked in ACE's
sandbox. subprocess.run is stubbed except in the one real-podman check.
"""

import os
import shutil
import signal
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from acezero.agents import podman_runner
from acezero.agents.podman_orchestrator import PodmanOrchestrator
from acezero.agents.podman_runner import PodmanRunner, _reap_orphaned_containers
from acezero.agents.polyglot_tdd_runner import PolyglotTDDRunner
from acezero.cli.factory import TDDRunHandle
from acezero.cli.main import _exit_on_termination_signals


def _dead_pid():
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


# -- PolyglotTDDRunner ---------------------------------------------------------


def _polyglot(orchestrator, run_one):
    runner = PolyglotTDDRunner(
        pod_factory=MagicMock(), reporter=MagicMock(),
        pod_kwargs={"go": {"orchestrator": orchestrator}},
    )
    runner._run_one = run_one
    return runner


def _run(runner):
    return runner.run("req", Path("impl_test.go"), Path("impl.go"), ["go"])


def test_a_polyglot_run_stops_each_languages_orchestrator():
    orchestrator = MagicMock()
    runner = _polyglot(orchestrator, MagicMock(return_value=(MagicMock(), MagicMock())))

    _run(runner)

    orchestrator.stop.assert_called_once_with()


def test_a_polyglot_run_that_raises_still_stops_the_orchestrator():
    orchestrator = MagicMock()
    runner = _polyglot(orchestrator, MagicMock(side_effect=RuntimeError("red broke")))

    with pytest.raises(RuntimeError, match="^red broke$"):
        _run(runner)

    orchestrator.stop.assert_called_once_with()


def test_a_language_without_an_orchestrator_is_left_alone():
    runner = PolyglotTDDRunner(pod_factory=MagicMock(), reporter=MagicMock(), pod_kwargs={})
    runner._run_one = MagicMock(return_value=(MagicMock(), MagicMock()))

    _run(runner)


# -- context managers ------------------------------------------------------------


def test_the_orchestrator_stops_when_its_with_block_raises():
    container = MagicMock()
    orchestrator = PodmanOrchestrator(runner=container)

    with pytest.raises(ValueError), orchestrator as entered:
        assert entered is orchestrator
        raise ValueError("x")

    container.stop.assert_called_once_with()


def test_the_handle_stops_when_its_with_block_raises(tmp_path):
    handle = TDDRunHandle(
        runner=MagicMock(), orchestrator=MagicMock(), test_dir=tmp_path, src_dir=tmp_path,
    )

    with pytest.raises(ValueError), handle as entered:
        assert entered is handle
        raise ValueError("x")

    handle.orchestrator.stop.assert_called_once_with()


# -- signals -----------------------------------------------------------------------


@pytest.fixture
def restore_signals():
    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP)}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


@pytest.mark.parametrize(("signum", "code"), [(signal.SIGTERM, 143), (signal.SIGHUP, 129)])
def test_a_termination_signal_runs_finally_blocks(restore_signals, signum, code):
    _exit_on_termination_signals()
    ran_finally = []

    with pytest.raises(SystemExit) as exc_info:
        try:
            os.kill(os.getpid(), signum)
            signal.sigtimedwait([], 0)  # let the handler run here
        finally:
            ran_finally.append(True)

    assert exc_info.value.code == code
    assert ran_finally == [True]


# -- labels and the reaper ---------------------------------------------------------


class _Podman:
    """subprocess.run stub: `podman ps` lists `rows`; every call is recorded."""

    def __init__(self, rows=()):
        self.rows = rows
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        stdout = "".join(f"{row}\n" for row in self.rows) if cmd[1] == "ps" else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    def removed(self):
        return [cmd[3] for cmd in self.calls if cmd[1:3] == ["rm", "-f"]]


@pytest.fixture
def podman(monkeypatch):
    def install(rows=()):
        fake = _Podman(rows)
        monkeypatch.setattr(podman_runner.subprocess, "run", fake)
        monkeypatch.setattr("acezero.ui.broadcaster.broadcast_event", lambda event: None)
        return fake
    return install


def test_containers_are_labelled_with_their_owner(podman):
    fake = podman()
    runner = PodmanRunner(container_name="harness_label_test")

    runner.start()
    runner.stop()

    run_cmd = next(cmd for cmd in fake.calls if cmd[1] == "run")
    assert "ace.harness=1" in run_cmd
    assert run_cmd[run_cmd.index("ace.harness=1") - 1] == "--label"
    assert f"ace.owner_pid={os.getpid()}" in run_cmd


def test_the_reaper_runs_before_the_container_starts(podman):
    fake = podman()
    runner = PodmanRunner(container_name="harness_order_test")

    runner.start()
    runner.stop()

    verbs = [cmd[1] for cmd in fake.calls]
    assert verbs.index("ps") < verbs.index("run")


@pytest.mark.parametrize(
    ("owner", "removed"),
    [("dead", True), ("self", False), ("", False), ("abc", False)],
)
def test_the_reaper_removes_only_containers_whose_owner_is_gone(podman, owner, removed):
    pid = {"dead": str(_dead_pid()), "self": str(os.getpid())}.get(owner, owner)
    fake = podman(rows=[f"harness_orphan\t{pid}"])

    _reap_orphaned_containers()

    assert fake.removed() == (["harness_orphan"] if removed else [])


def test_the_reaper_lists_only_labelled_containers(podman):
    fake = podman()

    _reap_orphaned_containers()

    assert "label=ace.harness=1" in fake.calls[0]


def test_a_failing_podman_listing_is_ignored(monkeypatch):
    monkeypatch.setattr(
        podman_runner.subprocess, "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 125, stdout="", stderr="boom"),
    )

    _reap_orphaned_containers()


@pytest.mark.skipif(shutil.which("podman") is None, reason="podman not in PATH")
def test_a_real_orphan_is_reaped():
    name = "harness_reaper_real_test"
    image = PodmanRunner()._image
    subprocess.run(
        ["podman", "run", "-d", "--name", name, "--label", "ace.harness=1",
         "--label", f"ace.owner_pid={_dead_pid()}", image, "sleep", "infinity"],
        capture_output=True, check=True,
    )
    try:
        _reap_orphaned_containers()
        listed = subprocess.run(
            ["podman", "ps", "-a", "--filter", f"name=^{name}$", "--format", "{{.Names}}"],
            capture_output=True, text=True,
        ).stdout
        assert listed.strip() == ""
    finally:
        subprocess.run(["podman", "rm", "-f", name], capture_output=True)
