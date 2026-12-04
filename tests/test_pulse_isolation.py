# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from types import SimpleNamespace

from acezero.agents import podman_runner, simulation_podman_runner
from acezero.agents.podman_runner import PodmanRunner
from acezero.agents.simulation_podman_runner import SimulationPodmanRunner


def test_send_pulse_reports_timeout_for_collection_hang(tmp_path, monkeypatch):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=124, stdout="", stderr="boom\n")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)

    runner = PodmanRunner(container_name="pod", pulse_timeout=300)
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse({"test_a.py": "while True:\n    pass\n"})

    assert result.exit_code == 124
    assert result.stderr == (
        "pulse timed out after 300s: test collection or a test did not finish\n"
        "boom\n"
    )


def test_send_pulse_reports_custom_timeout_when_stream_returns_137(
    tmp_path, monkeypatch
):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=137, stdout="", stderr="boom\n")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)

    runner = PodmanRunner(container_name="pod", pulse_timeout=45)
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse({"test_a.py": "while True:\n    pass\n"})

    assert result.exit_code == 137
    assert result.stderr == (
        "pulse timed out after 45s: test collection or a test did not finish\n"
        "boom\n"
    )


def test_send_pulse_preserves_stderr_for_non_timeout_failure(tmp_path, monkeypatch):
    def stream_double(cmd, timeout=None, text=True):
        return SimpleNamespace(returncode=1, stdout="", stderr="boom\n")

    def run_double(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse({"test_a.py": "def test_a():\n    assert False\n"})

    assert result.exit_code == 1
    assert result.stderr == "boom\n"


def test_pulse_timeout_does_not_change_runner_description():
    runner = PodmanRunner(container_name="pod", pulse_timeout=60)

    assert sorted(runner.describe()) == [
        "container",
        "cpus",
        "image",
        "memory",
        "network",
        "pids_limit",
        "runner",
        "test_timeout",
        "workdir",
        "workspace",
    ]


def test_trace_functions_reaps_strays_and_uses_isolated_pytest_command(
    tmp_path, monkeypatch
):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    runner.trace_functions(
        {"tests/test_a.py": "def test_a():\n    pass\n"},
        ["tests/test_a.py::test_a"],
        ["src/a.py"],
    )

    assert calls[0] == (
        "run",
        ["podman", "exec", "pod", "sh", "-c", podman_runner._REAP_SCRIPT],
        None,
    )
    assert calls[1][1] == [
        "podman",
        "exec",
        "--workdir",
        "/workspace",
        "--env",
        "PYTHONPATH=/workspace",
        "--env",
        "ACE_TRACE_ROOT=/workspace",
        "--env",
        "ACE_TRACE_FILES=src/a.py",
        "pod",
        "timeout",
        "-k",
        "5",
        "120",
        "python",
        "-B",
        "-P",
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "_ace_calltrace",
        "--timeout=10",
        "/workspace/tests/test_a.py::test_a",
    ]
    assert calls[1][2] == 135


def test_send_pulse_reaps_strays_before_pytest_and_bandit(tmp_path, monkeypatch):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})

    assert podman_runner._REAP_SCRIPT == (
        'for d in /proc/[0-9]*; do p=${d#/proc/}; [ "$p" -gt 2 ] && '
        '[ "$p" != "$$" ] && kill -9 "$p" 2>/dev/null; done; true'
    )
    assert calls[0] == (
        "run",
        ["podman", "exec", "pod", "sh", "-c", podman_runner._REAP_SCRIPT],
        None,
    )
    assert [entry[0] for entry in calls] == ["run", "stream", "stream"]


def test_send_pulse_bandit_exec_command_is_unchanged(tmp_path, monkeypatch):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})

    assert calls[2][1] == ["podman", "exec", "pod", *podman_runner._BANDIT_COMMAND]


def test_simulation_pulse_reaps_before_running_controller_and_bandit(tmp_path, monkeypatch):
    calls = []

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr("subprocess.run", run_double)

    runner = SimulationPodmanRunner(container_name="sim", sim_timeout=30.0)
    runner._host_ws = tmp_path
    runner._alive = True

    runner.run_simulation_pulse(
        "def compute_action(o):\n    return o\n", {"steps": 1}
    )

    assert [entry[1] for entry in calls] == [
        ["podman", "exec", "sim", "sh", "-c", podman_runner._REAP_SCRIPT],
        [
            "podman",
            "exec",
            "-i",
            "--workdir",
            "/opt/ace_sim",
            "sim",
            "python",
            "-m",
            "acezero.agents.simulation_runner",
            "/workspace/controller.py",
        ],
        ["podman", "exec", "sim", *podman_runner._BANDIT_COMMAND],
    ]
    assert calls[1][2] == 30.0
    assert simulation_podman_runner._BANDIT_COMMAND is podman_runner._BANDIT_COMMAND


def test_send_pulse_removes_a_valid_verdict_report_from_stdout(tmp_path, monkeypatch):
    calls = []
    output = (
        "test_a.py::test_a PASSED\n"
        'ACE-VERDICT {"token": "tok", "collected": 1, "finished": 1, '
        '"failed": 0, "completed": true}\n'
        "1 passed\n"
    )

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout=output, stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})

    assert result.exit_code == 0
    assert result.stdout == "test_a.py::test_a PASSED\n1 passed\n"
    assert result.stderr == ""


def test_send_pulse_rejects_zero_exit_without_end_of_run_verdict(
    tmp_path, monkeypatch
):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(
            returncode=0, stdout="test_a.py::test_a FAILED\n", stderr="warn\n"
        )

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse({"test_a.py": "def test_a():\n    assert False\n"})

    assert result.exit_code == 1
    assert result.stderr == (
        "verdict check failed: no end-of-run report: the test process ended "
        "before pytest finished\nwarn\n"
    )
    assert result.stdout == "test_a.py::test_a FAILED\n"


def test_send_pulse_rejects_verdict_for_stopped_run(tmp_path, monkeypatch):
    calls = []
    output = (
        'ACE-VERDICT {"token": "tok", "collected": 1, "finished": 1, '
        '"failed": 0, "completed": false}\n'
    )

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout=output, stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})

    assert result.exit_code == 1
    assert result.stderr == (
        "verdict check failed: the test run was stopped before it finished\n"
    )
    assert result.stdout == ""


def test_send_pulse_strips_failed_verdict_report_for_nonzero_exit(tmp_path, monkeypatch):
    calls = []
    ok = (
        'ACE-VERDICT {"token": "tok", "collected": 1, "finished": 1, '
        '"failed": 0, "completed": true}\n'
    )
    output = "F\n" + ok.replace('"failed": 0', '"failed": 1')

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=1, stdout=output, stderr="boom\n")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    result = runner.send_pulse(
        {"test_a.py": "def test_a():\n    assert False\n"}
    )

    assert result.exit_code == 1
    assert result.stderr == "boom\n"
    assert result.stdout == "F\n"


def test_send_pulse_uses_verdict_isolation_command_and_wall_timeout(
    tmp_path, monkeypatch
):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True

    runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})

    stream_calls = [entry for entry in calls if entry[0] == "stream"]
    assert len(stream_calls) >= 1
    assert stream_calls[0][1] == [
        "podman",
        "exec",
        "--workdir",
        "/workspace",
        "--env",
        "PYTHONPATH=/workspace",
        "--env",
        "ACE_VERDICT_TOKEN=tok",
        "pod",
        "timeout",
        "-k",
        "5",
        "300",
        "python",
        "-B",
        "-P",
        "-m",
        "pytest",
        "/workspace",
        "-v",
        "--tb=short",
        "--showlocals",
        "--timeout=10",
        "-p",
        "no:cacheprovider",
        "-p",
        "_ace_verdict",
    ]
    assert stream_calls[0][2] == 330


def test_send_pulse_writable_workdir_custom_limit_uses_isolated_command(
    tmp_path, monkeypatch
):
    calls = []

    def stream_double(cmd, timeout=None, text=True):
        calls.append(("stream", cmd, timeout))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def run_double(cmd, **kwargs):
        calls.append(("run", cmd, kwargs.get("timeout")))
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(
        container_name="pod", writable_workdir=True, pulse_timeout=60
    )
    runner._host_ws = tmp_path
    runner._alive = True

    runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})

    stream_calls = [entry for entry in calls if entry[0] == "stream"]
    assert len(stream_calls) >= 1
    assert stream_calls[0][1] == [
        "podman",
        "exec",
        "--workdir",
        "/tmp",
        "--env",
        "PYTHONPATH=/workspace",
        "--env",
        "ACE_VERDICT_TOKEN=tok",
        "pod",
        "timeout",
        "-k",
        "5",
        "60",
        "python",
        "-B",
        "-P",
        "-m",
        "pytest",
        "/workspace",
        "-v",
        "--tb=short",
        "--showlocals",
        "--timeout=10",
        "-p",
        "no:cacheprovider",
        "-p",
        "_ace_verdict",
    ]
    assert stream_calls[0][2] == 90


def test_send_pulse_writes_verdict_plugin_without_changing_hash_inputs(
    tmp_path, monkeypatch
):
    def stream_double(cmd, timeout=None, text=True):
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def run_double(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(podman_runner, "_run_streaming", stream_double)
    monkeypatch.setattr("subprocess.run", run_double)
    monkeypatch.setattr("secrets.token_hex", lambda n: "tok")

    runner = PodmanRunner(container_name="pod")
    runner._host_ws = tmp_path
    runner._alive = True
    files = {"test_a.py": "def test_a():\n    pass\n"}

    result = runner.send_pulse(files)

    assert (tmp_path / "_ace_verdict.py").read_text() == (
        podman_runner._VERDICT_PLUGIN.read_text()
    )
    assert (tmp_path / "test_a.py").read_text() == files["test_a.py"]
    assert result.h_executed == runner._compute_workspace_hash(["test_a.py"])
    assert podman_runner._VERDICT_PLUGIN.name == "ace_verdict.py"
