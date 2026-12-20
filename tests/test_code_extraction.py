# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Regression tests for acezero.utils.code_extraction.extract_code.

The non-```python fence-tag case is a real bug reproduced live in the ACE
benchmark: a model emitted ```code ... ``` instead of ```python ... ```,
and the old fallback (`response[start:end]` right after the opening ```)
kept "code" as the first line of extracted source, producing
`NameError: name 'code' is not defined` at import time (seen in a
benchmark run's conc_async_lock_counter and conc_cancel_on_failure tasks).

The first fix for that (regex-based, requiring a literal "\n" right after
the language tag) was itself a regression: a CRLF-terminated fence
("```python\r\n...") doesn't match "```python\n", so extraction fell
through to a cruder fallback and left the original closing ``` embedded
as a literal line of "code" further down the file -- a SyntaxError
partway through, not at line 1 (seen in a
benchmark run's conc_cancel_on_failure, conc_timeout and sec_list_directory
tasks). The current
implementation is substring-based (like the original), not regex-anchored
on a specific newline byte sequence, specifically to avoid repeating that
mistake.
"""
from acezero.utils.code_extraction import extract_code


class TestExtractCode:
    def test_python_tagged_fence(self):
        content = "```python\ndef add(a, b):\n    return a + b\n```"
        assert extract_code(content) == "def add(a, b):\n    return a + b"

    def test_non_python_language_tag_does_not_leak_into_code(self):
        content = "```code\nasync def race_all_or_cancel():\n    pass\n```"
        result = extract_code(content)
        assert result == "async def race_all_or_cancel():\n    pass"
        assert "code\n" not in result

    def test_bare_fence_no_language_tag(self):
        content = "```\ndef add(a, b):\n    return a + b\n```"
        assert extract_code(content) == "def add(a, b):\n    return a + b"

    def test_unclosed_fence(self):
        content = "```python\ndef add(a, b):\n    return a + b\n"
        assert extract_code(content) == "def add(a, b):\n    return a + b"

    def test_no_fence_preamble_is_stripped(self):
        content = "Let me implement this:\n\ndef add(a, b):\n    return a + b\n"
        result = extract_code(content)
        assert result.startswith("def add")
        assert "Let me" not in result

    def test_no_fence_no_recognizable_code_falls_back_unchanged(self):
        content = "I cannot help with that request."
        assert extract_code(content) == content

    def test_crlf_terminated_fence_does_not_leak_closing_backticks(self):
        content = (
            "```python\r\n"
            "async def race_all_or_cancel(coros):\r\n"
            "    return coros\r\n"
            "```\r\n"
        )
        result = extract_code(content)
        assert "```" not in result
        assert result.startswith("async def race_all_or_cancel")

    def test_trailing_space_after_language_tag(self):
        content = "```python \ndef add(a, b):\n    return a + b\n```\n"
        assert extract_code(content) == "def add(a, b):\n    return a + b"

    def test_capitalized_language_tag_is_stripped(self):
        content = "```Python\ndef add(a, b):\n    return a + b\n```\n"
        result = extract_code(content)
        assert result == "def add(a, b):\n    return a + b"
        assert "Python" not in result

    def test_prefers_python_tagged_fence_over_earlier_untagged_one(self):
        content = (
            "Here's a draft:\n```\ndef foo():\n    pass\n```\n\n"
            "Actual answer:\n```python\ndef add(a, b):\n    return a + b\n```\n"
        )
        assert extract_code(content) == "def add(a, b):\n    return a + b"

    def test_trailing_prose_with_inline_backtick_is_excluded(self):
        content = (
            "```python\nasync def f():\n    return 1\n```\n"
            "\nUses `asyncio.wait` correctly.\n"
        )
        result = extract_code(content)
        assert result == "async def f():\n    return 1"


def test_an_unfenced_whole_module_keeps_its_docstring_and_constants():
    module = '"""Clamp values."""\nLIMIT = 10\n\n\ndef clamp(x):\n    return min(x, LIMIT)'

    assert extract_code(module + "\n") == module


def test_an_unfenced_reply_opening_with_prose_still_drops_the_prose():
    assert extract_code("Here is the code.\ndef f():\n    return 1\n") == "def f():\n    return 1"


def test_every_python_path_shares_one_extractor():
    from acezero.agents import simulation_pod, worker_agent

    assert worker_agent._extract_code is extract_code
    assert simulation_pod._extract_code is extract_code
