# Built via:
#   ace tdd --feature features/typescript_runner.feature \
#           --impl acezero/agents/typescript_runner.py \
#           --test tests/test_typescript_runner_gates.py
#
# TypeScriptRunner's security scan (eslint + eslint-plugin-security) honours
# inline config comments, so generated code can switch it off. Checked
# 2026-12-06 in localhost/ace-ts-harness:latest: `exec(cmd)` under
# `// eslint-disable-next-line security/detect-child-process`, or in a file
# starting `/* eslint-disable */`, gives errorCount 0 (the finding moves to
# suppressedMessages). With `--no-inline-config` both report
# security/detect-child-process at severity 2 (HIGH), errorCount 1, and
# nothing else changes. The runner has no type-check step (vitest runs the
# code through esbuild, which strips types), so `// @ts-ignore` has nothing
# to bypass.
#
# Today TypeScriptRunner.send_pulse (acezero/agents/typescript_runner.py)
# writes package.json and the files into self._host_ws, symlinks
# node_modules there, copies a vitest config in with subprocess.run
# (["podman", "cp", ...], check=True, capture_output=True), runs vitest
# through _run_streaming(cmd, timeout=...), reads the results with
# subprocess.run(["podman", "exec", <name>, "cat",
# "/tmp/vitest-results.json"], capture_output=True, text=True), and, when
# the pulse has .ts files, runs eslint through _run_streaming(cmd) with
# ["podman", "exec", "--workdir", "/workspace", <name>,
#  "/opt/ts-project/node_modules/.bin/eslint", "--format", "json",
#  "--no-config-lookup", "--config", "/opt/ts-project/eslint.config.js",
#  *ts_files]. _parse_eslint counts severity 2 as HIGH and 1 as MEDIUM;
# bandit_clean is bandit_high == 0.
#
# Test doubles (tests never import subprocess, shutil, os or sys, and never
# import from another test module):
#   from types import SimpleNamespace
#   from acezero.agents import typescript_runner
#   runner = typescript_runner.TypeScriptRunner(container_name="ts_test");
#     workspace = tmp_path / "ws"; workspace.mkdir(); runner._host_ws = workspace
#   monkeypatch.setattr("acezero.agents.typescript_runner.subprocess.run",
#     lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout=PASSED, stderr=""))
#     (the string target: tests do not touch the subprocess module), where
#     PASSED = '{"numFailedTests": 0, "numFailedTestSuites": 0, "testResults": []}'
#   monkeypatch.setattr(typescript_runner, "_run_streaming", fake_stream)
#     where fake_stream(cmd, timeout=None) appends cmd to a list `commands`
#     and returns SimpleNamespace(returncode=0, stdout=ESLINT, stderr="")
#     when any element of cmd ends with "/eslint", else
#     SimpleNamespace(returncode=0, stdout="", stderr="").
#   ESLINT is "[]" unless a scenario says otherwise.
#   SOURCE = "export const add = (a: number, b: number): number => a + b;\n"
#   TEST = "import { add } from './add';\nimport { test, expect } from 'vitest';\ntest('adds', () => { expect(add(1, 2)).toBe(3); });\n"
#
# Rules:
#   [R1] eslint runs with --no-inline-config, so eslint-disable comments are
#        ignored: its command is ["podman", "exec", "--workdir",
#        "/workspace", <name>, "/opt/ts-project/node_modules/.bin/eslint",
#        "--format", "json", "--no-config-lookup", "--config",
#        "/opt/ts-project/eslint.config.js", "--no-inline-config",
#        *ts_files], the .ts files in the pulse's order.
#   [R2] Unchanged: an eslint error (severity 2) is a HIGH finding
#        (bandit_high 1, bandit_clean False); a pulse with no .ts file runs
#        no eslint.
#
# Checked by hand, not built (tests/test_typescript_runner_security.py,
# real image): `exec(cmd)` under `// eslint-disable-next-line
# security/detect-child-process` fails the security gate.

Feature: TypeScriptRunner's security scan cannot be silenced by comments
  As ACE running generated TypeScript code
  I want eslint to ignore the code's own eslint-disable comments
  So that generated code cannot switch off the scan that checks it

  @rule-R1
  Scenario: eslint ignores inline config comments
    When runner.send_pulse({"add.ts": SOURCE, "add.test.ts": TEST}) is called
    Then the command in `commands` whose elements include "/opt/ts-project/node_modules/.bin/eslint" == ["podman", "exec", "--workdir", "/workspace", "ts_test", "/opt/ts-project/node_modules/.bin/eslint", "--format", "json", "--no-config-lookup", "--config", "/opt/ts-project/eslint.config.js", "--no-inline-config", "add.ts", "add.test.ts"]

  @rule-R2
  Scenario: An eslint error is still a HIGH finding
    Given ESLINT = '[{"filePath": "/workspace/add.ts", "messages": [{"ruleId": "security/detect-child-process", "severity": 2}]}]'
    When runner.send_pulse({"add.ts": SOURCE, "add.test.ts": TEST}) is called
    Then the result's bandit_high == 1
    And the result's bandit_clean is False

  @rule-R2
  Scenario: A pulse with no TypeScript file runs no eslint
    When runner.send_pulse({"README.md": "notes"}) is called
    Then no command in `commands` has an element ending with "/eslint"
