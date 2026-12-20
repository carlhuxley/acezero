# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The hand glue of features/refactor_scope_prompt.feature: the pod sets
PodSpec.refactor_scope from the cycle start, and both REFACTOR prompts
carry scope_note when it is set."""

from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.worker_agent import NO_REFACTOR_CHANGES, WorkerAgent
from acezero.utils.refactor_scope import scope_note

CYCLE_START = "LIMIT = 5\n\n\ndef deposit(x):\n    return x\n\n\ndef withdraw(x):\n    return x\n"
GREEN = "LIMIT = 5\n\n\ndef deposit(x):\n    return x\n\n\ndef withdraw(x):\n    return -x\n"


def _pod_and_spec(tmp_path, *, patch_mode=True):
    impl = tmp_path / "src" / "m.py"
    impl.parent.mkdir(parents=True)
    impl.write_text(GREEN)
    test = tmp_path / "tests" / "test_m.py"
    test.parent.mkdir(parents=True)
    test.write_text("def test_x():\n    pass\n")
    worker = MagicMock()
    worker.generate_refactor_patch.return_value = NO_REFACTOR_CHANGES
    worker.generate_refactor.side_effect = RuntimeError("stop here")
    pod = PythonLanguagePod(worker, tmp_path, MagicMock(), use_patch_mode=patch_mode)
    spec = PodSpec(feature_requirement="f", test_file=test, implementation_file=impl, cycle_number=2)
    return pod, spec, worker


def _sent_spec(worker, patch_mode):
    call = (worker.generate_refactor_patch if patch_mode else worker.generate_refactor).call_args
    return call.args[0]


@pytest.mark.parametrize("patch_mode", [True, False])
def test_the_pod_gives_refactor_the_units_green_changed(tmp_path, patch_mode):
    pod, spec, worker = _pod_and_spec(tmp_path, patch_mode=patch_mode)
    pod._cycle_start_impl[(str(spec.implementation_file), 2)] = CYCLE_START

    pod.run_refactor(spec)

    assert _sent_spec(worker, patch_mode).refactor_scope == ["withdraw"]


def test_no_cycle_start_means_no_scope(tmp_path):
    pod, spec, worker = _pod_and_spec(tmp_path)

    pod.run_refactor(spec)

    assert _sent_spec(worker, True).refactor_scope is None


def test_a_cycle_start_that_does_not_parse_means_no_scope(tmp_path):
    pod, spec, worker = _pod_and_spec(tmp_path)
    pod._cycle_start_impl[(str(spec.implementation_file), 2)] = "def broken(:\n"

    pod.run_refactor(spec)

    assert _sent_spec(worker, True).refactor_scope is None


def test_green_changing_nothing_gives_an_empty_scope(tmp_path):
    pod, spec, worker = _pod_and_spec(tmp_path)
    pod._cycle_start_impl[(str(spec.implementation_file), 2)] = GREEN

    pod.run_refactor(spec)

    assert _sent_spec(worker, True).refactor_scope == []


def _worker():
    worker = WorkerAgent.__new__(WorkerAgent)
    worker.cognitive_trace = False
    worker.refactor_size_check = False
    return worker


@pytest.mark.parametrize("builder", ["_refactor_prompt", "_refactor_patch_prompt"])
def test_both_refactor_prompts_carry_the_note_when_scope_is_set(tmp_path, builder):
    spec = PodSpec(feature_requirement="f", test_file=tmp_path / "t.py",
                   implementation_file=tmp_path / "m.py", cycle_number=1,
                   refactor_scope=["<module>", "withdraw"])

    prompt = getattr(_worker(), builder)(spec, GREEN)

    assert scope_note(["<module>", "withdraw"]) in prompt


@pytest.mark.parametrize("builder", ["_refactor_prompt", "_refactor_patch_prompt"])
def test_an_empty_scope_still_carries_its_note(tmp_path, builder):
    spec = PodSpec(feature_requirement="f", test_file=tmp_path / "t.py",
                   implementation_file=tmp_path / "m.py", cycle_number=1, refactor_scope=[])

    prompt = getattr(_worker(), builder)(spec, GREEN)

    assert scope_note([]) in prompt


@pytest.mark.parametrize("builder", ["_refactor_prompt", "_refactor_patch_prompt"])
def test_no_scope_means_no_note(tmp_path, builder):
    spec = PodSpec(feature_requirement="f", test_file=tmp_path / "t.py",
                   implementation_file=tmp_path / "m.py", cycle_number=1)

    prompt = getattr(_worker(), builder)(spec, GREEN)

    assert "Scope: this cycle changed" not in prompt
