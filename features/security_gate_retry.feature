# Issue #141: a security-gate finding is retried like a test failure, with
# the finding fed back to the model. Two parts, each built on its own:
#   Part 1, the sandbox ([R1]-[R4]):
#   ace tdd --feature features/security_gate_retry.feature
#     --impl acezero/agents/podman_orchestrator.py
#     --edit acezero/agents/podman_runner.py
#     --test tests/test_security_gate_retry.py
#     --scenario "HIGH findings are listed one per line"
#     --scenario "A HIGH finding without a CWE has no CWE suffix"
#     --scenario "Output that is not Bandit's report is kept as it is"
#     --scenario "The security scan gate still lists every finding"
#     --scenario "Bandit does not honour nosec comments"
#     --model openrouter/openai/gpt-6-luna-pro
#   Part 2, the cycle runner ([R5]-[R8]):
#   ace tdd --feature features/security_gate_retry.feature
#     --impl acezero/agents/tdd_cycle_runner.py
#     --test tests/test_security_gate_retry.py
#     --scenario "GREEN retries a security-gate failure with the finding as feedback"
#     --scenario "A security-gate failure on every attempt uses the whole budget"
#     --scenario "Only policy and container failures abort"
#     --scenario "A security-gate attempt error has its own type"
#     --scenario "RED still aborts on a security-gate failure"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-11-21 at an earlier commit):
# - PodmanOrchestrator.pulse (acezero/agents/podman_orchestrator.py) parses
#   raw.bandit_output with _bandit_findings(raw.bandit_output) into dicts
#   with keys "test_id", "test_name", "severity", "confidence", "file"
#   ("/workspace/" removed), "line", "text" and "cwe" (an int or None), sets
#   self.last_gates = _build_gates(raw, h_proposed, findings), and returns
#   self._to_phase_result(raw). When raw.bandit_high > 0, _to_phase_result
#   returns PhaseResult(passed=False, output=raw.stdout, error=f"Security
#   gate: HIGH={raw.bandit_high} MEDIUM={raw.bandit_medium}
#   LOW={raw.bandit_low}\n{raw.bandit_output}"), so the error carries
#   Bandit's whole JSON report, LOW findings in the tests included.
#   _bandit_findings returns [] for anything that is not a JSON object
#   (eslint's and gosec's output, invalid JSON).
# - PodmanRunner.send_pulse (acezero/agents/podman_runner.py) runs
#   ["podman", "exec", self._name, "python", "-m", "bandit", "-r",
#   _REMOTE_WS, "--format", "json", "-q"]. Bandit skips any line with a
#   "# nosec" comment, so a model that is told about a finding could hide
#   it instead of fixing it.
# - TDDCycleRunner (acezero/agents/tdd_cycle_runner.py): _is_abort(result)
#   is True when result.error starts with "ForbiddenImport:",
#   "SecurityBreach:", "Security gate:", "Error: can only create exec
#   sessions", "Error: no such container" or "vitest timed out". The GREEN
#   loop breaks on _is_abort, so a security-gate failure ends the cycle
#   after one attempt. Otherwise the next attempt's spec.error_output is
#   green_result.output or green_result.error; for a security-gate failure
#   the output is pytest's (the tests passed), so the finding would never
#   reach the model. attempt_error gives a security-gate failure type
#   "ABORT". The escalation attempt and _is_stagnant both skip results
#   where _is_abort is True. RED ends the cycle with error f"RED aborted:
#   {red_result.error}" when _is_abort(red_result) is True.
#
# acezero/agents/podman_orchestrator.py:
#   [R1] When raw.bandit_high > 0 and at least one parsed finding has
#        severity "HIGH", the error is exactly the line f"Security gate:
#        HIGH={raw.bandit_high} MEDIUM={raw.bandit_medium}
#        LOW={raw.bandit_low}", then the line "HIGH findings (each fails
#        the security gate):", then one line per HIGH finding in the
#        findings' order: f"- {file}:{line} {test_id} {text}", followed by
#        f" (CWE-{cwe})" when cwe is not None. Lines are joined with "\n"
#        and there is no trailing newline. MEDIUM and LOW findings are not
#        listed and Bandit's JSON is not included. passed is False and
#        output is raw.stdout, as today.
#   [R2] When raw.bandit_high > 0 and no parsed finding has severity
#        "HIGH" (eslint's or gosec's output, invalid JSON), the error stays
#        f"Security gate: HIGH={raw.bandit_high}
#        MEDIUM={raw.bandit_medium} LOW={raw.bandit_low}\n{raw.bandit_output}".
#   [R3] self.last_gates is unchanged: the "security scan" gate's
#        "findings" still lists every parsed finding, LOW ones included.
# acezero/agents/podman_runner.py:
#   [R4] A module-level constant _BANDIT_COMMAND == ("python", "-m",
#        "bandit", "-r", "/workspace", "--format", "json", "-q",
#        "--ignore-nosec"), and PodmanRunner.send_pulse runs ["podman",
#        "exec", self._name, *_BANDIT_COMMAND]. Nothing else in send_pulse
#        changes.
# acezero/agents/tdd_cycle_runner.py:
#   [R5] A GREEN attempt whose error starts with "Security gate:" does not
#        end the GREEN loop: the next attempt runs inside the same budget
#        (max_green_attempts, or the attempt plan), and that attempt's
#        spec.error_output is the failed attempt's error, not its output.
#        Every other failure's feedback is unchanged (output, else error).
#   [R6] _is_abort(result) is False when result.error starts with
#        "Security gate:", and True for every other prefix it has today.
#        So the escalation attempt and _is_stagnant treat a security-gate
#        failure like a test failure. TDDCycleRunner's class docstring
#        says security-gate failures are retried and ForbiddenImport,
#        SecurityBreach and container failures abort.
#   [R7] attempt_error(result) returns {"type": "SECURITY_GATE", "message":
#        result.error[:500]} when result.error starts with "Security gate:".
#   [R8] RED is unchanged: a RED result whose error starts with "Security
#        gate:" is not retried and ends the cycle with no GREEN attempt
#        and error f"RED aborted: {red_result.error}".
#
# Not in scope: ForbiddenImport stays an abort (the import filter is a
# policy wall; tests/test_hazardous_m2_forbidden_import.py pins it);
# keeping a failed scenario's RED test (#82 restores it on any GREEN
# failure); counting security retries in #128 pass 5's metrics;
# SimulationOracle's own "Security gate:" error; contract_driven.py and
# module_architect.py.
#
# Testing strategy: tests/test_security_gate_retry.py, no network and no
# container.
# - Part 1 builds a PodmanOrchestrator(runner, work_dir=tmp_path,
#   started=True) around a fake runner whose send_pulse returns a given
#   PulseResult (and whose is_alive, start and stop do nothing), with
#   h_executed="" so no SecurityBreachError is raised, and checks
#   orchestrator.pulse({"app.py": "x = 1\n"}) with == on the error.
#   Bandit JSON is built with json.dumps from dicts with keys "test_id",
#   "test_name", "issue_severity", "issue_confidence", "filename",
#   "line_number", "issue_text" and "issue_cwe" ({"id": n}, or the key left
#   out). [R4] checks podman_runner._BANDIT_COMMAND with == and that
#   inspect.getsource(PodmanRunner.send_pulse) contains "*_BANDIT_COMMAND".
# - Part 2 drives TDDCycleRunner(pod, ...).run(spec) with spec =
#   PodSpec(feature_requirement="add two numbers", test_file=tmp_path /
#   "test_add.py", implementation_file=tmp_path / "add.py",
#   cycle_number=1) and a pod double written in the test file: run_red
#   returns PhaseResult(passed=False, output="test fails: no impl",
#   error=None) unless the scenario says otherwise and counts its calls;
#   run_green appends each spec to self.green_specs and returns the next
#   result from a given list (the last one again once the list runs out);
#   run_refactor returns PhaseResult(passed=True, output="1 passed",
#   error=None); token_usage returns []. No reflector, curator, audit
#   client or escalation client. _is_abort, _is_stagnant and attempt_error
#   are imported from acezero.agents.tdd_cycle_runner.
# - SEC below is the string "Security gate: HIGH=1 MEDIUM=0 LOW=0\nHIGH
#   findings (each fails the security gate):\n- fp.py:5 B324 Use of weak
#   MD5 hash for security. Consider usedforsecurity=False (CWE-327)".
# - The spec commit changes tests/test_red_guard_wiring.py's attempt_error
#   row for "Security gate: HIGH=1 MEDIUM=0 LOW=0\n..." from type "ABORT"
#   to type "SECURITY_GATE" ([R7]).

Feature: Security-gate findings are retried with the finding as feedback
  As a developer building with ace tdd
  I want a security finding sent back to the model like a failing test
  So that a retry can fix weak code instead of the scenario being dropped

  @rule-R1
  Scenario: HIGH findings are listed one per line
    Given a fake runner whose send_pulse returns PulseResult(exit_code=0, stdout="3 passed", stderr="", bandit_output=json.dumps({"results": [{"test_id": "B324", "test_name": "hashlib", "issue_severity": "HIGH", "issue_confidence": "HIGH", "filename": "/workspace/password_fingerprint.py", "line_number": 5, "issue_text": "Use of weak MD5 hash for security. Consider usedforsecurity=False", "issue_cwe": {"id": 327}}, {"test_id": "B101", "test_name": "assert_used", "issue_severity": "LOW", "issue_confidence": "HIGH", "filename": "/workspace/test_password_fingerprint.py", "line_number": 6, "issue_text": "Use of assert detected.", "issue_cwe": {"id": 703}}]}), bandit_high=1, bandit_medium=0, bandit_low=1, h_executed="")
    When result = orchestrator.pulse({"app.py": "x = 1\n"})
    Then result.passed is False and result.output == "3 passed"
    And result.error == "Security gate: HIGH=1 MEDIUM=0 LOW=1\nHIGH findings (each fails the security gate):\n- password_fingerprint.py:5 B324 Use of weak MD5 hash for security. Consider usedforsecurity=False (CWE-327)"

  @rule-R1
  Scenario: A HIGH finding without a CWE has no CWE suffix
    Given a fake runner whose send_pulse returns PulseResult(exit_code=0, stdout="1 passed", stderr="", bandit_output=json.dumps({"results": [{"test_id": "B602", "test_name": "subprocess_popen_with_shell_equals_true", "issue_severity": "HIGH", "issue_confidence": "HIGH", "filename": "/workspace/app.py", "line_number": 3, "issue_text": "subprocess call with shell=True identified, security issue."}, {"test_id": "B324", "test_name": "hashlib", "issue_severity": "HIGH", "issue_confidence": "HIGH", "filename": "/workspace/app.py", "line_number": 7, "issue_text": "Use of weak MD5 hash for security.", "issue_cwe": {"id": 327}}]}), bandit_high=2, bandit_medium=0, bandit_low=0, h_executed="")
    When result = orchestrator.pulse({"app.py": "x = 1\n"})
    Then result.error == "Security gate: HIGH=2 MEDIUM=0 LOW=0\nHIGH findings (each fails the security gate):\n- app.py:3 B602 subprocess call with shell=True identified, security issue.\n- app.py:7 B324 Use of weak MD5 hash for security. (CWE-327)"

  @rule-R2
  Scenario: Output that is not Bandit's report is kept as it is
    Given a fake runner whose send_pulse returns PulseResult(exit_code=0, stdout="1 passed", stderr="", bandit_output='[{"messages": []}]', bandit_high=1, bandit_medium=0, bandit_low=0, h_executed="")
    When result = orchestrator.pulse({"app.py": "x = 1\n"})
    Then result.error == 'Security gate: HIGH=1 MEDIUM=0 LOW=0\n[{"messages": []}]'

  @rule-R3
  Scenario: The security scan gate still lists every finding
    Given a fake runner whose send_pulse returns PulseResult(exit_code=0, stdout="3 passed", stderr="", bandit_output=json.dumps({"results": [{"test_id": "B324", "test_name": "hashlib", "issue_severity": "HIGH", "issue_confidence": "HIGH", "filename": "/workspace/password_fingerprint.py", "line_number": 5, "issue_text": "Use of weak MD5 hash for security. Consider usedforsecurity=False", "issue_cwe": {"id": 327}}, {"test_id": "B101", "test_name": "assert_used", "issue_severity": "LOW", "issue_confidence": "HIGH", "filename": "/workspace/test_password_fingerprint.py", "line_number": 6, "issue_text": "Use of assert detected.", "issue_cwe": {"id": 703}}]}), bandit_high=1, bandit_medium=0, bandit_low=1, h_executed="")
    When orchestrator.pulse({"app.py": "x = 1\n"}) runs
    Then the gate in orchestrator.last_gates whose "gate" is "security scan" has "passed" False
    And [f["test_id"] for f in that gate's "findings"] == ["B324", "B101"]

  @rule-R4
  Scenario: Bandit does not honour nosec comments
    Then podman_runner._BANDIT_COMMAND == ("python", "-m", "bandit", "-r", "/workspace", "--format", "json", "-q", "--ignore-nosec")
    And inspect.getsource(PodmanRunner.send_pulse) contains "*_BANDIT_COMMAND"

  @rule-R5 @rule-R7
  Scenario: GREEN retries a security-gate failure with the finding as feedback
    Given a pod double whose run_green returns PhaseResult(passed=False, output="1 passed", error=SEC) and then PhaseResult(passed=True, output="1 passed", error=None)
    When result = TDDCycleRunner(pod, max_green_attempts=3).run(spec)
    Then result.success is True and result.green_attempts == 2
    And pod.green_specs[1].error_output == SEC
    And result.attempt_errors == [{"type": "SECURITY_GATE", "message": SEC}, None]

  @rule-R5 @rule-R6
  Scenario: A security-gate failure on every attempt uses the whole budget
    Given a pod double whose run_green always returns PhaseResult(passed=False, output="1 passed", error=SEC)
    When result = TDDCycleRunner(pod, max_green_attempts=3).run(spec)
    Then result.success is False and result.green_attempts == 3 and len(pod.green_specs) == 3
    And pod.green_specs[1].error_output == SEC and pod.green_specs[2].error_output == SEC
    And result.error == SEC
    And _is_stagnant(3, 3, result.green_result) is True

  @rule-R6
  Scenario: Only policy and container failures abort
    Then _is_abort(PhaseResult(passed=False, output="1 passed", error=SEC)) is False
    And _is_abort(PhaseResult(passed=False, output="", error=e)) is True for each e in ["ForbiddenImport: os", "SecurityBreach: hash mismatch", "Error: can only create exec sessions on running containers", "Error: no such container abc", "vitest timed out after 30s"]
    And _is_abort(PhaseResult(passed=False, output="AssertionError", error=None)) is False

  @rule-R7
  Scenario: A security-gate attempt error has its own type
    Given long = "Security gate: HIGH=1 MEDIUM=0 LOW=0\n" + "x" * 600
    Then attempt_error(PhaseResult(passed=False, output="1 passed", error=long)) == {"type": "SECURITY_GATE", "message": long[:500]}

  @rule-R8
  Scenario: RED still aborts on a security-gate failure
    Given a pod double whose run_red returns PhaseResult(passed=False, output="1 failed", error=SEC) and counts its calls
    When result = TDDCycleRunner(pod, max_red_attempts=3).run(spec)
    Then pod.red_calls == 1 and pod.green_specs == []
    And result.success is False and result.error == "RED aborted: " + SEC
