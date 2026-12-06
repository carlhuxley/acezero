# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The sandbox images ship inside the package (acezero/harness/) and
`ace setup` builds them, so an installed ACEZero needs no clone.

Each build gets a small temporary context: the harness files plus exactly
the acezero/ sources its Containerfile COPYs (the simulation image), never
the whole repository or site-packages."""

from pathlib import Path

import pytest

from acezero.agents import harness_images as hi


class FakeRun:
    """Records each podman build, with the files in its context."""

    def __init__(self, returncode=0):
        self.calls = []
        self.returncode = returncode

    def __call__(self, cmd, check=False):
        context = Path(cmd[-1])
        files = sorted(
            p.relative_to(context).as_posix() for p in context.rglob("*") if p.is_file()
        )
        self.calls.append((cmd, files))
        if check and self.returncode:
            import subprocess

            raise subprocess.CalledProcessError(self.returncode, cmd)
        return type("Done", (), {"returncode": self.returncode})()


def test_every_image_has_its_containerfile_in_the_package():
    assert set(hi.IMAGES) == {"python", "typescript", "go", "rust", "simulation"}
    for image in hi.IMAGES.values():
        assert image.containerfile.is_file(), image.containerfile
        assert image.containerfile.parent == hi.HARNESS_DIR


def test_tags_are_the_ones_the_runners_use():
    assert hi.IMAGES["python"].tag == "localhost/ace-harness:latest"
    assert hi.IMAGES["typescript"].tag == "localhost/ace-ts-harness:latest"
    assert hi.IMAGES["go"].tag == "localhost/ace-go-harness:latest"
    assert hi.IMAGES["rust"].tag == "localhost/ace-rust-harness:latest"
    assert hi.IMAGES["simulation"].tag == "localhost/ace-sim-harness:latest"


def test_a_build_runs_podman_with_the_containerfile_and_tag():
    run = FakeRun()
    hi.build("python", run=run)
    (cmd, files), = run.calls
    assert cmd[:2] == ["podman", "build"]
    assert cmd[cmd.index("-t") + 1] == "localhost/ace-harness:latest"
    assert Path(cmd[cmd.index("-f") + 1]).name == "Containerfile"
    assert "Containerfile" in files


def test_the_typescript_context_has_the_harness_config_but_no_node_modules():
    run = FakeRun()
    hi.build("typescript", run=run)
    (_, files), = run.calls
    assert "ts-harness/package.json" in files
    assert "ts-harness/package-lock.json" in files
    assert not any("node_modules" in f for f in files)


def test_the_simulation_context_holds_only_the_sources_it_copies():
    run = FakeRun()
    hi.build("simulation", run=run)
    (_, files), = run.calls
    assert "acezero/__init__.py" in files
    assert "acezero/agents/simulation_runner.py" in files
    assert any(f.startswith("acezero/agents/simulation_scenarios/") for f in files)
    acezero_files = [f for f in files if f.startswith("acezero/")]
    assert not any(f.startswith(("acezero/cli/", "acezero/mcp/")) for f in acezero_files)
    assert not any("__pycache__" in f for f in files)


def test_copied_sources_are_read_from_the_containerfile(tmp_path):
    containerfile = tmp_path / "Containerfile.x"
    containerfile.write_text(
        "FROM python\nCOPY revive.toml /etc/revive.toml\n"
        "COPY acezero/__init__.py acezero/__init__.py\n"
        "COPY acezero/agents/simulation_scenarios/ acezero/agents/simulation_scenarios/\n"
    )
    assert hi.package_sources(containerfile) == [
        "acezero/__init__.py", "acezero/agents/simulation_scenarios/",
    ]


def test_an_unknown_image_is_an_error():
    with pytest.raises(KeyError):
        hi.build("cobol", run=FakeRun())


# --- ace setup -------------------------------------------------------------------


def _setup(argv, monkeypatch, *, podman=True, run=None):
    from acezero.cli import main as cli

    run = run or FakeRun()
    monkeypatch.setattr(hi, "_podman_available", lambda: podman)
    monkeypatch.setattr(hi.subprocess, "run", run)
    code = cli.cmd_setup(cli._build_parser().parse_args(["setup", *argv]))
    return code, run


def test_setup_builds_the_python_image_by_default(monkeypatch, capsys):
    code, run = _setup([], monkeypatch)
    assert code == 0
    assert [c[0][c[0].index("-t") + 1] for c in run.calls] == ["localhost/ace-harness:latest"]


def test_setup_all_builds_every_image(monkeypatch):
    code, run = _setup(["--all"], monkeypatch)
    assert code == 0
    assert len(run.calls) == 5


def test_setup_picks_images_by_flag(monkeypatch):
    code, run = _setup(["--go", "--simulation"], monkeypatch)
    tags = [c[0][c[0].index("-t") + 1] for c in run.calls]
    assert tags == ["localhost/ace-go-harness:latest", "localhost/ace-sim-harness:latest"]


def test_setup_without_podman_says_so_and_fails(monkeypatch, capsys):
    code, run = _setup([], monkeypatch, podman=False)
    assert code == 1
    assert run.calls == []
    assert "podman" in capsys.readouterr().err.lower()


def test_setup_dry_run_prints_commands_and_builds_nothing(monkeypatch, capsys):
    code, run = _setup(["--all", "--dry-run"], monkeypatch, podman=False)
    assert code == 0
    assert run.calls == []
    out = capsys.readouterr().out
    assert out.count("podman build") == 5


def test_setup_reports_a_failed_build(monkeypatch, capsys):
    code, _ = _setup([], monkeypatch, run=FakeRun(returncode=1))
    assert code == 1
    assert "failed" in capsys.readouterr().err.lower()
