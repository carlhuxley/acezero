# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#86: GREEN/REFACTOR pulses also run the project's other test files that
import the target module, so a change that breaks them can't "pass".

Seen live: a REFACTOR of collaborator_summary.py broke 10 of another
feature's tests in the same module; only the feature's own test file was
pulsed, so the build reported Done.
"""
from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod, _imports_any

GOOD_IMPL = "class Gate:\n    ready = True\n"


class _Sandbox:
    """Fake orchestrator: fails a pulse when `rule(files)` says so."""

    def __init__(self, rule):
        self._rule = rule
        self.pulses: list[dict[str, str]] = []

    def pulse(self, files):
        self.pulses.append(dict(files))
        ok = not self._rule(files)
        return PhaseResult(passed=ok, output="passed" if ok else "1 failed")


def _setup(tmp_path, refactored: str, rule, other_tests: dict[str, str]):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_m.py").write_text("from m import Gate\n\ndef test_own():\n    assert Gate.ready\n")
    for name, src in other_tests.items():
        (tests / name).write_text(src)
    impl = tmp_path / "src" / "m.py"
    impl.parent.mkdir()
    impl.write_text(GOOD_IMPL)
    worker = MagicMock()
    worker.generate_refactor.return_value = refactored
    sandbox = _Sandbox(rule)
    pod = PythonLanguagePod(worker, tmp_path, sandbox)
    spec = PodSpec(feature_requirement="r", test_file=tests / "test_m.py", implementation_file=impl, cycle_number=1)
    return pod, sandbox, spec, impl


def test_refactor_that_breaks_another_test_file_of_the_module_is_rejected(tmp_path):
    broken = "class Gate:\n    ready = True  # BROKEN for test_other\n"
    pod, _, spec, impl = _setup(
        tmp_path, broken,
        rule=lambda f: "BROKEN" in f.get("m.py", "") and "test_other.py" in f,
        other_tests={"test_other.py": "from m import Gate\n\ndef test_other():\n    assert Gate\n"},
    )

    result = pod.run_refactor(spec)

    assert result.passed is False
    assert impl.read_text() == GOOD_IMPL  # the breaking refactor was not committed


def test_guard_file_that_fails_at_baseline_is_dropped_not_blocking(tmp_path):
    pod, sandbox, spec, impl = _setup(
        tmp_path, GOOD_IMPL + "# tidied\n",
        rule=lambda f: "test_needs_numpy.py" in f,  # e.g. a package the image lacks
        other_tests={
            "test_needs_numpy.py": "import numpy\nfrom m import Gate\n\ndef test_np():\n    assert Gate\n",
            "test_other.py": "from m import Gate\n\ndef test_other():\n    assert Gate\n",
        },
    )

    result = pod.run_refactor(spec)

    assert result.passed is True
    assert "# tidied" in impl.read_text()
    final = sandbox.pulses[-1]
    assert "test_other.py" in final and "test_needs_numpy.py" not in final


def test_unrelated_test_files_are_not_staged(tmp_path):
    pod, sandbox, spec, _ = _setup(
        tmp_path, GOOD_IMPL, rule=lambda f: False,
        other_tests={"test_unrelated.py": "from other import x\n\ndef test_x():\n    assert x\n"},
    )

    pod.run_refactor(spec)

    assert len(sandbox.pulses) == 1  # no baseline pulse: no candidates
    assert "test_unrelated.py" not in sandbox.pulses[0]


def test_baseline_is_resolved_once_per_build(tmp_path):
    pod, sandbox, spec, _ = _setup(
        tmp_path, GOOD_IMPL, rule=lambda f: False,
        other_tests={"test_other.py": "from m import Gate\n\ndef test_other():\n    assert Gate\n"},
    )

    pod.run_refactor(spec)
    pod.run_refactor(spec)

    assert len(sandbox.pulses) == 3  # one baseline + two refactor pulses


def test_imports_any_recognises_package_layout_forms():
    mod = {"acezero.utils.collaborator_summary"}
    assert _imports_any("from acezero.utils.collaborator_summary import summarize_module\n", mod)
    assert _imports_any("from acezero.utils import collaborator_summary\n", mod)
    assert _imports_any("import acezero.utils.collaborator_summary\n", mod)
    assert not _imports_any("from acezero.utils import patcher\n", mod)
    assert not _imports_any("from . import collaborator_summary\n", mod)
    assert not _imports_any("this is not python(\n", mod)
