# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/rule_probes.feature, glue: the config key, the pod's sandbox run
and the end-of-build step, which is advice only."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.cli import main
from acezero.cli.config import ProjectConfig

_FEATURE = "# [R1] Totals are rounded to cents.\n\nFeature: Totals\n\n  @rule-R1\n  Scenario: x\n    Then total(\"1.005\") is \"1.01\"\n"
_FENCE = "`" * 3
_REPLY = f"{_FENCE}python\nfrom total import total\n\ndef test_r1_cents():\n    assert total('2.675') == '2.68'\n{_FENCE}\n"


@pytest.mark.parametrize(("text", "expected"), [("playbook_id: x\n", ""), ("rule_probes: claude-cli/opus\n", "claude-cli/opus")])
def test_the_config_key_names_the_model_and_is_off_by_default(tmp_path, text, expected):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(text)

    assert ProjectConfig.load(tmp_path).rule_probes == expected


def test_the_pod_runs_the_probes_beside_the_module_without_the_builds_tests(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    impl = tmp_path / "src" / "total.py"
    impl.write_text("def total(x):\n    return x\n")
    (tmp_path / "src" / "money.py").write_text("CENT = 0.01\n")
    test_file = tmp_path / "tests" / "test_total.py"
    test_file.write_text("def test_built(): pass\n")
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output="out", error="err")
    pod = PythonLanguagePod(MagicMock(), tmp_path, orchestrator)

    output = pod.run_rule_probes(
        PodSpec(feature_requirement="", test_file=test_file, implementation_file=impl, cycle_number=0), "probes"
    )

    assert orchestrator.pulse.call_args.args[0] == {
        "money.py": "CENT = 0.01\n", "total.py": "def total(x):\n    return x\n", "test_ace_rule_probes.py": "probes",
    }
    assert output == "out\nerr"


def _build(tmp_path, monkeypatch, *, reply=_REPLY, output=""):
    (tmp_path / "features").mkdir()
    feature = tmp_path / "features" / "total.feature"
    feature.write_text(_FEATURE)
    impl, test_file = tmp_path / "total.py", tmp_path / "test_total.py"
    impl.write_text("def total(x):\n    return x\n")
    test_file.write_text("import pytest\nfrom total import total\n\n\ndef test_x():\n    pass\n")
    client = MagicMock()
    client.generate.return_value = {"content": reply}
    monkeypatch.setattr("acezero.cli.factory.llm_client_from_ref", lambda ref: client)
    pod = MagicMock()
    pod.run_rule_probes.return_value = output
    handle = SimpleNamespace(file_paths_for=lambda path: (test_file, impl), runner=SimpleNamespace(_pod=pod))
    config = SimpleNamespace(rule_probes="claude-cli/opus", project_root=tmp_path)
    events = MagicMock()
    main._report_rule_probes(config, handle, feature, events)
    return client, pod, events


def test_a_failing_probe_is_printed_saved_and_kept_as_a_finish_step(tmp_path, monkeypatch, capsys):
    output = (
        "test_ace_rule_probes.py::test_r1_cents FAILED [100%]\n"
        "FAILED test_ace_rule_probes.py::test_r1_cents - AssertionError: assert '2.67' == '2.68'\n"
    )
    client, pod, events = _build(tmp_path, monkeypatch, output=output)

    prompt = client.generate.call_args.args[0]
    assert "[R1] Totals are rounded to cents." in prompt
    assert "'1.005'\n'1.01'" in prompt
    assert "```python\nimport pytest\nfrom total import total\n```" in prompt
    assert pod.run_rule_probes.call_args.args[1].startswith("from total import total")
    assert capsys.readouterr().out == (
        "  Rule probes (advice, claude-cli/opus): 1 of 1 rule(s) may not hold\n"
        "    rule R1 may not hold: test_r1_cents failed: AssertionError: assert '2.67' == '2.68'\n"
    )
    assert (tmp_path / ".ace" / "runs" / "total.probes.py").read_text().startswith("from total import total")
    step = events.emit.call_args.kwargs["data"]
    assert (step["step"], step["passed"], step["probes"]) == ("rule probes", False, ".ace/runs/total.probes.py")


def test_a_reply_with_no_probes_runs_nothing_and_names_the_unchecked_rules(tmp_path, monkeypatch, capsys):
    _, pod, events = _build(tmp_path, monkeypatch, reply="Sorry.")

    pod.run_rule_probes.assert_not_called()
    assert capsys.readouterr().out == "  Rule probes (advice, claude-cli/opus): 0 of 1 rule(s) may not hold; no probe for R1\n"
    step = events.emit.call_args.kwargs["data"]
    assert (step["passed"], step["unchecked"]) == (False, ["R1"])


def test_a_failure_in_the_check_is_logged_and_never_raised(tmp_path, monkeypatch, capsys):
    def broken(ref):
        raise RuntimeError("no such model")

    monkeypatch.setattr("acezero.cli.factory.llm_client_from_ref", broken)
    handle = SimpleNamespace(file_paths_for=lambda path: (tmp_path / "t.py", tmp_path / "m.py"))
    (tmp_path / "t.py").write_text("import m\n")
    (tmp_path / "m.py").write_text("X = 1\n")
    feature = tmp_path / "f.feature"
    feature.write_text(_FEATURE)
    events = MagicMock()

    main._report_rule_probes(SimpleNamespace(rule_probes="x/y", project_root=tmp_path), handle, feature, events)

    events.emit.assert_not_called()
    assert capsys.readouterr().out == ""
