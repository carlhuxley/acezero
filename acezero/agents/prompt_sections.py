# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Split a worker prompt into named, sized sections, so
ace watch can show what each model call was given and how big each part
was. The headers are the ones WorkerAgent's prompt builders write today
(features/prompt_sections.feature)."""

SECTION_HEADERS = (
    ("Existing module (", "Existing module"),
    ("Existing file (", "Existing file"),
    ("Outline of ", "Outline"),
    ("Module context (AST signatures):", "Module context"),
    ("Existing tests (already in the file):", "Existing tests"),
    ("Current code:", "Current code"),
    ("Acceptance criteria", "Acceptance criteria"),
    ("Already-built sibling modules", "Sibling modules"),
    ("Test file to satisfy:", "Test file"),
    ("Test failure output:", "Test failure output"),
    ("Patch failure output", "Patch failure output"),
    ("Lint findings (ruff)", "Lint findings"),
    ("Spec rules this scenario must meet", "Spec rules"),
    ("Playbook guidance:", "Playbook guidance"),
    ("Reviewed test rules", "Reviewed test rules"),
    ("Assertion contract rules:", "Assertion contract rules"),
    ("Your previous test was rejected", "Previous test rejected"),
    ("Output ONLY", "Output format"),
    ("COGNITIVE TRACE", "Cognitive trace"),
)


def prompt_sections(prompt: str) -> list[dict[str, object]]:
    """The prompt's sections in order, as {"name", "chars"} dicts whose
    chars sum to len(prompt): text before the first header is "Task", each
    header line (outside ``` blocks) starts a section that runs to the next
    one."""
    section_starts = []
    line_start = 0
    inside_code_fence = False

    for line in prompt.splitlines(keepends=True):
        stripped_line = line.lstrip(" ")
        if stripped_line.startswith("```"):
            inside_code_fence = not inside_code_fence
        elif not inside_code_fence:
            for prefix, section_name in SECTION_HEADERS:
                if stripped_line.startswith(prefix):
                    section_starts.append((line_start, section_name))
                    break
        line_start += len(line)

    if not prompt:
        return []

    sections = []
    if not section_starts or section_starts[0][0] > 0:
        task_end = section_starts[0][0] if section_starts else len(prompt)
        sections.append({"name": "Task", "chars": task_end})

    for index, (start, section_name) in enumerate(section_starts):
        next_start = (
            section_starts[index + 1][0]
            if index + 1 < len(section_starts)
            else len(prompt)
        )
        sections.append({"name": section_name, "chars": next_start - start})
    return sections

