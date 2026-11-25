# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import sys

import pytest

import acezero.utils.patcher as patcher
from acezero.utils.patcher import PatchError, SearchReplaceBlock, apply_search_replace_blocks

# Python 3.11's parser raises RecursionError on a 3000-term expression that
# 3.12 parses; the patcher then takes its "file does not parse" path (covered
# for every version by test_text_too_deep_for_ast_reports_unscoped_lines_and_scoped_parse_error).
# ACE runs on 3.12 (venv and sandbox harness); CI checks the 3.11 minimum.
_needs_312_parser = pytest.mark.skipif(
    sys.version_info < (3, 12), reason="3.11's parser cannot build an AST this deep"
)


def test_ambiguous_matches_report_function_and_module_locations():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "\n"
        "result = go()\n"
    )

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="result = go()", replace="result = stop()")],
        )

    assert (
        "  line 3, in Runner.run_a\n"
        "  line 7, in Runner.run_b\n"
        "  line 11, at module level\n"
    ) in str(exc_info.value)


def test_ambiguous_matches_in_non_python_text_report_line_numbers_only():
    text = "# Title\n\nsame line\n\nsame line\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="same line", replace="other")],
        )

    message = str(exc_info.value)
    assert "  line 3\n  line 5\n" in message
    assert ", in " not in message
    assert "module level" not in message


def test_ambiguous_error_suggests_enclosing_def_line_and_ends_with_search_text():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "\n"
        "result = go()\n"
    )
    search = "    result = go()\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search=search, replace="x")],
        )

    message = str(exc_info.value)
    assert (
        "Include a line that only the intended location has, such as its enclosing def line.\n"
        in message
    )
    assert message.endswith(search)


def test_later_block_ambiguity_reports_function_name_after_earlier_rename():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "\n"
        "result = go()\n"
    )

    blocks = [
        SearchReplaceBlock(
            search="    def run_b(self):\n",
            replace="    def run_c(self):\n",
        ),
        SearchReplaceBlock(
            search="    result = go()\n",
            replace="    result = stop()\n",
        ),
    ]

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(text, blocks)

    message = str(exc_info.value)
    assert message.startswith("block 2/2:")
    assert "  line 7, in Runner.run_c\n" in message

_RUNNER = (
    "class Runner:\n"
    "    def run_a(self):\n"
    "        result = go()\n"
    "        return result\n"
    "\n"
    "    def run_b(self):\n"
    "        result = go()\n"
    "        return result\n"
    "\n"
    "\n"
    "result = go()\n"
)


def test_ambiguous_error_message_is_laid_out_exactly_as_specified():
    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(_RUNNER, [SearchReplaceBlock(search="    result = go()\n", replace="x")])

    assert str(exc_info.value) == (
        "block 1/1: SEARCH text matches 2 locations in the file (ambiguous) -- narrow it "
        "with more surrounding context so it matches exactly once:\n"
        "  line 3, in Runner.run_a\n"
        "  line 7, in Runner.run_b\n"
        "Include a line that only the intended location has, such as its enclosing def line.\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before "
        "<<<<<<< SEARCH to search only inside that def or class.\n"
        "Or, if every match should change the same way, put '### ALL' on the line "
        "before <<<<<<< SEARCH instead.\n"
        "    result = go()\n"
    )


def test_nested_functions_give_the_full_dotted_chain():
    text = "def outer():\n    def inner():\n        x = 1\n    x = 1\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(text, [SearchReplaceBlock(search="x = 1", replace="x = 2")])

    assert "  line 3, in outer.inner\n  line 4, in outer\n" in str(exc_info.value)


def test_a_unique_match_still_applies():
    search = "    def run_a(self):\n        result = go()\n"
    replace = "    def run_a(self):\n        result = stop()\n"

    result = apply_search_replace_blocks(_RUNNER, [SearchReplaceBlock(search=search, replace=replace)])

    assert result.count("result = stop()") == 1


def test_multi_file_patch_error_carries_the_locations():
    from acezero.utils.patcher import apply_multi_file_patch

    patch = "### FILE: runner.py\n<<<<<<< SEARCH\n    result = go()\n=======\n    x = 1\n>>>>>>> REPLACE"
    result = apply_multi_file_patch({"runner.py": _RUNNER}, patch)

    assert not result.success
    assert "line 3, in Runner.run_a" in result.error
    assert "line 7, in Runner.run_b" in result.error


def test_scoped_patch_edits_only_the_named_runner_method():
    from acezero.utils.patcher import apply_patch

    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "\n"
        "result = go()\n"
    )
    patch = (
        "### IN: Runner.run_b\n"
        "<<<<<<< SEARCH\n"
        "        result = go()\n"
        "=======\n"
        "        result = stop()\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(text, patch)

    assert result.success
    assert result.code is not None
    assert "    def run_a(self):\n        result = go()\n" in result.code
    assert "    def run_b(self):\n        result = stop()\n" in result.code
    assert result.code.endswith("\nresult = go()\n")


def test_in_directive_scopes_only_the_next_search_replace_block():
    from acezero.utils.patcher import parse_search_replace_blocks

    assert parse_search_replace_blocks(
        "### IN: Runner.run_a\n\n"
        "<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n"
        "<<<<<<< SEARCH\nc\n=======\nd\n>>>>>>> REPLACE\n"
    ) == [
        SearchReplaceBlock(search="a", replace="b", scope="Runner.run_a"),
        SearchReplaceBlock(search="c", replace="d", scope=None),
    ]


def test_scoped_ambiguous_search_lists_only_matches_in_the_named_class():
    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            _RUNNER,
            [
                SearchReplaceBlock(
                    search="        result = go()\n",
                    replace="x",
                    scope="Runner",
                )
            ],
        )

    message = str(exc_info.value)
    assert message.splitlines()[0] == (
        "block 1/1: SEARCH text matches 2 locations in Runner (ambiguous) -- "
        "narrow it with more surrounding context so it matches exactly once:"
    )
    assert "  line 3, in Runner.run_a\n  line 7, in Runner.run_b\n" in message
    assert "at module level" not in message


def test_scoped_fuzzy_match_stays_inside_named_method():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n"
        "\n"
        "\n"
        "result = go()\n"
    )

    result = apply_search_replace_blocks(
        text,
        [
            SearchReplaceBlock(
                search="        result = goo()",
                replace="        result = stop()",
                scope="Runner.run_b",
            )
        ],
    )

    assert "    def run_a(self):\n        result = go()\n" in result
    assert "    def run_b(self):\n        result = stop()\n" in result


def test_scoped_search_not_found_reports_match_in_other_function():
    text = "def f():\n    return 1\n\n\ndef g():\n    raise ValueError('bad')\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [
                SearchReplaceBlock(
                    search="    raise ValueError('bad')",
                    replace="x",
                    scope="f",
                )
            ],
        )

    message = str(exc_info.value)
    assert "not found in f" in message
    assert "It does occur outside f:\n  line 6, in g\n" in message


def test_unknown_scoped_block_lists_available_runner_definitions():
    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            _RUNNER,
            [
                SearchReplaceBlock(
                    search="        result = go()\n",
                    replace="x",
                    scope="Runner.run_c",
                )
            ],
        )

    assert str(exc_info.value) == (
        "block 1/1: no def or class Runner.run_c in the file. It has:\n"
        "class Runner  (lines 1-8)\n"
        "  def run_a  (lines 2-4)\n"
        "  def run_b  (lines 6-8)\n"
    )


def test_duplicate_scoped_definitions_are_rejected_with_their_line_numbers():
    text = "def f():\n    return 1\n\n\ndef f():\n    return 2\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="    return 2", replace="    return 3", scope="f")],
        )

    assert str(exc_info.value) == (
        "block 1/1: f names 2 definitions, at lines 1, 5 -- it must name exactly one"
    )


def test_scoped_block_on_non_python_text_reports_parse_error():
    text = "# Title\n\nsame line\n"

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="same line", replace="other", scope="f")],
        )

    assert str(exc_info.value) == (
        "block 1/1: cannot find f: the file does not parse as Python"
    )


def test_outline_matches_background_runner_with_exact_line_ranges():
    text = _RUNNER

    assert hasattr(patcher, "outline")
    assert patcher.outline(text) == (
        "class Runner  (lines 1-8)\n"
        "  def run_a  (lines 2-4)\n"
        "  def run_b  (lines 6-8)\n"
    )


def test_outline_shows_async_defs_and_nested_functions():
    assert patcher.outline("async def a():\n    def b():\n        pass\n") == (
        "async def a  (lines 1-3)\n"
        "  def b  (lines 2-3)\n"
    )


def test_outline_returns_empty_string_for_non_python_text():
    assert patcher.outline("# Title\n\nsame line\n") == ""


def test_multi_file_scoped_patch_edits_only_runner_run_b():
    from acezero.utils.patcher import apply_multi_file_patch

    files = {"a.py": _RUNNER, "b.py": "X = 1\n"}
    patch = (
        "### FILE: a.py\n"
        "### IN: Runner.run_b\n"
        "<<<<<<< SEARCH\n"
        "        result = go()\n"
        "=======\n"
        "        result = stop()\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch)

    assert result.success
    assert result.patched is not None
    assert "    def run_b(self):\n        result = stop()\n" in result.patched["a.py"]
    assert "    def run_a(self):\n        result = go()\n" in result.patched["a.py"]
    assert result.patched["b.py"] == "X = 1\n"


def test_ambiguous_runner_searches_suggest_scope_and_end_with_search_text():
    guidance = (
        "Include a line that only the intended location has, such as its enclosing def line.\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before "
        "<<<<<<< SEARCH to search only inside that def or class.\n"
    )

    for search, scope, expected in (
        ("    result = go()\n", None, guidance),
        # Scoped: the second hint line changed (patcher_all_matches R7).
        ("        result = go()\n", "Runner", guidance.split("\n")[0] + "\n"),
    ):
        block = SearchReplaceBlock(search=search, replace="x", scope=scope)
        with pytest.raises(PatchError) as exc_info:
            apply_search_replace_blocks(_RUNNER, [block])

        message = str(exc_info.value)
        assert expected in message
        assert message.endswith(search)


def test_unscoped_fuzzy_match_preserves_the_following_line_break():
    text = "def f():\n    return 1\n    pass\n"

    result = apply_search_replace_blocks(
        text,
        [SearchReplaceBlock(search="    return 2", replace="    return 3")],
    )

    assert result == "def f():\n    return 3\n    pass\n"


def test_unscoped_fuzzy_match_preserves_a_crlf_line_break():
    text = "def f():\r\n    return 1\r\n    pass\r\n"

    result = apply_search_replace_blocks(
        text,
        [SearchReplaceBlock(search="    return 2", replace="    return 3")],
    )

    assert result == "def f():\r\n    return 3\r\n    pass\r\n"


def test_fuzzy_deletion_removes_lines_with_and_without_scope():
    text = "def f():\n    return 1\n    pass\n"
    block = SearchReplaceBlock(
        search="    retrn 1\n    pass",
        replace="",
        scope="f",
    )

    assert apply_search_replace_blocks(text, [block]) == "def f():\n"
    assert apply_search_replace_blocks(
        text,
        [SearchReplaceBlock(search=block.search, replace="")],
    ) == "def f():\n"


@_needs_312_parser
def test_deep_expression_ambiguous_search_raises_patch_error_not_recursion_error():
    text = (
        "def g():\n"
        "    x = 1\n"
        "    x = 1\n"
        "\ny = "
        + " + ".join(["1"] * 3000)
        + "\n"
    )

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="x = 1", replace="x = 2")],
        )

    assert "  line 2, in g\n  line 3, in g\n" in str(exc_info.value)


@_needs_312_parser
def test_scoped_block_handles_a_deep_expression_after_its_definition():
    text = "def g():\n    x = 1\n    x = 1\n\ny = " + " + ".join(["1"] * 3000) + "\n"

    result = apply_search_replace_blocks(
        text,
        [
            SearchReplaceBlock(
                search="    x = 1\n    x = 1\n",
                replace="    x = 2\n",
                scope="g",
            )
        ],
    )

    assert result.startswith("def g():\n    x = 2\n\ny = 1 + 1")


@_needs_312_parser
def test_outline_handles_a_deep_expression_after_its_definition():
    text = "def g():\n    x = 1\n    x = 1\n\ny = " + " + ".join(["1"] * 3000) + "\n"

    assert patcher.outline(text) == "def g  (lines 1-3)\n"


def test_outline_finds_definitions_inside_if_else_and_except_blocks():
    text = (
        "if X:\n"
        "    def a():\n"
        "        pass\n"
        "else:\n"
        "    class B:\n"
        "        pass\n"
        "try:\n"
        "    pass\n"
        "except E:\n"
        "    def c():\n"
        "        pass\n"
    )

    assert patcher.outline(text) == (
        "def a  (lines 2-3)\n"
        "class B  (lines 5-6)\n"
        "def c  (lines 10-11)\n"
    )


def test_text_too_deep_for_ast_reports_unscoped_lines_and_scoped_parse_error():
    import ast

    text = (
        "def g():\n"
        "    x = 1\n"
        "    x = 1\n"
        "\ny = "
        + " + ".join(["1"] * 200000)
        + "\n"
    )

    with pytest.raises(RecursionError):
        ast.parse(text)

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="x = 1", replace="x = 2")],
        )

    message = str(exc_info.value)
    assert "  line 2\n  line 3\n" in message
    assert ", in " not in message
    assert "module level" not in message

    with pytest.raises(PatchError) as scoped_exc_info:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search="x = 1", replace="x = 2", scope="g")],
        )

    assert str(scoped_exc_info.value) == (
        "block 1/1: cannot find g: the file does not parse as Python"
    )
