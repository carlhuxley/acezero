# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.contracts.project_architect import ProjectArchitect


class RecordingLLM:
    def __init__(self):
        self.prompt = None

    def generate(self, prompt, system_prompt=None):
        self.prompt = prompt
        return {
            "content": '{"modules": [{"name": "m", "description": "d", "depends_on": []}]}'
        }


def test_module_most_relevant_to_spec_is_mapped_first(tmp_path):
    src_root = tmp_path / "src"
    src_root.mkdir(parents=True, exist_ok=True)
    (src_root / "aaa_billing.py").write_text('"""Invoices and payments."""\n')
    (src_root / "zzz_auth.py").write_text(
        '"""Login and password handling."""\n'
    )

    def embed(text):
        return [1.0, 0.0] if "password" in text.lower() else [0.0, 1.0]

    llm = RecordingLLM()
    architect = ProjectArchitect(llm, project_root=tmp_path, embed=embed)
    architect.plan("Add password reset")

    auth_position = llm.prompt.index("# src/zzz_auth.py")
    billing_position = llm.prompt.index("# src/aaa_billing.py")
    assert auth_position < billing_position


def test_embedding_failure_falls_back_to_path_order(tmp_path):
    src_root = tmp_path / "src"
    src_root.mkdir(parents=True, exist_ok=True)
    (src_root / "aaa_billing.py").write_text("")
    (src_root / "zzz_auth.py").write_text("")

    def failing_embed(text):
        raise RuntimeError("embedding unavailable")

    llm = RecordingLLM()
    architect = ProjectArchitect(llm, project_root=tmp_path, embed=failing_embed)
    result = architect.plan("Add password reset")

    assert result.success is True
    assert llm.prompt.index("# src/aaa_billing.py") < llm.prompt.index(
        "# src/zzz_auth.py"
    )
