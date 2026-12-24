# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/module_patching.feature: code that changes another module is
found, and GREEN and REFACTOR replies that do it are rejected."""

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import build_agent
from acezero.utils.module_patching import module_patches, new_module_patches
from tests.test_python_language_pod import make_pod

_PLAIN = "def f():\n    return 1\n"
_PATCHING = "import json\n\njson.dumps = str\n\n\ndef f():\n    return 2\n"


@pytest.mark.parametrize(("source", "expected"), [
    ("from src.pkg import parser as _parser\n_parser.parse = len\n", ["_parser.parse"]),
    ("import json\njson.dumps = str\n", ["json.dumps"]),
    ("import a.b.c\na.b.c.run = None\n", ["a.b.c.run"]),
    ("from src.pkg.parser import Parser\ndel Parser.parse\n", ["Parser.parse"]),
    ("import json\njson.count += 1\n", ["json.count"]),
    ("import json\nx, json.dumps = 1, str\n", ["json.dumps"]),
    ("import json\nsetattr(json, 'dumps', str)\n", ["json.dumps"]),
    ("import json\ndelattr(json, 'dumps')\n", ["json.dumps"]),
    ("import json\ndef f(name):\n    setattr(json, name, str)\n", ["json.*"]),
    ("import json\ndef f():\n    json.dumps = str\n", ["json.dumps"]),
    ("def f():\n    import json\n    json.dumps = str\n", ["json.dumps"]),
    ("def f():\n    from src.pkg import parser as p\n    p.parse = str\n", ["p.parse"]),
    ("import json\nfor json.x in [1]:\n    pass\n", ["json.x"]),
    ("import json\nwith a as json.x:\n    pass\n", ["json.x"]),
    ("import json\nclass A:\n    json.x = 1\n", ["json.x"]),
    ("import json\nimport math\nmath.pi = 3\njson.dumps = str\nmath.pi = 4\n", ["math.pi", "json.dumps"]),
])
def test_an_attribute_set_or_deleted_on_an_imported_name_is_found(source, expected):
    assert module_patches(source) == expected


@pytest.mark.parametrize(("source", "expected"), [
    ("def f():\n    import json\n\n\njson = make()\njson.dumps = str\n", []),
    ("def f():\n    import json\n\n\ndef g():\n    json.dumps = str\n", []),
    ("def f():\n    import json\n    def g():\n        json.dumps = str\n    return g\n", ["json.dumps"]),
    ("def f(json):\n    def g():\n        import json\n        json.dumps = str\n    return g\n", ["json.dumps"]),
    ("def f(json):\n    import json\n    json.dumps = str\n", ["json.dumps"]),
    ("class A:\n    import json\n    json.dumps = str\n", ["json.dumps"]),
    ("if x:\n    import json\njson.dumps = str\n", ["json.dumps"]),
])
def test_an_import_inside_a_function_counts_only_there(source, expected):
    assert module_patches(source) == expected


@pytest.mark.parametrize("source", [
    "import json\nx = json.dumps({})\n",
    "import streamlit as st\nst.session_state.stream = 1\n",
    "import os\nos.environ['A'] = '1'\n",
    "class A:\n    pass\n\n\nA.size = 1\n",
    "class A:\n    def __init__(self):\n        self.size = 1\n",
    "import json\njson.loads('{}').x = 1\n",
    "import json\nx.setattr(json, 'a', 1)\n",
])
def test_ordinary_code_is_not_reported(source):
    assert module_patches(source) == []


@pytest.mark.parametrize(("source", "expected"), [
    ("from app import config\ndef f(config):\n    config.debug = True\n", []),
    ("from app import config\nasync def f(*config):\n    config.debug = True\n", []),
    ("from app import config\ndef f():\n    config = make()\n    config.debug = True\n", []),
    ("from app import config\ndef f():\n    for config in []:\n        config.debug = True\n", []),
    ("from app import config\ndef f(config):\n    def g():\n        config.debug = True\n    return g\n", []),
    ("import json\nf = lambda json: setattr(json, 'x', 1)\n", []),
    ("import a.b\ndef f(a):\n    a.b.x = 1\n", []),
    ("from app import config\ndef f(config):\n    return config\n\n\ndef g():\n    config.debug = True\n", ["config.debug"]),
    ("from app import config\ndef f():\n    def g():\n        config = 1\n    config.debug = True\n", ["config.debug"]),
])
def test_a_functions_own_name_hides_the_import(source, expected):
    assert module_patches(source) == expected


@pytest.mark.parametrize(("baseline", "source", "expected"), [
    ("import json\njson.dumps = str\n", "import json\njson.dumps = repr\njson.loads = str\n", ["json.loads"]),
    ("def f(:\n", "import json\njson.dumps = str\n", ["json.dumps"]),
    ("import json\n", "import json\njson.dumps = (\n", []),
    ("", "x = 1\0", []),
])
def test_only_what_the_baseline_did_not_do_is_new(baseline, source, expected):
    assert new_module_patches(baseline, source) == expected


def _pod_and_spec(tmp_path, implementation, *, check=True, patch_mode=False):
    pod = make_pod(tmp_path, PhaseResult(passed=True, output="1 passed"))
    pod._module_patch_check = check
    pod._use_patch_mode = patch_mode
    spec = PodSpec(
        feature_requirement="f", test_file=tmp_path / "test_target.py",
        implementation_file=tmp_path / "target.py", cycle_number=1,
    )
    spec.test_file.write_text("def test_f():\n    assert True\n")
    spec.implementation_file.write_text(implementation)
    return pod, spec


def _gates(pod):
    return [gate for gate in pod.last_gates if gate["gate"] == "module patching"]


def _green_reply(pod, code):
    pod._worker.generate_implementation.side_effect = None
    pod._worker.generate_implementation.return_value = code


def test_green_that_changes_another_module_is_rejected_before_the_sandbox(tmp_path):
    pod, spec = _pod_and_spec(tmp_path, _PLAIN)
    _green_reply(pod, _PATCHING)

    result = pod.run_green(spec)

    assert not result.passed
    assert result.error == (
        "MODULE_PATCHED: this code changes another module: json.dumps. Change only this "
        "file's own code. If the test can't pass without this, the test is wrong."
    )
    pod._orchestrator.pulse.assert_not_called()
    assert spec.implementation_file.read_text() == _PLAIN
    assert pod.last_gates[-1] == {"gate": "module patching", "passed": False, "detail": result.error}


def test_green_that_leaves_other_modules_alone_goes_on_to_the_sandbox(tmp_path):
    pod, spec = _pod_and_spec(tmp_path, _PLAIN)
    _green_reply(pod, "import json\n\n\ndef f():\n    return json.dumps(2)\n")

    assert pod.run_green(spec).passed
    pod._orchestrator.pulse.assert_called_once()
    assert _gates(pod) == [{"gate": "module patching", "passed": True, "detail": ""}]


def test_multi_file_green_checks_the_extra_file_too(tmp_path):
    pod, spec = _pod_and_spec(tmp_path, _PLAIN, patch_mode=True)
    helper = tmp_path / "helper.py"
    helper.write_text("import json\n\n\ndef g():\n    return 1\n")
    spec.extra_target_files.append(helper)
    pod._worker.generate_multi_file_patch.return_value = (
        "### FILE: helper.py\n<<<<<<< SEARCH\n    return 1\n=======\n"
        "    json.dumps = str\n    return 1\n>>>>>>> REPLACE\n"
    )

    result = pod.run_green(spec)

    assert result.error.startswith("MODULE_PATCHED: this code changes another module: json.dumps.")
    pod._orchestrator.pulse.assert_not_called()
    assert "json.dumps" not in helper.read_text()


def test_a_refactor_that_starts_changing_another_module_is_dropped(tmp_path):
    pod, spec = _pod_and_spec(tmp_path, _PLAIN)
    pod._worker.generate_refactor.return_value = _PATCHING

    result = pod.run_refactor(spec)

    assert result.passed
    assert "REFACTOR skipped" in result.output
    assert _gates(pod) == [
        {"gate": "module patching", "passed": False, "detail": "changes another module: json.dumps"}
    ]
    pod._orchestrator.pulse.assert_not_called()
    assert spec.implementation_file.read_text() == _PLAIN


def test_with_the_check_off_nothing_is_recorded_or_rejected(tmp_path):
    pod, spec = _pod_and_spec(tmp_path, _PLAIN, check=False)
    _green_reply(pod, _PATCHING)

    assert pod.run_green(spec).passed
    assert _gates(pod) == []


@pytest.mark.parametrize(("text", "expected"), [("playbook_id: x\n", True), ("module_patch_check: false\n", False)])
def test_the_config_key_defaults_to_on_and_is_read(tmp_path, text, expected):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(text)

    assert ProjectConfig.load(tmp_path).module_patch_check is expected


@pytest.mark.parametrize("enabled", [False, True])
def test_build_agent_passes_the_key_to_the_pod(tmp_path, enabled):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    config = ProjectConfig(
        project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
        playbook_id="test-project", max_iterations=5, module_patch_check=enabled,
    )

    assert build_agent(config).runner._pod._module_patch_check is enabled
