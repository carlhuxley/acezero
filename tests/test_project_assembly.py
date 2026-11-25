# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_entry_smoke_test_cli_and_backup_scheduler_contract():
    from acezero.cli.project_assembly import ENTRY_SMOKE_TEST, entry_smoke_test

    expected = (
        "import subprocess\n"
        "import sys\n"
        "from pathlib import Path\n"
        "\n"
        "\n"
        "def test_entry_module_runs_as_a_script():\n"
        "    here = Path(__file__).resolve().parent\n"
        "    proc = subprocess.run(\n"
        "        [sys.executable, str(here / 'cli.py'), '--help'],\n"
        "        cwd=here, capture_output=True, text=True, timeout=30,\n"
        "    )\n"
        "    assert 'Traceback (most recent call last)' not in proc.stderr, (\n"
        "        'python cli.py --help raised:' + '\\n' + proc.stderr[-2000:]\n"
        "    )\n"
    )
    assert entry_smoke_test("cli") == expected
    assert ENTRY_SMOKE_TEST == "test_ace_entry_runs_as_script.py"

    backup_smoke_test = entry_smoke_test("backup_scheduler")
    assert "str(here / 'backup_scheduler.py')" in backup_smoke_test
    assert "'python backup_scheduler.py --help raised:'" in backup_smoke_test
    compile(backup_smoke_test, ENTRY_SMOKE_TEST, "exec")


def test_entry_extra_tests_only_adds_smoke_test_for_existing_entry(tmp_path):
    from acezero.cli.project_assembly import (
        ENTRY_SMOKE_TEST,
        entry_extra_tests,
        entry_smoke_test,
    )

    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "cli.py").write_text("")

    assert entry_extra_tests("cli", src_dir) == {
        ENTRY_SMOKE_TEST: entry_smoke_test("cli")
    }
    assert entry_extra_tests("", src_dir) == {}
    assert entry_extra_tests("main", src_dir) == {}


def test_run_assembly_skips_sandbox_when_test_dir_has_only_helper(tmp_path):
    from unittest.mock import patch

    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text("def call_api():\n    return None\n")
    (test_dir / "helper.py").write_text("def helper():\n    return None\n")

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages"
        ) as ensure_image,
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        assert run_assembly(test_dir, src_dir) == (True, [])
        ensure_image.assert_not_called()
        orchestrator.assert_not_called()


def test_run_assembly_combines_source_tests_and_extra_tests_in_one_sandbox(tmp_path):
    from unittest.mock import patch

    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text("import storage\n")
    (src_dir / "storage.py").write_text("X = 1\n")
    (test_dir / "test_api.py").write_text("def test_x(): pass\n")
    (test_dir / "helper.py").write_text("H = 1\n")

    expected_files = {
        "api.py": "import storage\n",
        "storage.py": "X = 1\n",
        "test_api.py": "def test_x(): pass\n",
        "test_entry.py": "def test_e(): pass\n",
    }

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            return_value="localhost/img:1",
        ),
        patch("acezero.agents.podman_runner.PodmanRunner") as runner,
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        orchestrator.return_value.pulse.return_value.passed = True

        result = run_assembly(
            test_dir,
            src_dir,
            extra_tests={"test_entry.py": "def test_e(): pass\n"},
        )

    assert result == (True, [])
    runner.assert_called_once_with(
        image="localhost/img:1",
        test_timeout=60,
        writable_workdir=True,
    )
    assert orchestrator.return_value.pulse.call_count == 1
    orchestrator.return_value.pulse.assert_called_once_with(expected_files)
    orchestrator.return_value.stop.assert_called_once_with()


def test_run_assembly_reports_image_build_failure_without_starting_orchestrator(tmp_path):
    from unittest.mock import patch

    from acezero.agents.sandbox_image_builder import SandboxImageBuildError
    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text("from flask import Flask\n")
    (test_dir / "test_api.py").write_text("")

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            side_effect=SandboxImageBuildError("no matching distribution"),
        ),
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        result = run_assembly(test_dir, src_dir)

    assert result == (False, ["sandbox image build failed: no matching distribution"])
    orchestrator.assert_not_called()


def test_run_assembly_infers_flask_without_treating_sibling_as_package(tmp_path):
    from unittest.mock import patch

    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "storage.py").write_text("def load_data(): return {}\n")
    (src_dir / "api.py").write_text("from flask import Flask\nimport storage\n")
    (test_dir / "test_api.py").write_text("")

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            return_value="localhost/img:1",
        ) as ensure_image,
        patch("acezero.agents.podman_runner.PodmanRunner"),
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        orchestrator.return_value.pulse.return_value.passed = True
        run_assembly(test_dir, src_dir)

    ensure_image.assert_called_once_with(frozenset({"flask"}))


def test_run_assembly_reports_pulse_exceptions_and_stops_sandbox(tmp_path):
    from unittest.mock import patch

    from acezero.agents.podman_orchestrator import SecurityBreachError
    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text("def call_api():\n    return None\n")
    (test_dir / "test_api.py").write_text("def test_api():\n    pass\n")

    cases = (
        (SecurityBreachError("denied"), (False, ["SecurityBreach: denied"])),
        (RuntimeError("boom"), (False, ["assembly run error: boom"])),
    )
    for error, expected in cases:
        with (
            patch(
                "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
                return_value="localhost/img:1",
            ),
            patch("acezero.agents.podman_runner.PodmanRunner"),
            patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
        ):
            orchestrator.return_value.pulse.side_effect = error

            assert run_assembly(test_dir, src_dir) == expected
            orchestrator.return_value.stop.assert_called_once_with()


def test_run_assembly_trims_and_falls_back_through_pulse_failure_details(tmp_path):
    from unittest.mock import MagicMock, patch

    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text("def call_api():\n    return None\n")
    (test_dir / "test_api.py").write_text("def test_api():\n    pass\n")

    phases = [
        MagicMock(passed=False, error="  " + "x" * 3000 + "  ", output=""),
        MagicMock(passed=False, error=None, output=" 1 failed \n"),
        MagicMock(passed=False, error="", output=""),
    ]

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            return_value="localhost/img:1",
        ),
        patch("acezero.agents.podman_runner.PodmanRunner"),
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        orchestrator.return_value.pulse.side_effect = phases

        assert run_assembly(test_dir, src_dir) == (False, ["x" * 2000])
        assert run_assembly(test_dir, src_dir) == (False, ["1 failed"])
        assert run_assembly(test_dir, src_dir) == (False, ["assembly tests failed"])


def test_run_assembly_uses_ace_package_inference_for_stdlib_and_yaml(tmp_path):
    from unittest.mock import patch

    import acezero.cli.project_assembly as project_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text(
        "import os\nimport sys\nimport yaml\nfrom flask import Flask\nimport storage\n"
    )
    (src_dir / "storage.py").write_text("X = 1\n")
    (test_dir / "test_api.py").write_text("def test_x(): pass\n")

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            return_value="localhost/img:1",
        ) as ensure_image,
        patch("acezero.agents.podman_runner.PodmanRunner"),
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        orchestrator.return_value.pulse.return_value.passed = True
        project_assembly.run_assembly(test_dir, src_dir)

    ensure_image.assert_called_once_with(frozenset({"PyYAML", "flask"}))
    assert not hasattr(project_assembly, "infer_third_party_packages")


def test_run_assembly_signature_requires_keyword_only_extra_tests():
    import inspect

    from acezero.cli.project_assembly import run_assembly

    parameters = inspect.signature(run_assembly).parameters

    assert list(parameters) == ["test_dir", "src_dir", "extra_tests"]
    assert parameters["extra_tests"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["extra_tests"].default is None


def test_run_assembly_includes_python_named_directory_as_empty_text(tmp_path):
    from unittest.mock import patch

    from acezero.cli.project_assembly import run_assembly

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "api.py").write_text("X = 1\n")
    (src_dir / "pkg.py").mkdir()
    (test_dir / "test_api.py").write_text("def test_x(): pass\n")

    with (
        patch(
            "acezero.agents.sandbox_image_builder.ensure_image_with_packages",
            return_value="localhost/img:1",
        ),
        patch("acezero.agents.podman_runner.PodmanRunner"),
        patch("acezero.agents.podman_orchestrator.PodmanOrchestrator") as orchestrator,
    ):
        orchestrator.return_value.pulse.return_value.passed = True

        result = run_assembly(test_dir, src_dir)

    assert result == (True, [])
    files = orchestrator.return_value.pulse.call_args.args[0]
    assert files["pkg.py"] == ""
    assert files["api.py"] == "X = 1\n"
