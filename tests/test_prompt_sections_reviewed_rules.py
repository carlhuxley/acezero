# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.prompt_sections import SECTION_HEADERS, prompt_sections


def test_reviewed_test_rules_prompt_section_precedes_assertion_contract():
    prompt = (
        "Add exactly ONE new pytest test for: Process an order\n\n"
        "Reviewed test rules (a person approved each one; follow every one):\n"
        "- [ctx-2] Start every new test file with the two SPDX lines.\n\n"
        "Assertion contract rules:\n"
        "- Use tmp_path for files.\n"
        "Output only valid Python code."
    )

    assert [section["name"] for section in prompt_sections(prompt)] == [
        "Task",
        "Reviewed test rules",
        "Assertion contract rules",
    ]
    assertion_header = ("Assertion contract rules:", "Assertion contract rules")
    assert SECTION_HEADERS[SECTION_HEADERS.index(assertion_header) - 1] == (
        "Reviewed test rules",
        "Reviewed test rules",
    )
