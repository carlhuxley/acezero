# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from types import SimpleNamespace

from acezero.agents import typescript_runner


def test_send_pulse_disables_eslint_inline_config_for_typescript_files(tmp_path, monkeypatch):
    passed = '{"numFailedTests": 0, "numFailedTestSuites": 0, "testResults": []}'
    commands = []

    monkeypatch.setattr(
        "acezero.agents.typescript_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout=passed, stderr=""),
    )

    def fake_stream(cmd, timeout=None):
        commands.append(cmd)
        stdout = "[]" if any(str(element).endswith("/eslint") for element in cmd) else ""
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(typescript_runner, "_run_streaming", fake_stream)

    runner = typescript_runner.TypeScriptRunner(container_name="ts_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    source = "export const add = (a: number, b: number): number => a + b;\n"
    test = (
        "import { add } from './add';\n"
        "import { test, expect } from 'vitest';\n"
        "test('adds', () => { expect(add(1, 2)).toBe(3); });\n"
    )
    runner.send_pulse({"add.ts": source, "add.test.ts": test})

    eslint_commands = [
        command
        for command in commands
        if any(str(element).endswith("/eslint") for element in command)
    ]
    assert len(eslint_commands) == 1
    assert eslint_commands[0] == [
        "podman",
        "exec",
        "--workdir",
        "/workspace",
        "ts_test",
        "/opt/ts-project/node_modules/.bin/eslint",
        "--format",
        "json",
        "--no-config-lookup",
        "--config",
        "/opt/ts-project/eslint.config.js",
        "--no-inline-config",
        "add.ts",
        "add.test.ts",
    ]


def test_send_pulse_counts_eslint_security_error_as_high(tmp_path, monkeypatch):
    passed = '{"numFailedTests": 0, "numFailedTestSuites": 0, "testResults": []}'
    eslint = (
        '[{"filePath": "/workspace/add.ts", "messages": '
        '[{"ruleId": "security/detect-child-process", "severity": 2}]}]'
    )
    monkeypatch.setattr(
        "acezero.agents.typescript_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(
            returncode=0, stdout=passed, stderr=""
        ),
    )

    def fake_stream(cmd, timeout=None):
        stdout = (
            eslint
            if any(str(element).endswith("/eslint") for element in cmd)
            else ""
        )
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(typescript_runner, "_run_streaming", fake_stream)

    runner = typescript_runner.TypeScriptRunner(container_name="ts_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    source = "export const add = (a: number, b: number): number => a + b;\n"
    test = (
        "import { add } from './add';\n"
        "import { test, expect } from 'vitest';\n"
        "test('adds', () => { expect(add(1, 2)).toBe(3); });\n"
    )
    result = runner.send_pulse({"add.ts": source, "add.test.ts": test})

    assert result.bandit_high == 1
    assert result.bandit_clean is False


def test_send_pulse_skips_eslint_for_readme_only_pulse(tmp_path, monkeypatch):
    passed = '{"numFailedTests": 0, "numFailedTestSuites": 0, "testResults": []}'
    commands = []

    monkeypatch.setattr(
        "acezero.agents.typescript_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout=passed, stderr=""),
    )

    def fake_stream(cmd, timeout=None):
        commands.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(typescript_runner, "_run_streaming", fake_stream)

    runner = typescript_runner.TypeScriptRunner(container_name="ts_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    runner.send_pulse({"README.md": "notes"})

    assert not any(
        str(element).endswith("/eslint")
        for command in commands
        for element in command
    )
