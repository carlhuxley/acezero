# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.utils.patcher import (
    PatchError,
    SearchReplaceBlock,
    apply_patch,
    apply_search_replace_blocks,
    outline,
)


def test_scoped_decorated_class_deletion_accepts_exact_and_fuzzy_decorator_searches():
    text = (
        "from dataclasses import dataclass\n"
        "\n"
        "\n"
        "@dataclass\n"
        "class D:\n"
        "    x: int\n"
        "\n"
        "\n"
        "def keep():\n"
        "    return 1\n"
    )
    expected = (
        "from dataclasses import dataclass\n"
        "\n"
        "\n"
        "\n"
        "\n"
        "def keep():\n"
        "    return 1\n"
    )

    for search in (
        "@dataclass\nclass D:\n    x: int\n",
        "@dataclas\nclass D:\n    x: int\n",
    ):
        assert apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search=search, replace="", scope="D")],
        ) == expected


def test_scoped_patch_can_remove_one_decorated_function_without_changing_another():
    text = (
        "import functools\n"
        "\n"
        "\n"
        "@functools.cache\n"
        "def f():\n"
        "    return 1\n"
        "\n"
        "\n"
        "@functools.cache\n"
        "def g():\n"
        "    return 2\n"
    )
    patch = (
        "### IN: g\n"
        "<<<<<<< SEARCH\n"
        "@functools.cache\n"
        "def g():\n"
        "=======\n"
        "def g():\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(text, patch)

    assert result.success
    assert result.code == text.replace("@functools.cache\ndef g():", "def g():")
    assert "@functools.cache\ndef f():" in result.code


def test_outline_starts_decorated_functions_at_their_first_decorator():
    assert outline(
        "import functools\n\n\n"
        "@functools.cache\n"
        "def f():\n"
        "    return 1\n\n\n"
        "@functools.cache\n"
        "def g():\n"
        "    return 2\n"
    ) == "def f  (lines 4-6)\ndef g  (lines 9-11)\n"
    assert outline("def h():\n    pass\n") == "def h  (lines 1-2)\n"


def test_ambiguous_decorator_matches_report_enclosing_functions():
    text = (
        "import functools\n"
        "\n"
        "\n"
        "@functools.cache\n"
        "def f():\n"
        "    return 1\n"
        "\n"
        "\n"
        "@functools.cache\n"
        "def g():\n"
        "    return 2\n"
    )

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="@functools.cache\n", replace="")],
        )

    message = str(exc_info.value)
    assert "  line 4, in f\n  line 9, in g\n" in message
    assert "at module level" not in message


def test_duplicate_decorated_scope_reports_each_definition_start_line():
    text = "@a\n@b\ndef f():\n    pass\n\n\n@a\ndef f():\n    pass\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="    pass", replace="    return", scope="f")],
        )

    assert str(exc_info.value) == (
        "block 1/1: f names 2 definitions, at lines 1, 7 -- it must name exactly one"
    )
