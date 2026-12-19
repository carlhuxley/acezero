# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.worker_agent import _extract_code

MODULE = '"""Units."""\n\nCONVERTERS = {}\n\n\ndef register(function):\n    CONVERTERS[function.__name__] = function\n    return function\n'


def test_unfenced_bare_module_preserves_docstring_and_registry():
    assert _extract_code(MODULE) == MODULE.strip()


def test_unfenced_bare_module_starting_with_a_comment_keeps_it():
    assert _extract_code("# units.py\n" + MODULE) == ("# units.py\n" + MODULE).strip()


def test_unfenced_module_preserves_leading_main_guard():
    source = 'if __name__ == "__main__":\n    run()\n\n\ndef run():\n    pass\n'
    assert _extract_code(source) == source.strip()


def test_unfenced_prose_preamble_is_dropped_before_function():
    assert _extract_code(
        "Here is the module:\n\ndef register(function):\n    return function\n"
    ) == "def register(function):\n    return function"


def test_unfenced_one_word_preamble_is_dropped_before_import():
    assert _extract_code("Sure\n\nimport os\n\nX = os.sep\n") == "import os\n\nX = os.sep"


def test_fenced_reply_extracts_code_and_ignores_surrounding_prose():
    assert _extract_code("Here it is:\n```python\nX = 1\n```\nDone.") == "X = 1"
