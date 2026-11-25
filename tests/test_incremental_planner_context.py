# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""IncrementalPlanner codebase context: RepoMap plus targeted full source.

The planner used to paste every tests/test_*.py and src/*.py into every
prompt (~414k tokens on this repo). It now gets full source only for the
files this build changes -- the target test and implementation files and
the --edit files -- and a RepoMap (skeletons only) of the modules the
.feature names, what all of those import, and related sibling tests.
"""
from pathlib import Path

from acezero.agents.incremental_planner import IncrementalPlanner


class _CapturingLLM:
    provider = "test"
    model = "test"

    def __init__(self):
        self.prompts = []

    def generate(self, prompt, **_kwargs):
        self.prompts.append(prompt)
        return {"content": "COMPLETE"}


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _project(tmp_path):
    src, tests = tmp_path / "src", tmp_path / "tests"
    _write(src, "__init__.py", "")
    _write(src, "dep.py", 'def helper(x: int) -> int:\n    """Doubles x."""\n    secret_dep_body = x * 2\n    return secret_dep_body\n')
    _write(src, "named.py", "def named_api():\n    named_body_marker = 1\n    return named_body_marker\n")
    _write(src, "edited.py", "def edited_api():\n    edited_body_marker = 1\n    return edited_body_marker\n")
    _write(src, "unrelated.py", "def far_away():\n    unrelated_body_marker = 1\n")
    impl = _write(src, "target.py", "from src.dep import helper\n\n\ndef target():\n    target_body_marker = helper(1)\n    return target_body_marker\n")
    test = _write(tests, "test_target.py", "def test_target():\n    target_test_marker = 1\n")
    _write(tests, "test_sibling.py", "def test_sibling():\n    sibling_test_marker = 1\n")
    return src, tests, impl, test


_FEATURE = "# from src.named import named_api\nFeature: Target\n  Scenario: works\n    Given x\n"


def _plan_scenario(tmp_path, **planner_kwargs):
    src, tests, impl, test = _project(tmp_path)
    llm = _CapturingLLM()
    planner = IncrementalPlanner(llm, tests, src, **planner_kwargs)
    planner.next_increment_for_scenario(
        requirement="Target", cycle_number=1,
        scenario={"name": "works", "steps": ["Given x"]},
        gherkin_context=_FEATURE, test_file=test, impl_file=impl,
    )
    return llm.prompts[0], src


def test_target_test_and_impl_files_are_given_in_full(tmp_path):
    prompt, _ = _plan_scenario(tmp_path)
    assert "target_body_marker = helper(1)" in prompt
    assert "target_test_marker = 1" in prompt


def test_sibling_test_files_are_not_dumped(tmp_path):
    prompt, _ = _plan_scenario(tmp_path)
    assert "sibling_test_marker" not in prompt


def test_target_dependencies_arrive_as_a_map_without_bodies(tmp_path):
    prompt, _ = _plan_scenario(tmp_path)
    assert "def helper(x: int) -> int:" in prompt
    assert '"""Doubles x."""' in prompt
    assert "secret_dep_body" not in prompt


def test_unrelated_modules_are_left_out(tmp_path):
    prompt, _ = _plan_scenario(tmp_path)
    assert "far_away" not in prompt


def test_modules_the_feature_names_are_mapped_not_dumped(tmp_path):
    prompt, _ = _plan_scenario(tmp_path)
    assert "def named_api():" in prompt
    assert "named_body_marker" not in prompt


def test_sibling_tests_are_mapped_as_skeletons(tmp_path):
    src, tests, impl, test = _project(tmp_path)
    _write(tests, "test_dep.py", "from src.dep import helper\n\n\ndef test_helper_doubles():\n    dep_test_marker = 1\n")
    llm = _CapturingLLM()
    IncrementalPlanner(llm, tests, src).next_increment_for_scenario(
        requirement="Target", cycle_number=1,
        scenario={"name": "works", "steps": ["Given x"]},
        gherkin_context=_FEATURE, test_file=test, impl_file=impl,
    )
    assert "def test_helper_doubles():" in llm.prompts[0]
    assert "dep_test_marker" not in llm.prompts[0]


def test_edit_files_are_given_in_full(tmp_path):
    prompt, _ = _plan_scenario(tmp_path, focus_files=[tmp_path / "src" / "edited.py"])
    assert "edited_body_marker = 1" in prompt


def test_planner_mode_maps_without_dumping_the_test_directory(tmp_path):
    src, tests, _, _ = _project(tmp_path)
    llm = _CapturingLLM()
    IncrementalPlanner(llm, tests, src).next_increment("Target", 1, gherkin_context=_FEATURE)
    prompt = llm.prompts[0]
    assert "sibling_test_marker" not in prompt
    assert "target_test_marker" not in prompt
    assert "def named_api():" in prompt
    assert "named_body_marker" not in prompt


def test_this_repos_planner_prompt_is_small():
    """Regression for the ~414k-token spike: tests/ was pasted whole."""
    root = Path(__file__).resolve().parent.parent
    llm = _CapturingLLM()
    planner = IncrementalPlanner(llm, root / "tests", root / "src")
    planner.next_increment_for_scenario(
        requirement="x", cycle_number=1, scenario={"name": "s", "steps": ["Given x"]},
        gherkin_context="Feature: x\n",
        test_file=root / "tests" / "test_polyglot_feature_exact_skip.py",
        impl_file=root / "src" / "agents" / "polyglot_tdd_runner.py",
    )
    assert len(llm.prompts[0]) < 80_000
