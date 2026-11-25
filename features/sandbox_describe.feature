# Issue #128 pass 2d: the sandbox says where a pulse runs, so ace watch can
# show it (the pod puts it in each pulse event, pod_phase_events.feature).
#   ace tdd --feature features/sandbox_describe.feature
#     --impl acezero/agents/podman_runner.py
#     --edit acezero/agents/podman_orchestrator.py
#     --test tests/test_sandbox_describe.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-11-19 at an earlier commit): PodmanRunner.__init__(image=
# "localhost/ace-harness:latest", container_name=None, cpus="0.5",
# memory="256m", pids_limit="100", test_timeout=10, writable_workdir=False)
# keeps them as self._image, self._name (container_name or
# f"harness_{uuid.uuid4().hex[:8]}"), self._cpus, self._memory,
# self._pids_limit, self._test_timeout and self._writable_workdir. start()
# runs the container with "--network", "none", "--read-only", "--cap-drop",
# "all" and the workspace mounted read-only at _REMOTE_WS ("/workspace");
# send_pulse runs pytest with --workdir "/tmp" when writable_workdir, else
# "/workspace", then bandit. GoRunner, TypeScriptRunner, MermaidRunner and
# SimulationPodmanRunner subclass it. PodmanOrchestrator.pulse calls
# self.start() when not self._started, and when send_pulse raises it calls
# self.start() again and retries once. Nothing reports any of this.
#
# acezero/agents/podman_runner.py:
#   [R1] PodmanRunner.describe(self) -> dict[str, object] returns exactly
#        {"runner": type(self).__name__, "image": self._image,
#        "container": self._name, "network": "none", "workspace":
#        "/workspace (read-only)", "workdir": "/tmp" if
#        self._writable_workdir else "/workspace", "cpus": self._cpus,
#        "memory": self._memory, "pids_limit": self._pids_limit,
#        "test_timeout": self._test_timeout}. It runs no command and works
#        before start().
# acezero/agents/podman_orchestrator.py:
#   [R2] PodmanOrchestrator.describe(self) -> dict[str, object] returns
#        the runner's describe() (a new dict) when the runner has a
#        callable describe, else {"runner": type(runner).__name__}; plus
#        "started": self._started and "restarts": how many times pulse has
#        restarted the container after send_pulse raised (0 after
#        __init__, counted per orchestrator). The first start, when
#        not self._started, is not a restart.
#   [R3] Unchanged: pulse's calls to start and send_pulse, its hash check,
#        its result and what it raises are as today.
#   [R4] Gates. PodmanOrchestrator has a public attribute last_gates, []
#        after __init__. pulse sets it to [] first, and once send_pulse
#        has returned raw, to exactly three dicts in this order, before it
#        checks the hash (so they are set even when it then raises
#        SecurityBreachError):
#        {"gate": "tests", "passed": raw.exit_code == 0, "detail": the
#        last line of raw.stdout that is not empty after .strip(),
#        stripped ("" when none), "exit_code": raw.exit_code};
#        {"gate": "security scan", "passed": raw.bandit_high == 0,
#        "detail": f"HIGH={raw.bandit_high} MEDIUM={raw.bandit_medium}
#        LOW={raw.bandit_low}", "findings": see R5};
#        {"gate": "hash check", "passed": None when raw.h_executed is ""
#        (the runner does not report it), else raw.h_executed ==
#        the proposed hash, "detail": "not reported", "ran the code sent"
#        or "ran different code than was sent" to match}.
#        When send_pulse raises on the retry too, last_gates stays [].
#   [R5] Security findings. The "security scan" gate dict also has
#        "findings": one dict per entry of json.loads(raw.bandit_output)
#        ["results"], in that order, with exactly the keys "test_id",
#        "test_name", "severity" (its issue_severity), "confidence" (its
#        issue_confidence), "file" (its filename with a leading
#        "/workspace/" removed), "line" (its line_number), "text" (its
#        issue_text) and "cwe" (its issue_cwe["id"], None when absent).
#        A bandit_output that is empty, not JSON, or has no "results"
#        list gives "findings": [] and does not raise. Bandit scans every
#        file sent (tests and guard tests too), so findings in test files
#        are listed like any other; the page marks the ones in files the
#        attempt changed.
#   [R6] Small functions (#136; the first build, 2026-11-19, put the
#        bandit parsing and all three gates inline, growing pulse from 16
#        lines and 5 branch nodes to 77 and 17): every function and method
#        in podman_orchestrator.py, nested ones included, has at most 6
#        nodes of the types ast.If, ast.For, ast.While, ast.IfExp,
#        ast.BoolOp, ast.ExceptHandler and ast.comprehension (counted with
#        ast.walk over the function minus the nodes of functions nested in
#        it) and spans at most 30 lines (end_lineno - lineno + 1). The
#        findings and each gate come from private helpers that pulse
#        calls.
#   Scenario 5's first build failed: RED's test called pytest.raises
#   without importing pytest, failed with NameError, and was accepted as
#   a failing test; GREEN could only have fixed it by editing the test.
#   Rebuild: ace tdd ... --scenario "The security and hash gates fail
#   visibly" --scenario "Every function in the orchestrator is small"
#
# Not in scope: putting this in events (the pod does,
# features/pod_phase_events.feature, pass 2d); host-side gates (patch,
# trace, import filter, lint: the pod's); TypeScript/Go-specific fields.
#
# Testing strategy: tests/test_sandbox_describe.py builds PodmanRunner
# objects without calling start() (no podman is run; patch nothing), and
# PodmanOrchestrator(runner=double, started=...) with a runner double
# whose send_pulse returns
# acezero.agents.podman_orchestrator.PulseResult(exit_code=0, stdout="1
# passed", stderr="") or raises RuntimeError the first time, and whose
# start() counts its calls. Tests that expect an exception use
# pytest.raises, with "import pytest" at the top of the test file.

Feature: The sandbox describes where it runs and which gates each run passed
  As a user watching a build
  I want each sandbox run to say which container and limits it used, and how the tests, security scan and hash check went
  So that I can see where the code ran, how it was confined and which gate stopped it

  @rule-R1
  Scenario: A runner describes itself without starting
    When runner = PodmanRunner(container_name="harness_test1", memory="512m", writable_workdir=True)
    Then runner.describe() == {"runner": "PodmanRunner", "image": "localhost/ace-harness:latest", "container": "harness_test1", "network": "none", "workspace": "/workspace (read-only)", "workdir": "/tmp", "cpus": "0.5", "memory": "512m", "pids_limit": "100", "test_timeout": 10}
    And PodmanRunner(container_name="c2").describe()["workdir"] == "/workspace"
    And a subclass defined in the test, class MyRunner(PodmanRunner), gives describe()["runner"] == "MyRunner"

  @rule-R2
  Scenario: The orchestrator adds its state and counts restarts
    Given a runner double with describe() returning {"runner": "Double", "image": "img"}, a start() that counts its calls, and a send_pulse that raises RuntimeError("container gone") on its first call and returns PulseResult(exit_code=0, stdout="1 passed", stderr="") after
    When orchestrator = PodmanOrchestrator(runner=double, started=False)
    Then orchestrator.describe() == {"runner": "Double", "image": "img", "started": False, "restarts": 0}
    When orchestrator.pulse({"test_a.py": "def test_a():\n    pass\n"}) is called
    Then it returns a result with passed True, start() was called twice, and orchestrator.describe() == {"runner": "Double", "image": "img", "started": True, "restarts": 1}
    And the dict describe() returned earlier is unchanged (each call returns a new dict)

  @rule-R2 @rule-R3
  Scenario: A runner without describe and an unchanged pulse
    Given a runner double with no describe attribute whose send_pulse returns PulseResult(exit_code=1, stdout="1 failed", stderr="")
    When orchestrator = PodmanOrchestrator(runner=double, started=True)
    Then orchestrator.describe() == {"runner": type(double).__name__, "started": True, "restarts": 0}
    And orchestrator.pulse({"test_a.py": "x"}) returns a result with passed False, send_pulse was called once with {"test_a.py": "x"}, start() was not called, and describe()["restarts"] is still 0

  @rule-R4
  Scenario: Each pulse records its three gates
    Given a runner double whose send_pulse returns PulseResult(exit_code=1, stdout="test_a.py::test_a FAILED\n\n=== 1 failed in 0.1s ===\n\n", stderr="E boom", bandit_high=0, bandit_medium=2, bandit_low=1)
    When orchestrator = PodmanOrchestrator(runner=double, started=True)
    Then orchestrator.last_gates == []
    When orchestrator.pulse({"test_a.py": "x"}) is called
    Then orchestrator.last_gates == [{"gate": "tests", "passed": False, "detail": "=== 1 failed in 0.1s ===", "exit_code": 1}, {"gate": "security scan", "passed": True, "detail": "HIGH=0 MEDIUM=2 LOW=1", "findings": []}, {"gate": "hash check", "passed": None, "detail": "not reported"}]

  @rule-R4
  Scenario: The security and hash gates fail visibly
    Given a runner double whose send_pulse returns PulseResult(exit_code=0, stdout="1 passed", stderr="", bandit_high=1, h_executed=canonical_hash({"test_a.py": "x"}))
    When orchestrator.pulse({"test_a.py": "x"}) is called on PodmanOrchestrator(runner=double, started=True)
    Then the result has passed False and its error starts with "Security gate: HIGH=1"
    And last_gates[1] == {"gate": "security scan", "passed": False, "detail": "HIGH=1 MEDIUM=0 LOW=0", "findings": []} and last_gates[2] == {"gate": "hash check", "passed": True, "detail": "ran the code sent"}
    When the double instead returns h_executed="0" * 64 and exit_code 0, bandit_high 0
    Then pulse raises SecurityBreachError and last_gates[2] == {"gate": "hash check", "passed": False, "detail": "ran different code than was sent"} with last_gates[0]["passed"] True
    And with a double whose send_pulse always raises RuntimeError, pulse raises RuntimeError and last_gates == []

  @rule-R5
  Scenario: The security gate lists each finding
    Given a runner double whose send_pulse returns PulseResult(exit_code=0, stdout="1 passed", stderr="", bandit_high=1, bandit_low=1, bandit_output=json.dumps({"results": [{"test_id": "B324", "test_name": "hashlib", "issue_severity": "HIGH", "issue_confidence": "HIGH", "filename": "/workspace/auth.py", "line_number": 4, "issue_text": "Use of weak MD5 hash for security.", "issue_cwe": {"id": 327, "link": "https://cwe.mitre.org/data/definitions/327.html"}}, {"test_id": "B101", "test_name": "assert_used", "issue_severity": "LOW", "issue_confidence": "HIGH", "filename": "/workspace/test_auth.py", "line_number": 9, "issue_text": "Use of assert detected."}], "metrics": {}}))
    When orchestrator.pulse({"auth.py": "x", "test_auth.py": "y"}) is called on PodmanOrchestrator(runner=double, started=True)
    Then last_gates[1]["passed"] is False and last_gates[1]["findings"] == [{"test_id": "B324", "test_name": "hashlib", "severity": "HIGH", "confidence": "HIGH", "file": "auth.py", "line": 4, "text": "Use of weak MD5 hash for security.", "cwe": 327}, {"test_id": "B101", "test_name": "assert_used", "severity": "LOW", "confidence": "HIGH", "file": "test_auth.py", "line": 9, "text": "Use of assert detected.", "cwe": None}]
    And with bandit_output "" and with bandit_output "not json", last_gates[1]["findings"] == [] and pulse does not raise

  @rule-R6
  Scenario: Every function in the orchestrator is small
    Given acezero/agents/podman_orchestrator.py parsed with ast
    Then every FunctionDef in the module, nested ones and methods included, has at most 6 nodes of the types ast.If, ast.For, ast.While, ast.IfExp, ast.BoolOp, ast.ExceptHandler and ast.comprehension, not counting nodes inside functions nested in it
    And every FunctionDef spans at most 30 lines (end_lineno - lineno + 1)
    And the same check, run on a sample function with 7 if statements, reports that function's name
