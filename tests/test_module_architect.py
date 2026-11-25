# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import json

from acezero.contracts.module_architect import CodebaseContext, ModuleArchitect


def test_default_package_guidance_prompts_without_allowed_packages():
    class PromptRecordingLLM:
        def __init__(self):
            self.prompts = []

        def generate(self, *args, **kwargs):
            prompt = args[0] if args else kwargs["prompt"]
            self.prompts.append(prompt)
            return {
                "content": json.dumps(
                    {
                        "module": {
                            "id": "sample",
                            "name": "sample",
                            "description": "",
                            "shared_state": "",
                            "functions": [],
                            "integration_tests": [],
                            "complexity": 1,
                        }
                    }
                )
            }

    llm = PromptRecordingLLM()
    architect = ModuleArchitect(llm)

    without_context = architect.generate_module_contract("Build a module.")
    with_context = architect.generate_module_contract(
        "Build a module.", context=CodebaseContext()
    )

    assert without_context.success
    assert with_context.success
    assert len(llm.prompts) == 2
    assert "Use only the Python standard library (json, pathlib, collections, ...)." in llm.prompts[0]
    assert "3. Use ONLY the Python standard library otherwise -- there is NO database and" in llm.prompts[1]
    assert all("third-party packages" not in prompt for prompt in llm.prompts)


def test_allowed_packages_are_named_in_both_architect_prompts():
    class PromptRecordingLLM:
        def __init__(self):
            self.prompts = []

        def generate(self, *args, **kwargs):
            prompt = args[0] if args else kwargs["prompt"]
            self.prompts.append(prompt)
            return {
                "content": json.dumps(
                    {
                        "module": {
                            "id": "sample",
                            "name": "sample",
                            "description": "",
                            "shared_state": "",
                            "functions": [],
                            "integration_tests": [],
                            "complexity": 1,
                        }
                    }
                )
            }

    llm = PromptRecordingLLM()
    architect = ModuleArchitect(llm, allowed_packages=("yaml", "dateutil", "yaml"))

    without_context = architect.generate_module_contract("Build a module.")
    with_context = architect.generate_module_contract(
        "Build a module.", context=CodebaseContext()
    )

    assert without_context.success
    assert with_context.success
    assert len(llm.prompts) == 2
    assert (
        "Use only the Python standard library (json, pathlib, collections, ...) "
        "and these third-party packages: dateutil, yaml."
    ) in llm.prompts[0]
    assert (
        "3. Use ONLY the Python standard library and these third-party packages "
        "otherwise: dateutil, yaml -- there is NO database and NO framework"
    ) in llm.prompts[1]


def test_allowed_package_yaml_reply_without_json_is_rejected():
    class YamlReplyLLM:
        def generate(self, *args, **kwargs):
            return {"content": "id: sample\nname: sample\nfunctions: []\n"}

    result = ModuleArchitect(
        YamlReplyLLM(), allowed_packages=("yaml",)
    ).generate_module_contract("Build a module.")

    assert not result.success
    assert result.error == "No JSON found in response"


def test_yaml_integration_setup_import_rejected_without_allowed_packages():
    from acezero.contracts.module_architect import (
        IntegrationTest,
        ModuleContract,
        check_contract_consistency,
    )

    contract = ModuleContract(
        id="sample",
        name="sample",
        description="",
        shared_state="",
        functions=[],
        integration_tests=[
            IntegrationTest(
                name="test_yaml",
                setup="import yaml",
                steps=[],
                assertion="True",
            )
        ],
        complexity=1,
    )

    assert check_contract_consistency(contract) == [
        "test_yaml: imports 'yaml', which is not this module, an already-built dependency, or the stdlib"
    ]


def test_allowed_package_import_forms_only_reject_unallowed_root():
    from acezero.contracts.module_architect import (
        IntegrationTest,
        ModuleContract,
        check_contract_consistency,
    )

    contract = ModuleContract(
        id="sample",
        name="sample",
        description="",
        shared_state="",
        functions=[],
        integration_tests=[
            IntegrationTest(
                name="test_yaml_imports",
                setup="import yaml\nimport yaml.constructor\nfrom yaml import safe_load",
                steps=[],
                assertion="True",
            ),
            IntegrationTest(
                name="test_imports",
                setup="import requests",
                steps=[],
                assertion="True",
            ),
        ],
        complexity=1,
    )

    assert check_contract_consistency(
        contract, allowed_packages=("yaml",)
    ) == [
        "test_imports: imports 'requests', which is not this module, an already-built dependency, or the stdlib"
    ]


def test_allowed_yaml_contract_with_function_assertion_succeeds_without_reasking():
    contract_json = json.dumps(
        {
            "module": {
                "id": "yaml_reader",
                "name": "YAML reader",
                "description": "Reads YAML text.",
                "shared_state": "",
                "functions": [
                    {
                        "name": "parse_yaml",
                        "signature": "def parse_yaml(text: str) -> dict:",
                        "docstring": "Parse YAML text into a dictionary.",
                    }
                ],
                "integration_tests": [
                    {
                        "name": "test_parse_yaml",
                        "setup": "import yaml",
                        "steps": [],
                        "assertion": "parse_yaml('key: value') == {'key': 'value'}",
                    }
                ],
                "complexity": 1,
            }
        }
    )

    class StubLLM:
        def __init__(self):
            self.calls = 0

        def generate(self, *args, **kwargs):
            self.calls += 1
            return {"content": contract_json}

    llm = StubLLM()
    result = ModuleArchitect(llm, allowed_packages=("yaml",)).generate_module_contract(
        "Build a YAML reader."
    )

    assert result.success
    assert llm.calls == 1
