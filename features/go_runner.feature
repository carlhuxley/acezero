# Built via:
#   ace tdd --feature features/go_runner.feature \
#           --impl acezero/agents/go_runner.py \
#           --test tests/test_go_runner_gates.py
#
# GoRunner's gates can be silenced by comments in the generated code
# (Bandit runs with --ignore-nosec for Python; RustRunner refuses
# #[allow]/#[expect]). Checked 2026-12-06 in localhost/ace-go-harness:latest:
#   - gosec honours `// #nosec`: `&tls.Config{InsecureSkipVerify: true} //
#     #nosec G402` reports nothing; with `gosec -nosec` it reports G402,
#     severity HIGH (a HIGH finding fails the security gate).
#   - revive honours `//revive:disable...` directives: an undocumented
#     exported function under `//revive:disable:exported` exits 0; without
#     the directive revive exits 1 ("exported function Config should have
#     comment or be unexported"). revive has no flag to ignore its
#     directives, so a source check refuses them, as RustRunner's
#     lint_suppressions refuses #[allow].
# Directives in *_test.go files are left alone: they only reach that file,
# which RED wrote and GREEN cannot edit.
#
# Today GoRunner.send_pulse (acezero/agents/go_runner.py) writes go.mod and
# the files into self._host_ws, then runs through _run_streaming(cmd,
# timeout=...) (imported from acezero.agents.podman_runner): go vet, go test
# -v -race, gosec, errcheck and revive; gofmt runs once per .go file through
# subprocess.run(cmd, capture_output=True, text=True, timeout=...). gosec's
# command is ["podman", "exec", "--workdir", "/workspace", <name>, "gosec",
# "-fmt=json", "./..."]. passed is vet, test, errcheck and revive all
# returning 0; stdout is go test's stdout with "go vet failed:",
# "errcheck failed (unchecked error return):" and "revive failed (lint):"
# sections added for failed gates.
#
# Test doubles (tests never import subprocess, shutil, os or sys, and never
# import from another test module):
#   from types import SimpleNamespace
#   from acezero.agents import go_runner
#   runner = go_runner.GoRunner(container_name="go_test"); workspace =
#     tmp_path / "ws"; workspace.mkdir(); runner._host_ws = workspace
#   monkeypatch.setattr(go_runner, "_run_streaming", fake_stream) where
#     fake_stream(cmd, timeout=None) appends cmd to a list `commands` and
#     returns SimpleNamespace(returncode=0, stdout=..., stderr=""): stdout
#     '{"Issues": [], "Stats": {"found": 0}}' when "gosec" is in cmd,
#     "ok" otherwise (a scenario may give revive a failing result).
#   monkeypatch.setattr("acezero.agents.go_runner.subprocess.run",
#     lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""))
#     for gofmt (the string target: tests do not touch the subprocess module).
#   CLEAN = "// Package pulse adds.\npackage pulse\n\n// Add adds.\nfunc Add(a, b int) int { return a + b }\n"
#   TEST = "package pulse\n\nimport \"testing\"\n\nfunc TestAdd(t *testing.T) {\n\tif Add(1, 2) != 3 {\n\t\tt.Fatal(\"bad\")\n\t}\n}\n"
#
# Rules:
#   [R1] gosec runs with -nosec, so `#nosec` comments are ignored: its
#        command is ["podman", "exec", "--workdir", "/workspace", <name>,
#        "gosec", "-nosec", "-fmt=json", "./..."].
#   [R2] revive_directives(files: dict[str, str]) -> list[str], a
#        module-level function: for each file whose name ends with ".go"
#        and not with "_test.go", in the dict's order, each line (numbered
#        from 1) containing "revive:disable" or "revive:enable" gives
#        f"{name}:{line_number}: {line.strip()}". Other files give nothing.
#   [R3] send_pulse refuses revive directives: when revive_directives(files)
#        is not empty the pulse fails (exit_code 1) even if every command
#        passed, and stdout ends with "\n\nlint suppression not allowed
#        (revive directives):\n" + the entries joined with "\n". The
#        security fields (bandit_*) are unaffected. With no directives,
#        send_pulse behaves as today.
#   [R4] Unchanged: a clean pulse passes with stdout "ok"; a failing revive
#        still adds "\n\nrevive failed (lint):\n" + its output; a directive
#        in a *_test.go file does not fail the pulse.
#
# Checked by hand, not built (tests/test_go_runner_podman.py, real image):
# a `#nosec G402` InsecureSkipVerify fails the security gate, and a
# `//revive:disable:exported` directive fails the pulse.

Feature: GoRunner's gates cannot be silenced by comments
  As ACE running generated Go code
  I want gosec and revive to ignore the code's own suppression comments
  So that generated code cannot switch off the gates that check it

  @rule-R1
  Scenario: gosec ignores #nosec comments
    When runner.send_pulse({"add.go": CLEAN, "add_test.go": TEST}) is called
    Then the command in `commands` that contains "gosec" == ["podman", "exec", "--workdir", "/workspace", "go_test", "gosec", "-nosec", "-fmt=json", "./..."]

  @rule-R2
  Scenario: Revive directives are found in source files
    When go_runner.revive_directives({"add.go": "package pulse\n//revive:disable:exported\nfunc X() {}\n  // revive:enable\n", "README.md": "revive:disable", "b.go": CLEAN}) is called
    Then the result == ["add.go:2: //revive:disable:exported", "add.go:4: // revive:enable"]

  @rule-R2
  Scenario: Revive directives in test files are left alone
    When go_runner.revive_directives({"add_test.go": "package pulse\n//revive:disable\n", "add.go": "func Y() {} //revive:disable-line:exported\n"}) is called
    Then the result == ["add.go:1: func Y() {} //revive:disable-line:exported"]

  @rule-R3
  Scenario: A revive directive fails the pulse even when every gate passed
    Given SOURCE = "// Package pulse adds.\npackage pulse\n\n//revive:disable:exported\nfunc Add(a, b int) int { return a + b }\n"
    When runner.send_pulse({"add.go": SOURCE, "add_test.go": TEST}) is called
    Then the result's exit_code == 1
    And the result's stdout == "ok\n\nlint suppression not allowed (revive directives):\nadd.go:4: //revive:disable:exported"
    And the result's bandit_high == 0 and bandit_clean is True

  @rule-R4
  Scenario: A clean pulse still passes
    When runner.send_pulse({"add.go": CLEAN, "add_test.go": TEST}) is called
    Then the result's exit_code == 0
    And the result's stdout == "ok"

  @rule-R4
  Scenario: A revive failure is still reported as before
    Given fake_stream returns SimpleNamespace(returncode=1, stdout="add.go:5:1: exported function Add should have comment or be unexported", stderr="") when "revive" is in cmd
    When runner.send_pulse({"add.go": CLEAN, "add_test.go": TEST}) is called
    Then the result's exit_code == 1
    And the result's stdout == "ok\n\nrevive failed (lint):\nadd.go:5:1: exported function Add should have comment or be unexported"

  @rule-R4
  Scenario: A directive in a test file does not fail the pulse
    When runner.send_pulse({"add.go": CLEAN, "add_test.go": "package pulse\n//revive:disable\n" + TEST[len("package pulse\n"):]}) is called
    Then the result's exit_code == 0
