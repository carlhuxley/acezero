# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_cycle_two_escalates_after_two_unapplied_patches_without_rewriting_existing_file(
    tmp_path,
):
    implementation_file = tmp_path / "foo.py"
    original_code = "def foo():\n    return 1\n"
    implementation_file.write_text(original_code)
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_patch.return_value = (
        "<<<<<<< SEARCH\n"
        "class TotallyUnrelated:\n"
        "    pass\n"
        "    pass\n"
        "=======\n"
        "x\n"
        ">>>>>>> REPLACE"
    )
    worker.generate_implementation.return_value = "def foo():\n    return 999\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    spec = PodSpec(
        feature_requirement="Keep foo unchanged when patches fail",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )

    first = pod.run_green(spec)
    second = pod.run_green(spec)
    third = pod.run_green(spec)

    assert first.error is not None and first.error.startswith("PATCH_APPLY_FAILED: ")
    assert second.error is not None and second.error.startswith("PATCH_APPLY_FAILED: ")
    last_failure = second.error.removeprefix("PATCH_APPLY_FAILED: ")
    assert third.error == (
        "GREEN_PATCH_ESCALATED: 2 patch failure(s) on "
        f"{implementation_file} in cycle 2 -- GREEN does not regenerate an "
        f"existing file whole. Last patch failure: {last_failure}"
    )
    worker.generate_implementation.assert_not_called()
    assert worker.generate_patch.call_count == 2
    orchestrator.pulse.assert_not_called()
    assert implementation_file.read_text() == original_code


def test_escalation_reports_latest_patch_failure_not_an_earlier_search(tmp_path):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_patch.side_effect = [
        (
            "<<<<<<< SEARCH\n"
            "class TotallyUnrelated:\n"
            "    pass\n"
            "    pass\n"
            "=======\n"
            "x\n"
            ">>>>>>> REPLACE"
        ),
        (
            "<<<<<<< SEARCH\n"
            "def missing_function():\n"
            "    return 0\n"
            "=======\n"
            "def missing_function():\n"
            "    return 1\n"
            ">>>>>>> REPLACE"
        ),
    ]
    worker.generate_implementation.return_value = "def foo():\n    return 1\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    spec = PodSpec(
        feature_requirement="Keep foo unchanged when patches fail",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )

    first = pod.run_green(spec)
    second = pod.run_green(spec)
    third = pod.run_green(spec)

    assert first.error is not None and first.error.startswith("PATCH_APPLY_FAILED: ")
    assert second.error is not None and second.error.startswith("PATCH_APPLY_FAILED: ")
    assert third.error is not None
    assert third.error.endswith(
        " Last patch failure: "
        + second.error.removeprefix("PATCH_APPLY_FAILED: ")
    )
    assert "TotallyUnrelated" not in third.error


def test_zero_patch_threshold_escalates_existing_file_without_generation(tmp_path):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=0,
    )
    spec = PodSpec(
        feature_requirement="Keep foo unchanged",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.run_green(spec)

    assert result.error == (
        "GREEN_PATCH_ESCALATED: 0 patch failure(s) on "
        f"{implementation_file} in cycle 1 -- GREEN does not regenerate an "
        "existing file whole."
    )
    worker.generate_patch.assert_not_called()
    worker.generate_implementation.assert_not_called()


def test_cycle_three_unapplied_patches_logs_no_whole_file_fallback_warning(
    tmp_path, caplog
):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_patch.return_value = (
        "<<<<<<< SEARCH\n"
        "class TotallyUnrelated:\n"
        "    pass\n"
        "    pass\n"
        "=======\n"
        "x\n"
        ">>>>>>> REPLACE"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    spec = PodSpec(
        feature_requirement="Keep foo unchanged when patches fail",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=3,
    )

    with caplog.at_level("WARNING"):
        for _ in range(3):
            pod.run_green(spec)

    assert not any(
        record.levelname == "WARNING"
        and "falling back to whole-file generation" in record.message
        for record in caplog.records
    )


def test_patch_mode_without_existing_implementation_generates_whole_file_once(tmp_path):
    implementation_file = tmp_path / "foo.py"
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_implementation.return_value = "def foo():\n    return 1\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
    )
    spec = PodSpec(
        feature_requirement="Add foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    pod.run_green(spec)

    worker.generate_implementation.assert_called_once()
    worker.generate_patch.assert_not_called()


def test_cycle_two_with_patch_mode_off_generates_existing_file_once(tmp_path):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_implementation.return_value = "def foo():\n    return 2\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    spec = PodSpec(
        feature_requirement="Update foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )

    pod.run_green(spec)

    worker.generate_implementation.assert_called_once()
    worker.generate_patch.assert_not_called()


def test_cycle_three_gets_patch_after_cycle_two_escalation_without_whole_file_generation(
    tmp_path,
):
    implementation_file = tmp_path / "foo.py"
    original_code = "def foo():\n    return 1\n"
    implementation_file.write_text(original_code)
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_patch.return_value = (
        "<<<<<<< SEARCH\n"
        "class TotallyUnrelated:\n"
        "    pass\n"
        "    pass\n"
        "=======\n"
        "x\n"
        ">>>>>>> REPLACE"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    cycle_two = PodSpec(
        feature_requirement="Keep foo unchanged when patches fail",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )
    cycle_three = PodSpec(
        feature_requirement="Keep foo unchanged when patches fail",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=3,
    )

    first = pod.run_green(cycle_two)
    second = pod.run_green(cycle_two)
    escalated = pod.run_green(cycle_two)
    cycle_three_result = pod.run_green(cycle_three)

    assert first.error is not None and first.error.startswith("PATCH_APPLY_FAILED: ")
    assert second.error is not None and second.error.startswith("PATCH_APPLY_FAILED: ")
    assert escalated.error is not None and escalated.error.startswith(
        "GREEN_PATCH_ESCALATED: "
    )
    assert cycle_three_result.error is not None and cycle_three_result.error.startswith(
        "PATCH_APPLY_FAILED: "
    )
    assert worker.generate_patch.call_count == 3
    worker.generate_implementation.assert_not_called()
    assert implementation_file.read_text() == original_code


def test_escalate_at_threshold_uses_applying_patch_instead_of_whole_file_generation(
    tmp_path,
):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 1\n")

    worker = MagicMock()
    worker.generate_patch.side_effect = [
        (
            "<<<<<<< SEARCH\n"
            "class TotallyUnrelated:\n"
            "    pass\n"
            "    pass\n"
            "=======\n"
            "x\n"
            ">>>>>>> REPLACE"
        ),
        (
            "<<<<<<< SEARCH\n"
            "def foo():\n"
            "    return 1\n"
            "=======\n"
            "def foo():\n"
            "    return 2\n"
            ">>>>>>> REPLACE"
        ),
    ]

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="")
    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=1,
        escalation_llm_client=MagicMock(),
    )
    spec = PodSpec(
        feature_requirement="Update foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )

    first = pod.run_green(spec)
    result = pod.run_green(spec, escalate=True)

    assert first.error is not None and first.error.startswith("PATCH_APPLY_FAILED: ")
    assert worker.generate_patch.call_count == 2
    worker.generate_implementation.assert_not_called()
    assert result.passed
    assert result.error is None or not result.error.startswith("GREEN_PATCH_ESCALATED: ")
    assert implementation_file.read_text() == "def foo():\n    return 2\n"
