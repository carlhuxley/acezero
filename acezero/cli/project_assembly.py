# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Assembly for `ace project` (issue #118): once every module is built, the
whole project's tests run together in one sandbox, plus, when the project
has an entry module, a check that it runs as a script (issue #115). Moved
out of project_builder.py."""

from pathlib import Path

ENTRY_SMOKE_TEST = "test_ace_entry_runs_as_script.py"


def entry_smoke_test(entry: str) -> str:
    """Return the generated smoke-test source for an entry script."""
    script_name = repr(f"{entry}.py")
    error_message = repr(f"python {entry}.py --help raised:")
    lines = [
        "import subprocess",
        "import sys",
        "from pathlib import Path",
        "",
        "",
        "def test_entry_module_runs_as_a_script():",
        "    here = Path(__file__).resolve().parent",
        "    proc = subprocess.run(",
        f"        [sys.executable, str(here / {script_name}), '--help'],",
        "        cwd=here, capture_output=True, text=True, timeout=30,",
        "    )",
        "    assert 'Traceback (most recent call last)' not in proc.stderr, (",
        f"        {error_message} + '\\n' + proc.stderr[-2000:]",
        "    )",
    ]
    return "\n".join(lines) + "\n"


def entry_extra_tests(entry: str, src_dir: Path) -> dict[str, str]:
    """Return the generated smoke test when the entry script exists."""
    if not entry:
        return {}
    entry_path = Path(src_dir) / f"{entry}.py"
    if not entry_path.is_file():
        return {}
    return {ENTRY_SMOKE_TEST: entry_smoke_test(entry)}


def _safe_read(path: Path) -> str:
    """Read a file, returning an empty string when it cannot be read."""
    try:
        return path.read_text()
    except (OSError, UnicodeError):
        return ""


def _read_python_files(directory: Path, pattern: str) -> dict[str, str]:
    """Read matching Python paths keyed by filename."""
    files: dict[str, str] = {}
    for path in Path(directory).glob(pattern):
        # Keep matching directories too; _safe_read returns an empty string for them.
        files[path.name] = _safe_read(path)
    return files


def run_assembly(
    test_dir: Path,
    src_dir: Path,
    *,
    extra_tests: dict[str, str] | None = None,
) -> tuple[bool, list[str]]:
    """Collect project files and run them in one sandbox when tests exist."""
    source_files = _read_python_files(src_dir, "*.py")
    test_files = _read_python_files(test_dir, "test_*.py")
    assembly_files = dict(source_files)
    assembly_files.update(test_files)
    if extra_tests:
        assembly_files.update(extra_tests)

    if not test_files and not extra_tests:
        return True, []

    local_names = {Path(name).stem for name in assembly_files}
    from acezero.utils.third_party_imports import infer_third_party_packages

    packages = infer_third_party_packages(
        list(assembly_files.values()),
        known_local_names=local_names,
    )

    from acezero.agents import podman_orchestrator, podman_runner, sandbox_image_builder

    try:
        image = sandbox_image_builder.ensure_image_with_packages(frozenset(packages))
    except sandbox_image_builder.SandboxImageBuildError as error:
        return False, [f"sandbox image build failed: {error}"]
    runner = podman_runner.PodmanRunner(
        image=image,
        test_timeout=60,
        writable_workdir=True,
    )
    orchestrator = podman_orchestrator.PodmanOrchestrator(runner)
    try:
        pulse = orchestrator.pulse(assembly_files)
    except podman_orchestrator.SecurityBreachError as error:
        return False, [f"SecurityBreach: {error}"]
    except Exception as error:
        return False, [f"assembly run error: {error}"]
    finally:
        orchestrator.stop()

    if pulse.passed:
        return True, []

    failure_text = (
        (pulse.error or "").strip()
        or (pulse.output or "").strip()
        or "assembly tests failed"
    )
    return False, [failure_text[:2000]]
