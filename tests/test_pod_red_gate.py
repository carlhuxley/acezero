# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#82: PythonLanguagePod rejects a RED test it must not commit.

Two shapes seen live: a new test that fails building its own collaborator
fixtures (pydantic ValidationError on DeltaBullet), and a RED output that
silently dropped earlier cycles' tests while "rewriting the complete file".
Either way the test file is left untouched and the result has output=""
so TDDCycleRunner retries RED with the reason. Since red_append, a reply
that omits earlier tests is appended to the file instead, keeping them.
"""
from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod

OLD = "def test_old():\n    assert True\n"
VALIDATION_OUTPUT = (
    "test_m.py::test_new FAILED\n"
    "___________________________ test_new ___________________________\n"
    "test_m.py:5: in test_new\n"
    '    DeltaBullet(content="x")\n'
    "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet\n"
    "E   section\n"
)


def _pod(tmp_path, generated: str, pulse: PhaseResult) -> PythonLanguagePod:
    worker = MagicMock()
    worker.generate_test.return_value = generated
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse
    return PythonLanguagePod(worker, tmp_path, orchestrator)


def _spec(tmp_path, existing: str | None = OLD) -> PodSpec:
    test_file = tmp_path / "tests" / "test_m.py"
    if existing is not None:
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text(existing)
    impl = tmp_path / "src" / "m.py"
    impl.parent.mkdir(parents=True, exist_ok=True)
    impl.write_text("class Gate:\n    pass\n")
    return PodSpec(feature_requirement="r", test_file=test_file, implementation_file=impl, cycle_number=1)


def test_collaborator_construction_failure_is_rejected_uncommitted(tmp_path):
    new = OLD + '\ndef test_new():\n    DeltaBullet(content="x")\n'
    pod = _pod(tmp_path, new, PhaseResult(passed=False, output=VALIDATION_OUTPUT))
    s = _spec(tmp_path)
    result = pod.run_red(s)
    assert result.output == ""
    assert result.error.startswith("RED_INVALID:")
    assert "DeltaBullet" in result.error
    assert "def test_new" in result.error  # the rejected test, for the retry / Reflector
    assert s.test_file.read_text() == OLD


def test_valid_red_failure_is_committed(tmp_path):
    new = OLD + "\ndef test_new():\n    assert Gate().ready\n"
    output = (
        "___________________________ test_new ___________________________\n"
        "E   AttributeError: 'Gate' object has no attribute 'ready'\n"
    )
    pod = _pod(tmp_path, new, PhaseResult(passed=False, output=output))
    s = _spec(tmp_path)
    result = pod.run_red(s)
    assert result.output == output
    assert "def test_new" in s.test_file.read_text()


def test_red_that_omits_existing_tests_has_them_kept(tmp_path):
    # features/red_append.feature: a reply without test_old is an addition,
    # appended to the file, so test_old can no longer be dropped.
    new = "def test_new():\n    assert False\n"
    pod = _pod(tmp_path, new, PhaseResult(passed=False, output="1 failed"))
    s = _spec(tmp_path)
    result = pod.run_red(s)
    # _ensure_test_import then adds the module import, as for any reply.
    merged = "from m import *\n" + OLD + "\n\n" + new
    assert result.output == "1 failed"
    assert pod._orchestrator.pulse.call_args.args[0]["test_m.py"] == merged
    assert s.test_file.read_text() == merged


def test_first_red_with_no_existing_file_is_unaffected(tmp_path):
    new = "def test_new():\n    assert Gate().ready\n"
    output = "E   AttributeError: 'Gate' object has no attribute 'ready'\n"
    pod = _pod(tmp_path, new, PhaseResult(passed=False, output=output))
    s = _spec(tmp_path, existing=None)
    result = pod.run_red(s)
    assert result.output == output
    assert s.test_file.exists()


def test_setup_error_the_patterns_miss_is_rejected_by_its_frames(tmp_path):
    """#91: the pod hands the classifier the file names and test source, so
    a NameError in the test's own setup is caught too."""
    new = OLD + "\ndef test_new():\n    x = make_fixture()\n    assert Gate().ready == x\n"
    output = (
        "___________________________ test_new ___________________________\n"
        "test_m.py:5: in test_new\n"
        "    x = make_fixture()\n"
        "E   NameError: name 'make_fixture' is not defined\n"
    )
    pod = _pod(tmp_path, new, PhaseResult(passed=False, output=output))
    s = _spec(tmp_path)
    result = pod.run_red(s)
    assert result.output == ""
    assert result.error.startswith("RED_INVALID: NameError")
    assert s.test_file.read_text() == OLD
