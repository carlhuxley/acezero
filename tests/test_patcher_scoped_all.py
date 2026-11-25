# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.utils.patcher import (
    PatchError,
    SearchReplaceBlock,
    apply_multi_file_patch,
    apply_patch,
    apply_search_replace_blocks,
    parse_search_replace_blocks,
)


def test_scoped_all_markers_combine_only_when_both_precede_search():
    expected = [
        SearchReplaceBlock(
            search="a",
            replace="b",
            scope="run_a",
            all_matches=True,
        )
    ]

    assert parse_search_replace_blocks(
        "### IN: run_a\n### ALL\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n"
    ) == expected
    assert parse_search_replace_blocks(
        "### ALL\n\n### IN: run_a\n\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n"
    ) == expected
    assert parse_search_replace_blocks(
        "### ALL\nx = 1\n### IN: run_a\n<<<<<<< SEARCH\na\n=======\nb\n>>>>>>> REPLACE\n"
    ) == [
        SearchReplaceBlock(search="a", replace="b", scope="run_a", all_matches=False)
    ]


def test_scoped_all_replaces_every_match_only_within_the_named_method():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        x = 1\n"
        "        x = 1\n"
        "        return x\n"
        "\n"
        "    def run_b(self):\n"
        "        x = 1\n"
        "        return x\n"
    )
    expected = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        x = 2\n"
        "        x = 2\n"
        "        return x\n"
        "\n"
        "    def run_b(self):\n"
        "        x = 1\n"
        "        return x\n"
    )
    patch_text = (
        "### IN: run_a\n"
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "        x = 1\n"
        "=======\n"
        "        x = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(text, patch_text)
    assert result.success and result.code == expected

    reversed_markers = patch_text.replace(
        "### IN: run_a\n### ALL\n",
        "### ALL\n### IN: run_a\n",
    )
    reversed_result = apply_patch(text, reversed_markers)
    assert reversed_result.success and reversed_result.code == expected

    multi_result = apply_multi_file_patch(
        {"a.py": text},
        "### FILE: a.py\n" + patch_text,
    )
    assert multi_result.success and multi_result.patched["a.py"] == expected


def test_scoped_all_no_match_reports_scope_and_unknown_scope_errors():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        x = 1\n"
        "        x = 1\n"
        "        return x\n"
        "\n"
        "    def run_b(self):\n"
        "        x = 1\n"
        "        return x\n"
    )

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [
                SearchReplaceBlock(
                    search="        return 1\n",
                    replace="x",
                    scope="run_b",
                    all_matches=True,
                )
            ],
        )

    assert str(exc_info.value) == (
        "block 1/1: SEARCH text after '### ALL' not found exactly in "
        "Runner.run_b ('### ALL' never matches fuzzily). Copy the SEARCH "
        "text verbatim from the current file. SEARCH was:\n"
        "        return 1\n"
    )

    with pytest.raises(PatchError) as unknown_scope:
        apply_search_replace_blocks(
            text,
            [
                SearchReplaceBlock(
                    search="        return 1\n",
                    replace="x",
                    scope="run_c",
                    all_matches=True,
                )
            ],
        )

    assert "no def or class run_c in the file" in str(unknown_scope.value)


def test_scoped_and_unscoped_ambiguity_messages_offer_the_right_markers():
    text = (
        "class Runner:\n"
        "    def run_a(self):\n"
        "        x = 1\n"
        "        x = 1\n"
        "        return x\n"
        "\n"
        "    def run_b(self):\n"
        "        x = 1\n"
        "        return x\n"
    )
    search = "        x = 1\n"
    replace = "        x = 2\n"

    with pytest.raises(PatchError) as scoped_error:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search=search, replace=replace, scope="run_a")],
        )

    scoped_message = str(scoped_error.value)
    assert scoped_message.splitlines()[0] == (
        "block 1/1: SEARCH text matches 2 locations in Runner.run_a "
        "(ambiguous) -- narrow it with more surrounding context so it "
        "matches exactly once:"
    )
    assert (
        "Or, if every match in Runner.run_a should change the same way, add "
        "a '### ALL' line next to the '### IN' line.\n"
    ) in scoped_message
    assert "Or put '### IN: <name>'" not in scoped_message

    with pytest.raises(PatchError) as unscoped_error:
        apply_search_replace_blocks(
            text,
            [SearchReplaceBlock(search=search, replace=replace)],
        )

    unscoped_message = str(unscoped_error.value)
    assert (
        "Or put '### IN: <name>' (a name from the list above) on the line "
        "before <<<<<<< SEARCH to search only inside that def or class.\n"
    ) in unscoped_message
    assert (
        "Or, if every match should change the same way, put '### ALL' on "
        "the line before <<<<<<< SEARCH instead.\n"
    ) in unscoped_message
