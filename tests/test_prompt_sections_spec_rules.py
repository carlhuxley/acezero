# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.prompt_sections import SECTION_HEADERS, prompt_sections


def test_spec_rules_prompt_section_and_header_position():
    prompt = (
        "Write the minimal implementation to make the failing tests pass.\n"
        "Feature: kinds\n\n"
        "Spec rules this scenario must meet (from the spec's header; the test gives one example of each, and the code must meet the rule, not just the example):\n"
        "[R6] Titles name a kind in the singular or plural.\n\n"
        "Playbook guidance:\n"
        "- Keep it small.\n"
    )

    assert [section["name"] for section in prompt_sections(prompt)] == [
        "Task",
        "Spec rules",
        "Playbook guidance",
    ]

    spec_rules_header = (
        "Spec rules this scenario must meet",
        "Spec rules",
    )
    playbook_header = ("Playbook guidance:", "Playbook guidance")
    spec_rules_index = SECTION_HEADERS.index(spec_rules_header)
    assert SECTION_HEADERS[spec_rules_index + 1] == playbook_header
