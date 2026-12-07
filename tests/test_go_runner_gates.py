# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_send_pulse_runs_gosec_with_nosec_disabled(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from acezero.agents import go_runner

    runner = go_runner.GoRunner(container_name="go_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    commands = []

    def fake_stream(cmd, timeout=None):
        commands.append(cmd)
        stdout = '{"Issues": [], "Stats": {"found": 0}}' if "gosec" in cmd else "ok"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(go_runner, "_run_streaming", fake_stream)
    monkeypatch.setattr(
        "acezero.agents.go_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    clean = (
        "// Package pulse adds.\n"
        "package pulse\n\n"
        "// Add adds.\n"
        "func Add(a, b int) int { return a + b }\n"
    )
    test = (
        "package pulse\n\n"
        'import "testing"\n\n'
        "func TestAdd(t *testing.T) {\n"
        "\tif Add(1, 2) != 3 {\n"
        '\t\tt.Fatal("bad")\n'
        "\t}\n"
        "}\n"
    )

    runner.send_pulse({"add.go": clean, "add_test.go": test})

    assert next(cmd for cmd in commands if "gosec" in cmd) == [
        "podman",
        "exec",
        "--workdir",
        "/workspace",
        "go_test",
        "gosec",
        "-nosec",
        "-fmt=json",
        "./...",
    ]


def test_revive_directives_finds_only_source_file_directives():
    from acezero.agents import go_runner

    assert hasattr(go_runner, "revive_directives")

    clean = (
        "// Package pulse adds.\n"
        "package pulse\n\n"
        "// Add adds.\n"
        "func Add(a, b int) int { return a + b }\n"
    )
    assert go_runner.revive_directives({
        "add.go": "package pulse\n//revive:disable:exported\nfunc X() {}\n  // revive:enable\n",
        "README.md": "revive:disable",
        "b.go": clean,
    }) == [
        "add.go:2: //revive:disable:exported",
        "add.go:4: // revive:enable",
    ]


def test_revive_directives_ignores_test_files_but_finds_disable_line():
    from acezero.agents import go_runner

    assert go_runner.revive_directives({
        "add_test.go": "package pulse\n//revive:disable\n",
        "add.go": "func Y() {} //revive:disable-line:exported\n",
    }) == ["add.go:1: func Y() {} //revive:disable-line:exported"]


def test_send_pulse_rejects_revive_directive_when_all_gates_succeed(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from acezero.agents import go_runner

    runner = go_runner.GoRunner(container_name="go_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    def fake_stream(cmd, timeout=None):
        stdout = '{"Issues": [], "Stats": {"found": 0}}' if "gosec" in cmd else "ok"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(go_runner, "_run_streaming", fake_stream)
    monkeypatch.setattr(
        "acezero.agents.go_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    result = runner.send_pulse({
        "add.go": (
            "// Package pulse adds.\n"
            "package pulse\n\n"
            "//revive:disable:exported\n"
            "func Add(a, b int) int { return a + b }\n"
        ),
        "add_test.go": (
            "package pulse\n\n"
            'import "testing"\n\n'
            "func TestAdd(t *testing.T) {\n"
            "\tif Add(1, 2) != 3 {\n"
            '\t\tt.Fatal("bad")\n'
            "\t}\n"
            "}\n"
        ),
    })

    assert result.exit_code == 1
    assert result.stdout == (
        "ok\n\nlint suppression not allowed (revive directives):\n"
        "add.go:4: //revive:disable:exported"
    )
    assert result.bandit_high == 0
    assert result.bandit_clean is True


def test_send_pulse_clean_go_project_returns_ok(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from acezero.agents import go_runner

    runner = go_runner.GoRunner(container_name="go_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    def fake_stream(cmd, timeout=None):
        stdout = '{"Issues": [], "Stats": {"found": 0}}' if "gosec" in cmd else "ok"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(go_runner, "_run_streaming", fake_stream)
    monkeypatch.setattr(
        "acezero.agents.go_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    CLEAN = (
        "// Package pulse adds.\n"
        "package pulse\n\n"
        "// Add adds.\n"
        "func Add(a, b int) int { return a + b }\n"
    )
    TEST = (
        "package pulse\n\n"
        'import "testing"\n\n'
        "func TestAdd(t *testing.T) {\n"
        "\tif Add(1, 2) != 3 {\n"
        '\t\tt.Fatal("bad")\n'
        "\t}\n"
        "}\n"
    )

    result = runner.send_pulse({"add.go": CLEAN, "add_test.go": TEST})

    assert result.exit_code == 0
    assert result.stdout == "ok"


def test_send_pulse_reports_revive_exported_function_lint_failure(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from acezero.agents import go_runner

    runner = go_runner.GoRunner(container_name="go_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    def fake_stream(cmd, timeout=None):
        if "revive" in cmd:
            return SimpleNamespace(
                returncode=1,
                stdout="add.go:5:1: exported function Add should have comment or be unexported",
                stderr="",
            )
        stdout = '{"Issues": [], "Stats": {"found": 0}}' if "gosec" in cmd else "ok"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(go_runner, "_run_streaming", fake_stream)
    monkeypatch.setattr(
        "acezero.agents.go_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    clean = (
        "// Package pulse adds.\n"
        "package pulse\n\n"
        "// Add adds.\n"
        "func Add(a, b int) int { return a + b }\n"
    )
    test = (
        "package pulse\n\n"
        'import "testing"\n\n'
        "func TestAdd(t *testing.T) {\n"
        "\tif Add(1, 2) != 3 {\n"
        '\t\tt.Fatal("bad")\n'
        "\t}\n"
        "}\n"
    )

    result = runner.send_pulse({"add.go": clean, "add_test.go": test})

    assert result.exit_code == 1
    assert result.stdout == (
        "ok\n\nrevive failed (lint):\n"
        "add.go:5:1: exported function Add should have comment or be unexported"
    )


def test_send_pulse_ignores_revive_directive_in_test_file(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from acezero.agents import go_runner

    runner = go_runner.GoRunner(container_name="go_test")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runner._host_ws = workspace

    def fake_stream(cmd, timeout=None):
        stdout = '{"Issues": [], "Stats": {"found": 0}}' if "gosec" in cmd else "ok"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(go_runner, "_run_streaming", fake_stream)
    monkeypatch.setattr(
        "acezero.agents.go_runner.subprocess.run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    CLEAN = (
        "// Package pulse adds.\n"
        "package pulse\n\n"
        "// Add adds.\n"
        "func Add(a, b int) int { return a + b }\n"
    )
    TEST = (
        "package pulse\n\n"
        'import "testing"\n\n'
        "func TestAdd(t *testing.T) {\n"
        "\tif Add(1, 2) != 3 {\n"
        '\t\tt.Fatal("bad")\n'
        "\t}\n"
        "}\n"
    )

    result = runner.send_pulse({
        "add.go": CLEAN,
        "add_test.go": "package pulse\n//revive:disable\n" + TEST[len("package pulse\n"):],
    })

    assert result.exit_code == 0
