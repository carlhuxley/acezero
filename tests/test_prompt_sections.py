# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import importlib.util
import sysconfig
from pathlib import Path

from acezero.agents.prompt_sections import SECTION_HEADERS, prompt_sections


def test_header_registry_and_lint_and_current_code_section_sizes():
    assert len(SECTION_HEADERS) == 17
    assert all(len(pair) == 2 for pair in SECTION_HEADERS)
    assert SECTION_HEADERS[0] == ("Existing module (", "Existing module")
    assert SECTION_HEADERS[-1] == ("COGNITIVE TRACE", "Cognitive trace")
    assert prompt_sections(
        "Lint findings (ruff) in the module; fix each one:\n- line 1: F401\n"
    ) == [{"name": "Lint findings", "chars": 65}]
    assert prompt_sections("  Current code:\nx = 1\n") == [
        {"name": "Current code", "chars": 22}
    ]


def test_fenced_headers_and_unclosed_code_block_section_boundaries():
    prompt = (
        "Write tests.\n"
        "Current code:\n"
        "```python\n"
        "# Test failure output: none\n"
        "Output ONLY = 1\n"
        "```\n"
        "COGNITIVE TRACE (required): begin"
    )
    sections = prompt_sections(prompt)
    assert [section["name"] for section in sections] == [
        "Task",
        "Current code",
        "Cognitive trace",
    ]
    assert sum(section["chars"] for section in sections) == len(prompt)

    assert prompt_sections("Current code:\n```python\nTest file to satisfy:\n") == [
        {"name": "Current code", "chars": len("Current code:\n```python\nTest file to satisfy:\n")}
    ]


def test_whitespace_only_preamble_is_a_nonempty_task_section():
    prompt = " \nCurrent code:\nx = 1\n"

    sections = prompt_sections(prompt)

    assert [section["name"] for section in sections] == ["Task", "Current code"]
    assert sections[0]["chars"] == len(" \n")
    assert sum(section["chars"] for section in sections) == len(prompt)


def test_prompt_sections_module_has_only_the_declared_standard_library_api():
    module_path = (
        Path(__file__).resolve().parents[1]
        / "acezero"
        / "agents"
        / "prompt_sections.py"
    )
    tree = ast.parse(module_path.read_text())

    stdlib_root = Path(sysconfig.get_path("stdlib")).resolve()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            imported_modules = [node.module] if node.module else []
        else:
            continue

        for module_name in imported_modules:
            assert module_name.split(".", 1)[0] != "acezero"
            spec = importlib.util.find_spec(module_name.split(".", 1)[0])
            assert spec is not None
            assert spec.origin in {"built-in", "frozen"} or (
                spec.origin is not None
                and Path(spec.origin).resolve().is_relative_to(stdlib_root)
                and "site-packages" not in Path(spec.origin).parts
                and "dist-packages" not in Path(spec.origin).parts
            )

    public_names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                public_names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name) and not name.id.startswith("_"):
                        public_names.add(name.id)

    assert public_names == {"SECTION_HEADERS", "prompt_sections"}

    function = next(
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "prompt_sections"
    )
    assert (
        [arg.arg for arg in function.args.posonlyargs + function.args.args]
        == ["prompt"]
    )
    assert isinstance(function.args.args[0].annotation, ast.Name)
    assert function.args.args[0].annotation.id == "str"
    assert function.args.defaults == []
    assert function.args.vararg is None
    assert function.args.kwarg is None
    assert function.args.kwonlyargs == []


def test_patch_prompt_sections_have_exact_names_sizes_and_dict_keys():
    prompt = (
        "Modify the EXISTING module below.\nFeature: add\n\n"
        "Existing module (add.py):\n```python\ndef add(a, b):\n    return 0\n```\n\n"
        "Test file to satisfy:\n```python\ndef test_add():\n    assert add(1, 2) == 3\n```\n\n"
        "Test failure output:\nE assert 0 == 3\n\n"
        "Playbook guidance:\n- [b-1] Keep it simple\n\n"
        "Output ONLY one or more SEARCH/REPLACE blocks\nRules:\n- copy it"
    )

    sections = prompt_sections(prompt)

    assert [section["name"] for section in sections] == [
        "Task",
        "Existing module",
        "Test file",
        "Test failure output",
        "Playbook guidance",
        "Output format",
    ]
    assert sections[0]["chars"] == len(
        "Modify the EXISTING module below.\nFeature: add\n\n"
    )
    assert sum(section["chars"] for section in sections) == len(prompt)
    assert all(set(section) == {"name", "chars"} for section in sections)
