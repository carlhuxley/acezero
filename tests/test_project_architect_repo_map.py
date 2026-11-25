# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.contracts.project_architect import ProjectArchitect


class RecordingLLM:
    def __init__(self):
        self.prompts = []

    def generate(self, prompt, system_prompt=None):
        self.prompts.append(prompt)
        return {
            "content": '{"modules": [{"name": "m", "description": "d", "depends_on": []}]}'
        }


def test_brownfield_plan_prompt_includes_auth_repository_map(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "auth.py").write_text(
        "class Authenticator:\n    pass\n",
        encoding="utf-8",
    )
    llm = RecordingLLM()
    architect = ProjectArchitect(llm, project_root=tmp_path)

    architect.plan("Add password reset")

    assert len(llm.prompts) == 1
    prompt = llm.prompts[0]
    assert all(
        fragment in prompt
        for fragment in (
            "Existing code in this repository (structure only, bodies elided):",
            "auth.py",
            "class Authenticator",
            "Add password reset",
        )
    )


def test_greenfield_plan_prompt_includes_spec_without_repository_map(tmp_path):
    llm = RecordingLLM()
    architect = ProjectArchitect(llm, project_root=tmp_path)

    result = architect.plan("Build a new CLI tool")

    assert result.success
    assert len(llm.prompts) == 1
    prompt = llm.prompts[0]
    assert "Build a new CLI tool" in prompt and "Existing code in this repository (structure only, bodies elided):" not in prompt
