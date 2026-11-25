# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_cycle_three_gets_a_fresh_single_file_patch_budget(tmp_path):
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
    worker.generate_implementation.return_value = "def foo():\n    return 2\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="1 failed", error="still failing"
    )

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )

    cycle_two = PodSpec(
        feature_requirement="Change foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )
    first_failure = pod.run_green(cycle_two)
    second_failure = pod.run_green(cycle_two)
    escalated_attempt = pod.run_green(cycle_two)

    assert not first_failure.passed
    assert not second_failure.passed
    # features/green_no_whole_file.feature: no whole-file fallback (#113 part 2).
    assert escalated_attempt.error.startswith("GREEN_PATCH_ESCALATED:")
    assert worker.generate_patch.call_count == 2
    assert worker.generate_implementation.call_count == 0

    cycle_three = PodSpec(
        feature_requirement="Change foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=3,
    )
    pod.run_green(cycle_three)

    assert worker.generate_patch.call_count == 3
    assert worker.generate_implementation.call_count == 0


def test_cycle_two_escalates_after_two_unapplied_patches(tmp_path):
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
    worker.generate_implementation.return_value = "def foo():\n    return 2\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="1 failed", error="still failing"
    )

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    cycle_two = PodSpec(
        feature_requirement="Change foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )

    first_result = pod.run_green(cycle_two)
    second_result = pod.run_green(cycle_two)
    third_result = pod.run_green(cycle_two)

    assert first_result.error.startswith("PATCH_APPLY_FAILED:")
    assert second_result.error.startswith("PATCH_APPLY_FAILED:")
    assert worker.generate_patch.call_count == 2
    # features/green_no_whole_file.feature: no whole-file fallback (#113 part 2).
    assert worker.generate_implementation.call_count == 0
    assert third_result.error.startswith("GREEN_PATCH_ESCALATED:")


def test_passing_patch_allows_another_patch_attempt_in_cycle_two(tmp_path):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert foo() == 2\n")

    worker = MagicMock()
    worker.generate_patch.side_effect = [
        "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE",
        "<<<<<<< SEARCH\ndef foo():\n    return 1\n=======\ndef foo():\n    return 2\n>>>>>>> REPLACE",
        "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE",
    ]

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    cycle_two = PodSpec(
        feature_requirement="Change foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
    )

    pod.run_green(cycle_two)
    passing_result = pod.run_green(cycle_two)
    final_result = pod.run_green(cycle_two)

    assert passing_result.passed
    assert worker.generate_patch.call_count == 3
    assert final_result.error.startswith("PATCH_APPLY_FAILED:")


def test_cycle_four_escalation_logs_no_fallback_warning(tmp_path, caplog):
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
    worker.generate_implementation.return_value = "def foo():\n    return 2\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="1 failed", error="still failing"
    )

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    cycle_four = PodSpec(
        feature_requirement="Change foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=4,
    )

    with caplog.at_level("WARNING"):
        pod.run_green(cycle_four)
        pod.run_green(cycle_four)
        pod.run_green(cycle_four)

    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.levelname == "WARNING"
    ]
    # features/green_no_whole_file.feature: there is no fallback to log.
    assert not any("falling back to whole-file generation" in w for w in warnings)
    assert worker.generate_implementation.call_count == 0


def test_cycle_one_without_implementation_generates_whole_file_without_fallback_warning(
    tmp_path, caplog
):
    implementation_file = tmp_path / "foo.py"
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert True\n")

    worker = MagicMock()
    worker.generate_implementation.return_value = "def foo():\n    return 1\n"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    cycle_one = PodSpec(
        feature_requirement="Add foo",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    assert not implementation_file.exists()
    with caplog.at_level("WARNING"):
        pod.run_green(cycle_one)

    worker.generate_implementation.assert_called_once()
    assert not any(
        record.levelname == "WARNING"
        and "falling back to whole-file generation" in record.getMessage()
        for record in caplog.records
    )


def test_multi_file_green_escalates_after_three_unapplied_patches_without_whole_file_generation(
    tmp_path,
):
    implementation_file = tmp_path / "foo.py"
    implementation_file.write_text("def foo():\n    return 1\n")
    extra_file = tmp_path / "bar.py"
    extra_file.write_text("def bar():\n    return 1\n")
    test_file = tmp_path / "test_foo.py"
    test_file.write_text("def test_foo():\n    assert True\n")

    worker = MagicMock()
    worker.generate_multi_file_patch.return_value = (
        f"<<<<<<< FILE: {implementation_file}\n"
        "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n=======\nx\n>>>>>>> REPLACE\n"
        f"<<<<<<< FILE: {extra_file}\n"
        "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n=======\nx\n>>>>>>> REPLACE"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="1 failed", error="still failing"
    )

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=True,
        patch_escalation_threshold=2,
    )
    cycle_two = PodSpec(
        feature_requirement="Change foo and bar",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
        extra_target_files=[extra_file],
    )

    pod.run_green(cycle_two)
    pod.run_green(cycle_two)
    third_result = pod.run_green(cycle_two)

    assert third_result.error.startswith("MULTI_FILE_GREEN_ESCALATED:")
    worker.generate_implementation.assert_not_called()
