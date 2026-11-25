# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

from acezero.agents.language_pod import PhaseResult, TokenUsage
from acezero.agents.polyglot_tdd_runner import PolyglotTDDRunner
from acezero.agents.redundancy_checker import RedundancyPreChecker


class _PythonPod:
    def __init__(self):
        self.red_calls = 0

    def run_red(self, spec):
        self.red_calls += 1
        return PhaseResult(passed=False, output="1 failed")

    def run_green(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return [TokenUsage(cycle_number=1, input_tokens=1, output_tokens=0)]


class _PodFactory:
    def __init__(self, pod):
        self.pod = pod

    def create(self, language, **kwargs):
        return self.pod


def test_word_overlap_does_not_skip_python_feature_run(tmp_path: Path):
    test_file = tmp_path / "test_calc.py"
    test_file.write_text(
        "def test_add_numbers(): assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    feature_file = tmp_path / "calc.feature"
    feature_file.write_text(
        "Feature: Add numbers\n"
        "  Scenario: Adds two numbers\n"
        "    Given the numbers 2 and 3\n"
        "    When they are added\n"
        "    Then the result is 5\n",
        encoding="utf-8",
    )
    implementation_file = tmp_path / "calc.py"
    implementation_file.write_text("", encoding="utf-8")

    pod = _PythonPod()
    runner = PolyglotTDDRunner(
        _PodFactory(pod),
        redundancy_checker=RedundancyPreChecker(),
    )

    result = runner.run_from_feature(
        feature_file,
        languages=["python"],
        test_file=test_file,
        implementation_file=implementation_file,
    )

    assert pod.red_calls > 0
    assert result.language_results["python"].cycles_to_green == 1


def test_same_named_existing_test_skips_python_feature_run(tmp_path: Path):
    test_file = tmp_path / "test_calc.py"
    test_file.write_text("def test_calc(): assert True\n", encoding="utf-8")
    feature_file = tmp_path / "calc.feature"
    feature_file.write_text(
        "Feature: Add numbers\n"
        "  Scenario: Adds two numbers\n"
        "    Given the numbers 2 and 3\n"
        "    When they are added\n"
        "    Then the result is 5\n",
        encoding="utf-8",
    )
    implementation_file = tmp_path / "calc.py"
    implementation_file.write_text("", encoding="utf-8")

    pod = _PythonPod()
    runner = PolyglotTDDRunner(
        _PodFactory(pod),
        redundancy_checker=RedundancyPreChecker(),
    )

    result = runner.run_from_feature(
        feature_file,
        languages=["python"],
        test_file=test_file,
        implementation_file=implementation_file,
    )

    assert pod.red_calls == 0
    assert result.language_results["python"].cycles_to_green == 0


def test_plain_run_keeps_word_overlap_redundancy_skip(tmp_path: Path):
    test_file = tmp_path / "test_calc.py"
    test_file.write_text(
        "def test_add_numbers(): assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    implementation_file = tmp_path / "calc.py"
    implementation_file.write_text("", encoding="utf-8")

    pod = _PythonPod()
    runner = PolyglotTDDRunner(
        _PodFactory(pod),
        redundancy_checker=RedundancyPreChecker(),
    )

    result = runner.run(
        feature_requirement="Add numbers. Scenarios: Adds two numbers (3 steps)",
        test_file=test_file,
        implementation_file=implementation_file,
        languages=["python"],
    )

    assert pod.red_calls == 0
    assert result.language_results["python"].cycles_to_green == 0
