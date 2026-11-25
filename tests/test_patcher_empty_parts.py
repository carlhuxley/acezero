# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.patcher import apply_multi_file_patch, apply_patch, parse_search_replace_blocks


def test_deletion_block_followed_by_edit_parses_as_two_exact_blocks():
    patch_text = (
        "<<<<<<< SEARCH\n"
        "OLD = 1\n"
        "=======\n"
        ">>>>>>> REPLACE\n"
        "\n"
        "<<<<<<< SEARCH\n"
        "x = load()\n"
        "=======\n"
        "x = fetch()\n"
        ">>>>>>> REPLACE"
    )

    blocks = parse_search_replace_blocks(patch_text)

    assert len(blocks) == 2
    assert (blocks[0].search, blocks[0].replace) == ("OLD = 1", "")
    assert (blocks[1].search, blocks[1].replace) == ("x = load()", "x = fetch()")


def test_empty_replacement_deletes_code_before_applying_following_edit():
    original = "import os\nOLD = 1\n\nx = load()\n"
    patch_text = (
        "<<<<<<< SEARCH\n"
        "OLD = 1\n"
        "\n"
        "=======\n"
        ">>>>>>> REPLACE\n"
        "\n"
        "<<<<<<< SEARCH\n"
        "x = load()\n"
        "=======\n"
        "x = fetch()\n"
        ">>>>>>> REPLACE"
    )

    result = apply_patch(original, patch_text)

    assert result.success is True
    assert result.code == "import os\n\nx = fetch()\n"
    assert result.blocks_applied == 2


def test_single_deletion_block_removes_function_and_preserves_trailing_newlines():
    original = "def keep():\n    return 1\n\n\ndef drop():\n    return 2\n"
    patch_text = (
        "<<<<<<< SEARCH\n"
        "def drop():\n"
        "    return 2\n"
        "\n"
        "=======\n"
        ">>>>>>> REPLACE"
    )

    result = apply_patch(original, patch_text)

    assert result.success is True
    assert result.code == "def keep():\n    return 1\n\n\n"


def test_empty_search_block_followed_by_edit_parses_as_two_exact_blocks():
    patch_text = (
        "<<<<<<< SEARCH\n"
        "=======\n"
        "NEW = 2\n"
        ">>>>>>> REPLACE\n"
        "\n"
        "<<<<<<< SEARCH\n"
        "x = load()\n"
        "=======\n"
        "x = fetch()\n"
        ">>>>>>> REPLACE"
    )

    blocks = parse_search_replace_blocks(patch_text)

    assert len(blocks) == 2
    assert (blocks[0].search, blocks[0].replace) == ("", "NEW = 2")
    assert (blocks[1].search, blocks[1].replace) == ("x = load()", "x = fetch()")


def test_multi_file_deletion_and_edit_apply_together():
    files = {"a.py": "A = 1\nB = 2\n", "b.py": "C = 3\n"}
    patch_text = (
        "### FILE: a.py\n"
        "<<<<<<< SEARCH\n"
        "B = 2\n"
        "\n"
        "=======\n"
        ">>>>>>> REPLACE\n"
        "### FILE: b.py\n"
        "<<<<<<< SEARCH\n"
        "C = 3\n"
        "=======\n"
        "C = 4\n"
        ">>>>>>> REPLACE"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is True
    assert result.patched == {"a.py": "A = 1\n", "b.py": "C = 4\n"}


def test_ordinary_blocks_preserve_scope_all_matches_and_incomplete_patch_error():
    patch_text = (
        "### IN: run\n"
        "<<<<<<< SEARCH\n"
        "    result = go()\n"
        "=======\n"
        "    result = stop()\n"
        ">>>>>>> REPLACE\n"
        "\n"
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "a = 1\n"
        "b = 2\n"
        "=======\n"
        "a = 3\n"
        ">>>>>>> REPLACE"
    )

    blocks = parse_search_replace_blocks(patch_text)

    assert len(blocks) == 2
    assert (blocks[0].search, blocks[0].replace, blocks[0].scope, blocks[0].all_matches) == (
        "    result = go()",
        "    result = stop()",
        "run",
        False,
    )
    assert (blocks[1].search, blocks[1].replace, blocks[1].scope, blocks[1].all_matches) == (
        "a = 1\nb = 2",
        "a = 3",
        None,
        True,
    )

    result = apply_patch("x = 1\n", "<<<<<<< SEARCH\nx = 1\n>>>>>>> REPLACE")

    assert result.success is False
    assert result.error == "no SEARCH/REPLACE blocks found in the response"


def test_markers_inside_search_and_replace_lines_remain_text():
    patch_text = (
        "<<<<<<< SEARCH\n"
        "title = 1  # =======\n"
        "a = 1\n"
        "=======\n"
        'b = "done >>>>>>> REPLACE later"\n'
        ">>>>>>> REPLACE"
    )

    blocks = parse_search_replace_blocks(patch_text)

    assert len(blocks) == 1
    assert blocks[0].search == "title = 1  # =======\na = 1"
    assert blocks[0].replace == 'b = "done >>>>>>> REPLACE later"'
