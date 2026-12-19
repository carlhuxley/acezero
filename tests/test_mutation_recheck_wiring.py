# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Mutation recheck glue (features/mutation_recheck.feature): findings carry
their line's text, PythonLanguagePod.recheck_mutations reruns each survivor
against the final code and tests, and `ace tdd` reports both counts.

Hand-written: ACE's sandbox cannot import the pod. Mocked worker and
orchestrator; a mutant "survives" when its source holds a marker.
"""

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.cli.main import _report_mutations

START = "def price(qty):\n    return qty * 2\n"
CYCLE_1 = "def price(qty):\n    if qty <= 0:\n        return 0\n    return qty * 2\n"
# cycle 2 adds a constant above, so cycle 1's lines move down two
CYCLE_2 = "LIMIT = 9\n\n" + CYCLE_1
TEST = "from price import price\n\n\ndef test_price():\n    assert price(2) == 4\n"


def _pod(tmp_path, survive):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    impl = tmp_path / "src" / "price.py"
    impl.write_text(CYCLE_1)
    test = tmp_path / "tests" / "test_price.py"
    test.write_text(TEST)
    orchestrator = MagicMock()
    orchestrator.run_mutants.side_effect = NotImplementedError
    runs = []

    def pulse(files):
        runs.append(files["price.py"])
        return PhaseResult(passed=any(marker in files["price.py"] for marker in survive()), output="")

    orchestrator.pulse.side_effect = pulse
    pod = PythonLanguagePod(MagicMock(), tmp_path, orchestrator, mutation_advice=True, mutation_limit=10)
    spec = PodSpec(feature_requirement="price", test_file=test, implementation_file=impl, cycle_number=1)
    pod._cycle_start_impl[(str(impl), 1)] = START
    return pod, spec, impl, runs


def test_a_finding_carries_its_line_text(tmp_path):
    pod, spec, _, _ = _pod(tmp_path, lambda: ["qty > 0"])

    pod.mutation_advice(spec)

    assert pod.mutation_findings == [
        {"path": "price.py", "line": 2, "description": "`<=` -> `>`", "text": "    if qty <= 0:"}]
    assert pod.mutation_seconds >= 0


def test_the_recheck_finds_moved_lines_and_keeps_only_the_still_alive(tmp_path):
    survive = ["qty > 0", "return None"]
    pod, spec, impl, runs = _pod(tmp_path, lambda: survive)
    pod.mutation_advice(spec)
    found = {(f["line"], f["description"]) for f in pod.mutation_findings}
    assert found == {(2, "`<=` -> `>`"), (3, "return value -> `None`")}

    # later: the code moves down two lines and a new test kills the `<=` mutant
    impl.write_text(CYCLE_2)
    survive[:] = ["return None"]
    runs.clear()
    recheck = pod.recheck_mutations()

    assert recheck["findings"] == [{"path": "price.py", "line": 5, "description": "return value -> `None`",
                                    "text": "        return 0"}]
    assert (recheck["killed"], recheck["gone"], recheck["errors"]) == (1, 0, 0)
    assert len(runs) == 2 and all("LIMIT = 9" in source for source in runs)


def test_a_rewritten_line_is_gone_and_not_run(tmp_path):
    pod, spec, impl, runs = _pod(tmp_path, lambda: ["qty > 0"])
    pod.mutation_advice(spec)
    impl.write_text("def price(qty):\n    return max(qty, 0) * 2\n")
    runs.clear()

    recheck = pod.recheck_mutations()

    assert recheck["findings"] == []
    assert recheck["gone"] == len(pod.mutation_findings)
    assert runs == []


def test_no_findings_means_no_recheck(tmp_path):
    pod, _, _, _ = _pod(tmp_path, lambda: [])
    assert pod.recheck_mutations() is None


def test_the_report_prints_the_recheck_and_keeps_both_lists(capsys):
    pod = MagicMock()
    pod.mutation_seconds = 12.34
    cycle = [{"path": "m.py", "line": 3, "description": "`<` -> `>=`", "text": "if a < b:"},
             {"path": "m.py", "line": 7, "description": "`0` -> `1`", "text": "x = 0"}]
    alive = [{"path": "m.py", "line": 9, "description": "`0` -> `1`", "text": "x = 0"}]
    pod.recheck_mutations.return_value = {"findings": alive, "killed": 1, "gone": 0, "errors": 0,
                                          "seconds": 4.5}
    events = MagicMock()

    _report_mutations(pod, cycle, events)

    out = capsys.readouterr().out
    assert "2 survivor(s) during the build; 1 still unchecked by the final tests" in out
    assert "m.py:9: `0` -> `1` survived" in out and "m.py:3" not in out
    data = events.emit.call_args.kwargs["data"]
    assert (data["findings"], data["cycle_findings"]) == (alive, cycle)
    assert (data["cycle_seconds"], data["recheck_seconds"], data["passed"]) == (12.3, 4.5, False)


def test_a_failing_recheck_falls_back_to_the_cycle_list(capsys):
    pod = MagicMock()
    pod.mutation_seconds = 1.0
    pod.recheck_mutations.side_effect = RuntimeError("sandbox gone")
    cycle = [{"path": "m.py", "line": 3, "description": "`<` -> `>=`", "text": "if a < b:"}]

    _report_mutations(pod, cycle, MagicMock())

    assert "Mutation advice: 1 line(s) no test checks" in capsys.readouterr().out
