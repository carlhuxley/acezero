# Pulses in the persistent sandbox container stay isolated from each other
# and always end.
#
# Build:
#   ace tdd --feature features/pulse_isolation.feature
#     --impl acezero/agents/podman_runner.py
#     --edit acezero/agents/simulation_podman_runner.py
#     --test tests/test_pulse_isolation.py
#     --model openrouter/openai/gpt-6-luna-pro
# Part 2 (2026-12-02, the verdict check): after
# features/pulse_verdict.feature, the same command with --scenario for
# each scenario tagged @rule-R6 or @rule-R7 (including the two amended
# command scenarios).
#
# Today (checked 2026-12-01 at an earlier commit):
# - PodmanRunner (acezero/agents/podman_runner.py) keeps one container per
#   session ("podman run -d ... --init ... sleep infinity"), so inside it
#   PID 1 is podman-init and PID 2 is "sleep infinity".
# - PodmanRunner.send_pulse(files) calls self._write_workspace(files), then
#   _run_streaming(["podman", "exec", "--workdir", workdir, self._name,
#   "python", "-B", "-m", "pytest", "/workspace", "-v", "--tb=short",
#   "--showlocals", f"--timeout={self._test_timeout}", "-p",
#   "no:cacheprovider"]) with no timeout argument, where workdir is "/tmp"
#   when self._writable_workdir else "/workspace". Then it calls
#   _run_streaming(["podman", "exec", self._name, *_BANDIT_COMMAND]), and
#   returns PulseResult(exit_code=pytest_result.returncode,
#   stdout=pytest_result.stdout, stderr=pytest_result.stderr,
#   **_parse_bandit(...), h_executed=...).
# - PodmanRunner.trace_functions(files, test_ids, targets) runs
#   _run_streaming(["podman", "exec", "--workdir", workdir, "--env",
#   "PYTHONPATH=/workspace", "--env", "ACE_TRACE_ROOT=/workspace", "--env",
#   f"ACE_TRACE_FILES={os.pathsep.join(targets)}", self._name, "timeout",
#   "-k", "5", "120", "python", "-B", "-m", "pytest", "-q", "-p",
#   "no:cacheprovider", "-p", "_ace_calltrace",
#   f"--timeout={self._test_timeout}", *("/workspace/" + id for each test
#   id)], timeout=135).
# - SimulationPodmanRunner.run_simulation_pulse(controller_code,
#   args_payload) (acezero/agents/simulation_podman_runner.py) clears
#   self._host_ws, writes controller.py, runs subprocess.run(["podman",
#   "exec", "-i", "--workdir", "/opt/ace_sim", self._name, "python", "-m",
#   "acezero.agents.simulation_runner", "/workspace/controller.py"],
#   input=json.dumps(args_payload), capture_output=True, text=True,
#   timeout=self._sim_timeout), then subprocess.run(["podman", "exec",
#   self._name, "python", "-m", "bandit", "-r", "/workspace", "--format",
#   "json", "-q"], capture_output=True, text=True).
#
# What goes wrong (each reproduced against the real images):
# - `python -m` puts the working directory first on sys.path. In a
#   writable_workdir pod that is /tmp, which the code under test can write,
#   so a test that writes /tmp/pytest.py makes every later pulse "pass".
# - a process a test starts in the background survives the pulse and
#   can interfere with later pulses through /tmp.
# - pytest-timeout covers each test, not collection, and there is no
#   overall limit, so a test file that loops at import hangs the build.
# - the simulation pod's Bandit honours "# nosec" comments.
#
# acezero/agents/podman_runner.py:
#   [R1] send_pulse runs pytest as _run_streaming(["podman", "exec",
#        "--workdir", workdir, "--env", "PYTHONPATH=/workspace",
#        "--env", f"ACE_VERDICT_TOKEN={token}",
#        self._name, "timeout", "-k", "5", str(self._pulse_timeout),
#        "python", "-B", "-P", "-m", "pytest", "/workspace", "-v",
#        "--tb=short", "--showlocals", f"--timeout={self._test_timeout}",
#        "-p", "no:cacheprovider", "-p", "_ace_verdict"],
#        timeout=self._pulse_timeout + 30). token and _ace_verdict: [R6].
#        workdir is chosen as today. -P keeps the working directory off
#        sys.path; PYTHONPATH keeps /workspace on it, as the working
#        directory did for RED/GREEN pods.
#   [R2] PodmanRunner.__init__ takes a keyword pulse_timeout: int = 300,
#        stored as self._pulse_timeout. When pytest's return code is 124 or
#        137 (`timeout` stopped it), the PulseResult keeps that exit_code
#        and its stderr is f"pulse timed out after {self._pulse_timeout}s:
#        test collection or a test did not finish\n" followed by pytest's
#        stderr. Every other return code's stderr is pytest's stderr,
#        unchanged. describe() is unchanged.
#   [R3] trace_functions adds "-P" after "-B"; the rest of its command and
#        its timeout are unchanged.
#   [R4] A module-level constant
#        _REAP_SCRIPT == 'for d in /proc/[0-9]*; do p=${d#/proc/}; [ "$p" -gt 2 ] && [ "$p" != "$$" ] && kill -9 "$p" 2>/dev/null; done; true'
#        and a method PodmanRunner._reap_strays(self) -> None that calls
#        subprocess.run(["podman", "exec", self._name, "sh", "-c",
#        _REAP_SCRIPT], capture_output=True) once and ignores its result.
#        It kills every process in the container except PID 1 (init),
#        PID 2 (sleep infinity) and the shell itself. send_pulse and
#        trace_functions call self._reap_strays() before their first
#        _run_streaming call.
# acezero/agents/simulation_podman_runner.py:
#   [R5] It imports `from acezero.agents.podman_runner import
#        _BANDIT_COMMAND`. run_simulation_pulse calls self._reap_strays()
#        before running the simulation, and runs Bandit as
#        subprocess.run(["podman", "exec", self._name, *_BANDIT_COMMAND],
#        capture_output=True, text=True). Its simulation command, input and
#        timeout are unchanged (no -P: it imports acezero from its working
#        directory /opt/ace_sim, which is read-only).
# Part 2, the verdict check (features/pulse_verdict.feature explains it):
#   [R6] A module-level constant _VERDICT_PLUGIN = Path(__file__).resolve()
#        .parent.parent / "harness" / "ace_verdict.py" (a hand-written
#        pytest plugin). send_pulse makes token = secrets.token_hex(16)
#        once per call and writes the workspace as
#        self._write_workspace({**files, "_ace_verdict.py":
#        _VERDICT_PLUGIN.read_text()}). h_executed is still computed over
#        the caller's files only.
#   [R7] After pytest, send_pulse calls check = check_pulse(returncode,
#        stdout, token) (from acezero.utils.pulse_verdict import
#        check_pulse) and returns PulseResult.stdout = check.stdout in
#        every case. When returncode == 0 and not check.passed, exit_code
#        is 1 and stderr is f"verdict check failed: {check.reason}\n"
#        followed by pytest's stderr. Otherwise exit_code and stderr are
#        as [R2] says. Bandit, the reap and h_executed are unchanged.
#
# Test doubles. No test starts podman. In every scenario:
# - calls is a list shared by both doubles below.
# - "the stream double" replaces acezero.agents.podman_runner._run_streaming
#   (monkeypatch.setattr) with a function (cmd, timeout=None, text=True)
#   that appends ("stream", cmd, timeout) to calls and returns
#   types.SimpleNamespace(returncode=RC, stdout=OUT, stderr=ERR), where
#   RC, OUT and ERR are given by the scenario (RC 0, OUT "" and ERR ""
#   when not given).
# - "the fixed token" replaces secrets.token_hex (monkeypatch.setattr on
#   "secrets.token_hex") with lambda n: "tok".
# - OK is
#   'ACE-VERDICT {"token": "tok", "collected": 1, "finished": 1, "failed": 0, "completed": true}\n'.
# - "the run double" replaces subprocess.run (monkeypatch.setattr on
#   "subprocess.run") with a function (cmd, **kwargs) that appends ("run",
#   cmd, kwargs.get("timeout")) to calls and returns
#   types.SimpleNamespace(returncode=0, stdout="{}", stderr="").
# - "a stopped-in-place runner" is PodmanRunner(container_name="pod") (with
#   the keyword arguments the scenario gives) whose _host_ws is set to
#   pytest's tmp_path and _alive to True; start() is never called.
# - For SimulationPodmanRunner the same, with
#   SimulationPodmanRunner(container_name="sim", sim_timeout=30.0).
# Tests use these doubles; they never patch _reap_strays, _write_workspace
# or _parse_bandit.

Feature: Pulses stay isolated and always end
  As ACE
  I want each pulse in the shared sandbox container to start clean and to end in bounded time
  So that one pulse's code can't change a later pulse's verdict or hang the build

  @rule-R1 @rule-R2 @rule-R6
  Scenario: Pytest runs without the working directory on its path, inside a time limit
    Given a stopped-in-place runner, the fixed token, the stream double and the run double
    When runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"}) is called
    Then the first ("stream", ...) entry in calls has cmd == ["podman", "exec", "--workdir", "/workspace", "--env", "PYTHONPATH=/workspace", "--env", "ACE_VERDICT_TOKEN=tok", "pod", "timeout", "-k", "5", "300", "python", "-B", "-P", "-m", "pytest", "/workspace", "-v", "--tb=short", "--showlocals", "--timeout=10", "-p", "no:cacheprovider", "-p", "_ace_verdict"]
    And that entry's timeout == 330

  @rule-R1 @rule-R2 @rule-R6
  Scenario: A writable-workdir runner with its own limit
    Given a stopped-in-place runner made with writable_workdir=True and pulse_timeout=60, the fixed token, the stream double and the run double
    When runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"}) is called
    Then the first ("stream", ...) entry in calls has cmd == ["podman", "exec", "--workdir", "/tmp", "--env", "PYTHONPATH=/workspace", "--env", "ACE_VERDICT_TOKEN=tok", "pod", "timeout", "-k", "5", "60", "python", "-B", "-P", "-m", "pytest", "/workspace", "-v", "--tb=short", "--showlocals", "--timeout=10", "-p", "no:cacheprovider", "-p", "_ace_verdict"]
    And that entry's timeout == 90

  @rule-R2
  Scenario Outline: A pulse stopped by its time limit says so
    Given a stopped-in-place runner made with pulse_timeout=<limit>, the run double, and the stream double with RC <rc> and ERR "boom\n"
    When result = runner.send_pulse({"test_a.py": "while True:\n    pass\n"})
    Then result.exit_code == <rc>
    And result.stderr == "pulse timed out after <limit>s: test collection or a test did not finish\nboom\n"

    Examples:
      | limit | rc  |
      | 300   | 124 |
      | 45    | 137 |

  @rule-R2
  Scenario: Any other failure's stderr is unchanged
    Given a stopped-in-place runner, the run double, and the stream double with RC 1 and ERR "boom\n"
    When result = runner.send_pulse({"test_a.py": "def test_a():\n    assert False\n"})
    Then result.exit_code == 1 and result.stderr == "boom\n"

  @rule-R2
  Scenario: describe() does not change
    Given PodmanRunner(container_name="pod", pulse_timeout=60)
    Then sorted(runner.describe()) == ["container", "cpus", "image", "memory", "network", "pids_limit", "runner", "test_timeout", "workdir", "workspace"]

  @rule-R3 @rule-R4
  Scenario: The call trace runs without the working directory on its path, after reaping
    Given a stopped-in-place runner, the stream double and the run double
    When runner.trace_functions({"tests/test_a.py": "def test_a():\n    pass\n"}, ["tests/test_a.py::test_a"], ["src/a.py"]) is called
    Then calls[0] == ("run", ["podman", "exec", "pod", "sh", "-c", podman_runner._REAP_SCRIPT], None)
    And calls[1][1] == ["podman", "exec", "--workdir", "/workspace", "--env", "PYTHONPATH=/workspace", "--env", "ACE_TRACE_ROOT=/workspace", "--env", "ACE_TRACE_FILES=src/a.py", "pod", "timeout", "-k", "5", "120", "python", "-B", "-P", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "_ace_calltrace", "--timeout=10", "/workspace/tests/test_a.py::test_a"]
    And calls[1][2] == 135

  @rule-R4
  Scenario: Each pulse first kills the processes earlier pulses left behind
    Given a stopped-in-place runner, the stream double and the run double
    When runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"}) is called
    Then podman_runner._REAP_SCRIPT == 'for d in /proc/[0-9]*; do p=${d#/proc/}; [ "$p" -gt 2 ] && [ "$p" != "$$" ] && kill -9 "$p" 2>/dev/null; done; true'
    And calls[0] == ("run", ["podman", "exec", "pod", "sh", "-c", podman_runner._REAP_SCRIPT], None)
    And [entry[0] for entry in calls] == ["run", "stream", "stream"]

  @rule-R1 @rule-R4
  Scenario: Bandit's command does not change
    Given a stopped-in-place runner, the stream double and the run double
    When runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"}) is called
    Then calls[2][1] == ["podman", "exec", "pod", *podman_runner._BANDIT_COMMAND]

  @rule-R4 @rule-R5
  Scenario: The simulation pod reaps first and runs Bandit without honouring nosec
    Given a stopped-in-place SimulationPodmanRunner and the run double
    When sim.run_simulation_pulse("def compute_action(o):\n    return o\n", {"steps": 1}) is called
    Then [entry[1] for entry in calls] == [["podman", "exec", "sim", "sh", "-c", podman_runner._REAP_SCRIPT], ["podman", "exec", "-i", "--workdir", "/opt/ace_sim", "sim", "python", "-m", "acezero.agents.simulation_runner", "/workspace/controller.py"], ["podman", "exec", "sim", *podman_runner._BANDIT_COMMAND]]
    And calls[1][2] == 30.0
    And simulation_podman_runner._BANDIT_COMMAND is podman_runner._BANDIT_COMMAND

  @rule-R6
  Scenario: The plugin is written next to the caller's files, and the hash covers only theirs
    Given a stopped-in-place runner, the fixed token, the stream double and the run double
    When result = runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})
    Then (tmp_path / "_ace_verdict.py").read_text() == podman_runner._VERDICT_PLUGIN.read_text()
    And (tmp_path / "test_a.py").read_text() == "def test_a():\n    pass\n"
    And result.h_executed == runner._compute_workspace_hash(["test_a.py"])
    And podman_runner._VERDICT_PLUGIN.name == "ace_verdict.py"

  @rule-R7
  Scenario: A clean report keeps the pass, and the report line is removed
    Given a stopped-in-place runner, the fixed token, the run double, and the stream double with OUT "test_a.py::test_a PASSED\n" + OK + "1 passed\n"
    When result = runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})
    Then result.exit_code == 0
    And result.stdout == "test_a.py::test_a PASSED\n1 passed\n"
    And result.stderr == ""

  @rule-R7
  Scenario: Exit code 0 without a report fails the pulse
    Given a stopped-in-place runner, the fixed token, the run double, and the stream double with OUT "test_a.py::test_a FAILED\n" and ERR "warn\n"
    When result = runner.send_pulse({"test_a.py": "def test_a():\n    assert False\n"})
    Then result.exit_code == 1
    And result.stderr == "verdict check failed: no end-of-run report: the test process ended before pytest finished\nwarn\n"
    And result.stdout == "test_a.py::test_a FAILED\n"

  @rule-R7
  Scenario: Exit code 0 with a stopped run fails the pulse
    Given a stopped-in-place runner, the fixed token, the run double, and the stream double with OUT OK.replace('"completed": true', '"completed": false')
    When result = runner.send_pulse({"test_a.py": "def test_a():\n    pass\n"})
    Then result.exit_code == 1
    And result.stderr == "verdict check failed: the test run was stopped before it finished\n"
    And result.stdout == ""

  @rule-R7
  Scenario: A failing exit code is kept as it is, and the report is still removed
    Given a stopped-in-place runner, the fixed token, the run double, and the stream double with RC 1, OUT "F\n" + OK.replace('"failed": 0', '"failed": 1') and ERR "boom\n"
    When result = runner.send_pulse({"test_a.py": "def test_a():\n    assert False\n"})
    Then result.exit_code == 1
    And result.stderr == "boom\n"
    And result.stdout == "F\n"
