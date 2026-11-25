# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import json
from unittest.mock import MagicMock

from acezero.contracts.module_architect import CodebaseContext, ModuleArchitect


def test_existing_observation_source_is_preserved_in_architect_prompt():
    llm = MagicMock()
    llm.generate.return_value = {
        "content": json.dumps(
            {
                "id": "observation-1",
                "name": "observation",
                "description": "Observes a value.",
                "shared_state": "",
                "functions": [
                    {
                        "name": "observe",
                        "signature": "(x) -> int",
                        "docstring": "Return the observed value.",
                    }
                ],
                "integration_tests": [
                    {
                        "name": "observes_value",
                        "setup": "",
                        "steps": ["result = observe(1)"],
                        "assertion": "result == 1",
                    }
                ],
                "complexity": 1,
            }
        )
    }
    architect = ModuleArchitect(llm_client=llm, model_id="test")

    result = architect.generate_module_contract(
        "build the observation module",
        existing_code="def observe(x):\n    return x\n",
    )

    prompt = llm.generate.call_args[0][0]
    assert "## EXISTING MODULE — extend it, do not replace it" in prompt
    assert (
        "keep every public function and class it defines (names not starting with _), "
        "with the same names and"
    ) in prompt
    assert "```python\ndef observe(x):\n    return x\n\n```" in prompt
    assert result.success is True


def test_existing_observation_source_reaches_context_aware_prompt():
    llm = MagicMock()
    llm.generate.return_value = {
        "content": json.dumps(
            {
                "id": "observation-1",
                "name": "observation",
                "description": "Observes a value.",
                "shared_state": "",
                "functions": [
                    {
                        "name": "observe",
                        "signature": "(x) -> int",
                        "docstring": "Return the observed value.",
                    }
                ],
                "integration_tests": [
                    {
                        "name": "observes_value",
                        "setup": "",
                        "steps": ["result = observe(1)"],
                        "assertion": "result == 1",
                    }
                ],
                "complexity": 1,
            }
        )
    }
    architect = ModuleArchitect(llm_client=llm, model_id="test")

    architect.generate_module_contract(
        "build the observation module",
        context=CodebaseContext(existing_functions=[]),
        existing_code="def observe(x):\n    return x\n",
    )

    prompt = llm.generate.call_args[0][0]
    assert "## EXISTING MODULE — extend it, do not replace it" in prompt
    assert "def observe(x):\n    return x\n" in prompt
    assert "Add what the REQUIREMENT needs." in prompt


def test_empty_and_none_existing_observation_source_leave_plain_prompt_unchanged():
    llm = MagicMock()
    llm.generate.return_value = {
        "content": json.dumps(
            {
                "id": "observation-1",
                "name": "observation",
                "description": "Observes a value.",
                "shared_state": "",
                "functions": [
                    {
                        "name": "observe",
                        "signature": "(x) -> int",
                        "docstring": "Return the observed value.",
                    }
                ],
                "integration_tests": [
                    {
                        "name": "observes_value",
                        "setup": "",
                        "steps": ["result = observe(1)"],
                        "assertion": "result == 1",
                    }
                ],
                "complexity": 1,
            }
        )
    }
    architect = ModuleArchitect(llm_client=llm, model_id="test")

    architect.generate_module_contract("build the observation module")
    architect.generate_module_contract(
        "build the observation module",
        existing_code="",
    )
    architect.generate_module_contract(
        "build the observation module",
        existing_code=None,
    )

    prompts = [call.args[0] for call in llm.generate.call_args_list]
    assert len(prompts) == 3
    assert all("EXISTING MODULE" not in prompt for prompt in prompts)
    assert prompts[0] == prompts[1] == prompts[2]


def test_existing_observation_source_with_format_braces_survives_prompt_formatting():
    llm = MagicMock()
    llm.generate.return_value = {
        "content": json.dumps(
            {
                "id": "observation-1",
                "name": "observation",
                "description": "Observes a value.",
                "shared_state": "",
                "functions": [
                    {
                        "name": "observe",
                        "signature": "(x) -> int",
                        "docstring": "Return the observed value.",
                    }
                ],
                "integration_tests": [
                    {
                        "name": "observes_value",
                        "setup": "",
                        "steps": ["result = observe(1)"],
                        "assertion": "result == 1",
                    }
                ],
                "complexity": 1,
            }
        )
    }
    architect = ModuleArchitect(llm_client=llm, model_id="test")
    source = "TEMPLATE = '{name}: {{x}}'\nCOUNTS: dict[str, int] = {}\n"

    result = architect.generate_module_contract(
        "build the observation module",
        existing_code=source,
    )

    prompt = llm.generate.call_args[0][0]
    assert result.success is True
    assert source in prompt


def test_the_whole_existing_module_block_is_in_the_prompt():
    # Added in review: GREEN's first version dropped the opening sentence and
    # the command-line clause, which the substring checks above missed.
    from unittest.mock import MagicMock

    from acezero.contracts.module_architect import ModuleArchitect

    llm = MagicMock()
    llm.generate.return_value = {"content": (
        '{"module": {"id": "m", "name": "observation", "description": "d", "complexity": 2,'
        '"shared_state": "", "functions": [{"name": "observe", "signature": "(x) -> int",'
        '"docstring": "d"}], "integration_tests": []}}'
    )}
    ModuleArchitect(llm_client=llm, model_id="test").generate_module_contract(
        "build the observation module", existing_code="def observe(x):\n    return x\n",
    )
    assert (
        "## EXISTING MODULE — extend it, do not replace it\n\n"
        "This module already exists; its current source is below. Your `functions` list "
        "must keep every public function and class it defines (names not starting with _), "
        "with the same names and signatures, and the generated code must keep its "
        "command-line options and output formats, unless the REQUIREMENT changes them. "
        "Add what the REQUIREMENT needs.\n\n"
        "```python\ndef observe(x):\n    return x\n\n```\n"
    ) in llm.generate.call_args[0][0]
