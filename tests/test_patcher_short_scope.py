# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_short_method_scope_selects_runner_run_b_without_matching_partial_name():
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
        "### IN: run_b\n"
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

    unmatched = apply_patch(text, patch.replace("### IN: run_b", "### IN: un_b"))
    assert not unmatched.success
    assert unmatched.error is not None
    assert "no def or class un_b in the file. It has:\nclass Runner  (lines 1-8)\n" in unmatched.error


def test_short_scope_errors_use_full_definition_name_for_missing_and_ambiguous_searches():
    import pytest

    from acezero.utils.patcher import (
        PatchError,
        SearchReplaceBlock,
        apply_search_replace_blocks,
    )

    background = (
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

    with pytest.raises(PatchError) as missing:
        apply_search_replace_blocks(
            background,
            [
                SearchReplaceBlock(
                    search="        raise ValueError('bad')\n",
                    replace="x",
                    scope="run_b",
                )
            ],
        )
    assert str(missing.value).startswith(
        "block 1/1: SEARCH text not found in Runner.run_b"
    )

    repeated = "class A:\n    def run(self):\n        x = 1\n        x = 1\n"
    with pytest.raises(PatchError) as ambiguous:
        apply_search_replace_blocks(
            repeated,
            [
                SearchReplaceBlock(
                    search="        x = 1\n",
                    replace="        x = 2\n",
                    scope="run",
                )
            ],
        )
    assert str(ambiguous.value).splitlines()[0] == (
        "block 1/1: SEARCH text matches 2 locations in A.run (ambiguous) "
        "-- narrow it with more surrounding context so it matches exactly once:"
    )


def test_shared_short_method_scope_requires_full_name_and_full_name_patch_succeeds():
    import pytest

    from acezero.utils.patcher import (
        PatchError,
        SearchReplaceBlock,
        apply_patch,
        apply_search_replace_blocks,
    )

    text = (
        "class A:\n"
        "    def run(self):\n"
        "        return 1\n"
        "\n"
        "\n"
        "class B:\n"
        "    def run(self):\n"
        "        return 1\n"
    )

    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            text,
            [
                SearchReplaceBlock(
                    search="        return 1\n",
                    replace="        return 2\n",
                    scope="run",
                )
            ],
        )
    assert str(exc_info.value) == (
        "block 1/1: run could mean 2 definitions: "
        "A.run (line 2), B.run (line 7) -- give the full name"
    )

    result = apply_patch(
        text,
        "### IN: B.run\n"
        "<<<<<<< SEARCH\n"
        "        return 1\n"
        "=======\n"
        "        return 2\n"
        ">>>>>>> REPLACE\n",
    )
    assert result.success
    assert result.code is not None
    assert result.code.endswith("    def run(self):\n        return 2\n")


def test_full_name_scope_wins_over_method_name_and_duplicate_full_names_are_refused():
    import pytest

    from acezero.utils.patcher import (
        PatchError,
        SearchReplaceBlock,
        apply_search_replace_blocks,
    )

    text = (
        "def run():\n"
        "    return 1\n"
        "\n"
        "\n"
        "class A:\n"
        "    def run(self):\n"
        "        return 1\n"
    )
    result = apply_search_replace_blocks(
        text,
        [
            SearchReplaceBlock(
                search="    return 1\n",
                replace="    return 2\n",
                scope="run",
            )
        ],
    )
    assert result.startswith("def run():\n    return 2\n")
    assert result.endswith("    def run(self):\n        return 1\n")

    duplicate = "def f():\n    return 1\n\n\ndef f():\n    return 2\n"
    with pytest.raises(PatchError) as exc_info:
        apply_search_replace_blocks(
            duplicate,
            [
                SearchReplaceBlock(
                    search="    return 2",
                    replace="    return 3",
                    scope="f",
                )
            ],
        )
    assert str(exc_info.value) == (
        "block 1/1: f names 2 definitions, at lines 1, 5 "
        "-- it must name exactly one"
    )
