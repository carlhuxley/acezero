# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.utils.patcher import (
    PatchError,
    SearchReplaceBlock,
    apply_search_replace_blocks,
    outline,
)


def test_scoped_class_deletion_consumes_trailing_blank_lines_and_preserves_outline():
    text = "import x\n\n\nclass C:\n    a = 1\n    b = 2\n\n\ndef f():\n    pass\n"

    assert apply_search_replace_blocks(
        text,
        [
            SearchReplaceBlock(
                search="class C:\n    a = 1\n    b = 2\n\n\n",
                replace="",
                scope="C",
            )
        ],
    ) == "import x\n\n\ndef f():\n    pass\n"
    assert outline(text) == "class C  (lines 4-6)\ndef f  (lines 9-10)\n"


def test_scoped_def_replacement_consumes_trailing_whitespace_at_eof():
    text = "def f():\n    return 1\n\n  \n"

    assert apply_search_replace_blocks(
        text,
        [
            SearchReplaceBlock(
                search="def f():\n    return 1\n\n  \n",
                replace="def f():\n    return 2\n",
                scope="f",
            )
        ],
    ) == "def f():\n    return 2\n"


def test_scoped_fuzzy_class_deletion_consumes_trailing_blank_lines():
    text = "import x\n\n\nclass C:\n    a = 1\n    b = 2\n\n\ndef f():\n    pass\n"

    assert apply_search_replace_blocks(
        text,
        [
            SearchReplaceBlock(
                search="class C:\n    a = 1\n    b = 3\n\n\n",
                replace="",
                scope="C",
            )
        ],
    ) == "import x\n\n\ndef f():\n    pass\n"


def test_scoped_search_running_into_next_definition_is_reported_as_crossing_scope():
    text = "import x\n\n\nclass C:\n    a = 1\n    b = 2\n\n\ndef f():\n    pass\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [
                SearchReplaceBlock(
                    search="    b = 2\n\n\ndef f():\n",
                    replace="",
                    scope="C",
                )
            ],
        )

    message = str(exc_info.value)
    assert message.splitlines()[0].startswith(
        "block 1/1: SEARCH text not found in C, even fuzzily"
    )
    assert (
        "It starts in C but runs on past it and the blank lines after it:\n"
        "  line 6, in C\n"
    ) in message
    assert "It does occur outside C" not in message
