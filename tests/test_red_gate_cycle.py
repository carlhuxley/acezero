# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path
from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.agents.worker_agent import WorkerAgent


class _RedRejectionRetryPod:
    def __init__(self, red_results):
        self._red_results = list(red_results)
        self.red_error_outputs = []

    def run_red(self, spec):
        self.red_error_outputs.append(spec.error_output)
        return self._red_results[len(self.red_error_outputs) - 1]

    def run_green(self, spec, **kwargs):
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_red_retry_receives_red_invalid_reason_only_on_second_attempt(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: RED retry carries rejection reason",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    rejected = PhaseResult(
        passed=False,
        output="",
        error=(
            "RED_INVALID: test setup failed before reaching the target: "
            "1 validation error for DeltaBullet"
        ),
    )
    pod = _RedRejectionRetryPod(
        [rejected, PhaseResult(passed=False, output="1 failed")]
    )

    TDDCycleRunner(pod, max_red_attempts=2).run(spec)

    assert len(pod.red_error_outputs) == 2
    assert pod.red_error_outputs[0] == ""
    assert "validation error for DeltaBullet" in pod.red_error_outputs[1]


class _GreenRecordingRedRetryPod:
    def __init__(self, red_results):
        self._red_results = list(red_results)
        self.red_calls = 0
        self.green_error_outputs = []

    def run_red(self, spec):
        result = self._red_results[self.red_calls]
        self.red_calls += 1
        return result

    def run_green(self, spec, **kwargs):
        self.green_error_outputs.append(spec.error_output)
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_green_error_output_is_empty_after_red_invalid_retry_succeeds(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: GREEN does not inherit RED rejection reason",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    rejected = PhaseResult(
        passed=False,
        output="",
        error=(
            "RED_INVALID: test setup failed before reaching the target: "
            "1 validation error for DeltaBullet"
        ),
    )
    pod = _GreenRecordingRedRetryPod(
        [rejected, PhaseResult(passed=False, output="1 failed")]
    )

    TDDCycleRunner(pod, max_red_attempts=2).run(spec)

    assert len(pod.green_error_outputs) > 0
    assert pod.green_error_outputs[0] == ""


def test_red_prompt_omits_rejection_notice_when_error_output_empty(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: RED prompt is unchanged without rejection reason",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
        error_output="",
    )

    agent = WorkerAgent(MagicMock())
    prompt = agent._test_prompt(spec, "")

    assert "previous test was rejected" not in prompt


def test_red_prompt_shows_rejection_reason_when_error_output_set(tmp_path: Path):
    spec = PodSpec(
        feature_requirement="Feature: RED prompt shows the rejection reason",
        test_file=tmp_path / "tests" / "test_feature.py",
        implementation_file=tmp_path / "src" / "feature.py",
        cycle_number=1,
        error_output=(
            "RED_INVALID: test setup failed before reaching the target: "
            "1 validation error for DeltaBullet"
        ),
    )

    prompt = WorkerAgent(MagicMock())._test_prompt(spec, "")

    assert "validation error for DeltaBullet" in prompt
    assert "previous test was rejected" in prompt


class _RedAppendingGreenFailingPod:
    def __init__(self):
        self.green_calls = 0

    def run_red(self, spec):
        existing = spec.test_file.read_text()
        spec.test_file.write_text(existing + "def test_new():\n    assert False\n")
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec, **kwargs):
        self.green_calls += 1
        return PhaseResult(passed=False, output="1 failed", error="still failing")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_failed_green_restores_test_file_to_pre_red_content(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_old():\n    assert True\n")
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: failed GREEN leaves no self-broken test behind",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    pod = _RedAppendingGreenFailingPod()

    result = TDDCycleRunner(pod, max_green_attempts=2).run(spec)

    assert result.success is False
    assert test_file.read_text() == "def test_old():\n    assert True\n"


class _RedCreatingGreenFailingPod:
    def __init__(self):
        self.green_calls = 0

    def run_red(self, spec):
        spec.test_file.write_text("def test_new():\n    assert False\n")
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec, **kwargs):
        self.green_calls += 1
        return PhaseResult(passed=False, output="1 failed", error="still failing")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_failed_green_removes_test_file_created_by_red(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    assert not test_file.exists()
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: failed GREEN removes a test file that RED created",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    pod = _RedCreatingGreenFailingPod()

    TDDCycleRunner(pod, max_green_attempts=2).run(spec)

    assert not test_file.exists()


class _RedAppendingStagnantGreenPod:
    def __init__(self):
        self.green_calls = 0

    def run_red(self, spec):
        existing = spec.test_file.read_text()
        spec.test_file.write_text(existing + "def test_new():\n    assert False\n")
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec, **kwargs):
        self.green_calls += 1
        return PhaseResult(passed=False, output="1 failed", error="still failing")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_reflector_sees_failed_red_test_before_it_is_removed(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_old():\n    assert True\n")
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: Reflector sees the failed test before removal",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    pod = _RedAppendingStagnantGreenPod()
    reflector = MagicMock()
    curator = MagicMock()

    TDDCycleRunner(
        pod,
        max_green_attempts=2,
        reflector=reflector,
        curator=curator,
    ).run(spec)

    assert reflector.reflect.call_count == 1
    call = reflector.reflect.call_args
    if "generator_output" in call.kwargs:
        generator_output = call.kwargs["generator_output"]
    else:
        generator_output = call.args[1]
    assert "def test_new" in str(generator_output.trajectory)
    assert test_file.read_text() == "def test_old():\n    assert True\n"


class _RedAppendingPassingCyclePod:
    def run_red(self, spec):
        existing = spec.test_file.read_text()
        spec.test_file.write_text(existing + "def test_new():\n    assert True\n")
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec, **kwargs):
        return PhaseResult(passed=True, output="2 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="2 passed")

    def token_usage(self):
        return []


def test_passing_cycle_keeps_test_appended_by_red(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_old():\n    assert True\n")
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: a passing cycle keeps its new test",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    pod = _RedAppendingPassingCyclePod()

    TDDCycleRunner(pod).run(spec)

    assert "def test_new" in test_file.read_text()


class _RedAlwaysRejectedPod:
    def __init__(self):
        self.red_calls = 0

    def run_red(self, spec):
        self.red_calls += 1
        return PhaseResult(
            passed=False,
            output="",
            error=(
                "RED_INVALID: test setup failed before reaching the target: "
                "1 validation error for DeltaBullet"
            ),
        )

    def run_green(self, spec, **kwargs):
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_red_rejected_on_every_attempt_aborts_and_feeds_reflector(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: RED rejected on every attempt is learned from",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    pod = _RedAlwaysRejectedPod()
    reflector = MagicMock()
    curator = MagicMock()

    result = TDDCycleRunner(
        pod,
        max_red_attempts=2,
        reflector=reflector,
        curator=curator,
    ).run(spec)

    assert result.error is not None
    assert result.error.startswith("RED aborted")
    assert reflector.reflect.call_count == 1
    call = reflector.reflect.call_args
    if "environment_feedback" in call.kwargs:
        environment_feedback = call.kwargs["environment_feedback"]
    else:
        environment_feedback = call.args[2]
    assert "validation error for DeltaBullet" in str(environment_feedback.feedback)


class _RedForbiddenImportAbortPod:
    def run_red(self, spec):
        return PhaseResult(passed=False, output="", error="ForbiddenImport: os")

    def run_green(self, spec, **kwargs):
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def test_forbidden_import_red_abort_is_not_sent_to_reflector(tmp_path: Path):
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file = tmp_path / "src" / "feature.py"
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    spec = PodSpec(
        feature_requirement="Feature: other RED aborts are not learned from",
        test_file=test_file,
        implementation_file=impl_file,
        cycle_number=1,
    )
    pod = _RedForbiddenImportAbortPod()
    reflector = MagicMock()
    curator = MagicMock()

    TDDCycleRunner(
        pod,
        reflector=reflector,
        curator=curator,
    ).run(spec)

    reflector.reflect.assert_not_called()
