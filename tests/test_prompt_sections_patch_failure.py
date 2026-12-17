# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.prompt_sections import SECTION_HEADERS, prompt_sections


def test_patch_failure_prompt_has_its_own_section():
    prompt = (
        "Modify the EXISTING module below.\n"
        "Feature: add\n\n"
        "Test file to satisfy:\n"
        "```python\n"
        "def test_add():\n"
        "    assert add(1, 2) == 3\n"
        "```\n\n"
        "Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing was changed and no test ran):\n"
        "PATCH_APPLY_FAILED: block 1/1: SEARCH text not found\n\n"
        "Output ONLY one or more SEARCH/REPLACE blocks\n"
    )

    assert [section["name"] for section in prompt_sections(prompt)] == [
        "Task",
        "Test file",
        "Patch failure output",
        "Output format",
    ]
    assert (
        "Patch failure output",
        "Patch failure output",
    ) in SECTION_HEADERS
    assert SECTION_HEADERS[
        SECTION_HEADERS.index(("Test failure output:", "Test failure output")) + 1
    ] == ("Patch failure output", "Patch failure output")
