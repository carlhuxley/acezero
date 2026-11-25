# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.patcher import parse_search_replace_blocks


def test_all_marker_after_blank_line_applies_only_to_the_next_block():
    patch_text = (
        "### ALL\n"
        "\n"
        "<<<<<<< SEARCH\n"
        "first old\n"
        "=======\n"
        "first new\n"
        ">>>>>>> REPLACE\n"
        "<<<<<<< SEARCH\n"
        "second old\n"
        "=======\n"
        "second new\n"
        ">>>>>>> REPLACE\n"
    )

    blocks = parse_search_replace_blocks(patch_text)

    assert len(blocks) == 2
    assert blocks[0].all_matches is True
    assert blocks[0].scope is None
    assert blocks[1].all_matches is False


def test_all_matches_replaces_both_runner_methods_but_not_module_level_result():
    from acezero.utils.patcher import apply_search_replace_blocks

    runner = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n\n\n"
        "result = go()\n"
    )
    patch_text = (
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "        result = go()\n"
        "=======\n"
        "        result = stop()\n"
        ">>>>>>> REPLACE\n"
    )

    patched = apply_search_replace_blocks(
        runner, parse_search_replace_blocks(patch_text)
    )

    assert "    def run_a(self):\n        result = stop()\n" in patched
    assert "    def run_b(self):\n        result = stop()\n" in patched
    assert patched.endswith("\n\n\nresult = go()\n")


def test_all_matches_replaces_a_single_runner_method_definition():
    from acezero.utils.patcher import apply_search_replace_blocks

    runner = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n\n\n"
        "result = go()\n"
    )
    patch_text = (
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "    def run_a(self):\n"
        "=======\n"
        "    def run_first(self):\n"
        ">>>>>>> REPLACE\n"
    )

    patched = apply_search_replace_blocks(
        runner, parse_search_replace_blocks(patch_text)
    )

    assert "    def run_first(self):\n" in patched
    assert "    def run_a(self):\n" not in patched


def test_multi_file_all_matches_replaces_both_runner_methods_and_preserves_other_file():
    from acezero.utils.patcher import apply_multi_file_patch

    files = {
        "a.py": (
            "class Runner:\n"
            "    def run_a(self):\n"
            "        result = go()\n"
            "        return result\n\n"
            "    def run_b(self):\n"
            "        result = go()\n"
            "        return result\n\n\n"
            "result = go()\n"
        ),
        "b.py": "X = 1\n",
    }
    patch_text = (
        "### FILE: a.py\n"
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "        result = go()\n"
        "=======\n"
        "        result = stop()\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success
    assert result.patched is not None
    assert "    def run_a(self):\n        result = stop()\n" in result.patched["a.py"]
    assert "    def run_b(self):\n        result = stop()\n" in result.patched["a.py"]
    assert result.patched["b.py"] == "X = 1\n"


def test_unmarked_scoped_and_unique_blocks_keep_their_existing_targets():
    from acezero.utils.patcher import (
        SearchReplaceBlock,
        apply_search_replace_blocks,
    )

    runner = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n\n\n"
        "result = go()\n"
    )

    scoped_result = apply_search_replace_blocks(
        runner,
        [
            SearchReplaceBlock(
                search="        result = go()\n",
                replace="        result = stop()\n",
                scope="Runner.run_b",
            )
        ],
    )

    assert "    def run_a(self):\n        result = go()\n" in scoped_result
    assert "    def run_b(self):\n        result = stop()\n" in scoped_result
    assert scoped_result.endswith("\n\n\nresult = go()\n")

    unique_result = apply_search_replace_blocks(
        runner,
        [
            SearchReplaceBlock(
                search="    def run_a(self):\n",
                replace="    def run_first(self):\n",
            )
        ],
    )

    assert "    def run_first(self):\n" in unique_result
    assert "    def run_a(self):\n" not in unique_result
    assert "    def run_b(self):\n        result = go()\n" in unique_result


def test_all_matches_missing_exact_search_raises_with_verbatim_search_text():
    import pytest

    from acezero.utils.patcher import (
        PatchError,
        SearchReplaceBlock,
        apply_search_replace_blocks,
    )

    runner = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n\n\n"
        "result = go()\n"
    )
    search = "        result = go( )\n"
    block = SearchReplaceBlock(search=search, replace="", all_matches=True)

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(runner, [block])

    assert str(exc_info.value) == (
        "block 1/1: SEARCH text after '### ALL' not found exactly "
        "('### ALL' never matches fuzzily). Copy the SEARCH text verbatim "
        "from the current file. SEARCH was:\n"
        "        result = go( )\n"
    )


def test_parsed_all_block_no_exact_match_reports_search_without_trailing_newline():
    import pytest

    from acezero.utils.patcher import (
        PatchError,
        apply_search_replace_blocks,
    )

    runner = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n\n\n"
        "result = go()\n"
    )
    patch_text = (
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "        result = go( )\n"
        "=======\n"
        "        result = stop()\n"
        ">>>>>>> REPLACE\n"
    )

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            runner, parse_search_replace_blocks(patch_text)
        )

    assert str(exc_info.value) == (
        "block 1/1: SEARCH text after '### ALL' not found exactly "
        "('### ALL' never matches fuzzily). Copy the SEARCH text verbatim "
        "from the current file. SEARCH was:\n"
        "        result = go( )"
    )


def test_unmarked_runner_ambiguity_message_includes_all_matches_hint():
    import pytest

    from acezero.utils.patcher import (
        PatchError,
        SearchReplaceBlock,
        apply_search_replace_blocks,
    )

    runner = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        result = go()\n"
        "        return result\n\n"
        "    def run_b(self):\n"
        "        result = go()\n"
        "        return result\n\n\n"
        "result = go()\n"
    )
    block = SearchReplaceBlock(search="        result = go()\n", replace="")

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(runner, [block])

    assert str(exc_info.value) == (
        "block 1/1: SEARCH text matches 2 locations in the file (ambiguous) "
        "-- narrow it with more surrounding context so it matches exactly once:\n"
        "  line 3, in Runner.run_a\n"
        "  line 7, in Runner.run_b\n"
        "Include a line that only the intended location has, such as its enclosing def line.\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n"
        "Or, if every match should change the same way, put '### ALL' on the line before <<<<<<< SEARCH instead.\n"
        "        result = go()\n"
    )
