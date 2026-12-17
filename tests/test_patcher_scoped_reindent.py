# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.patcher import apply_patch


def test_apply_patch_scoped_reindent_deeply_nested_method():
    original = (
        "class A:\n"
        "    def f(self):\n"
        "        return 0\n"
        "\n"
        "\n"
        "class B:\n"
        "    class Inner:\n"
        "        def f(self):\n"
        "            return 0\n"
    )
    patch = (
        "### IN: B.Inner.f\n"
        "<<<<<<< SEARCH\n"
        "def f(self):\n"
        "    return 0\n"
        "=======\n"
        "def f(self):\n"
        "    return 1\n"
        ">>>>>>> REPLACE\n"
    )
    expected = (
        "class A:\n"
        "    def f(self):\n"
        "        return 0\n"
        "\n"
        "\n"
        "class B:\n"
        "    class Inner:\n"
        "        def f(self):\n"
        "            return 1\n"
    )

    result = apply_patch(original, patch)

    assert result.success and result.code == expected


def test_apply_patch_scoped_reindent_targets_one_of_two_matching_methods():
    original = (
        "class A:\n"
        "    def f(self, x):\n"
        "        if x:\n"
        "            return 0\n"
        "\n"
        "    def g(self, x):\n"
        "        if x:\n"
        "            return 0\n"
    )
    patch = (
        "### IN: A.g\n"
        "<<<<<<< SEARCH\n"
        "if x:\n"
        "    return 0\n"
        "=======\n"
        "if x:\n"
        "    return 1\n"
        ">>>>>>> REPLACE\n"
    )
    expected = (
        "class A:\n"
        "    def f(self, x):\n"
        "        if x:\n"
        "            return 0\n"
        "\n"
        "    def g(self, x):\n"
        "        if x:\n"
        "            return 1\n"
    )

    result = apply_patch(original, patch)

    assert result.success and result.code == expected


def test_apply_patch_scoped_reindent_refuses_ambiguous_matches_with_locations():
    original = (
        "class A:\n"
        "    def f(self, x):\n"
        "        if x:\n"
        "            return 0\n"
        "\n"
        "    def g(self, x):\n"
        "        if x:\n"
        "            return 0\n"
    )
    patch = (
        "### IN: A\n"
        "<<<<<<< SEARCH\n"
        "if x:\n"
        "    return 0\n"
        "=======\n"
        "if x:\n"
        "    return 1\n"
        ">>>>>>> REPLACE\n"
    )
    expected_error = (
        "block 1/1: SEARCH text is not in A as written, but matches 2 locations in it once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:\n"
        "  line 3, in A.f, indented 8 spaces\n"
        "  line 7, in A.g, indented 8 spaces\n"
        "if x:\n"
        "    return 0"
    )

    result = apply_patch(original, patch)

    assert not result.success
    assert result.error == expected_error


def test_apply_patch_ambiguous_reindent_suggests_scoping_to_a_definition():
    original = (
        "class A:\n"
        "    def f(self):\n"
        "        return 0\n"
        "\n"
        "\n"
        "class B:\n"
        "    class Inner:\n"
        "        def f(self):\n"
        "            return 0\n"
    )
    patch = (
        "<<<<<<< SEARCH\n"
        "def f(self):\n"
        "    return 0\n"
        "=======\n"
        "x\n"
        ">>>>>>> REPLACE\n"
    )
    expected_error = (
        "block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:\n"
        "  line 2, in A.f, indented 4 spaces\n"
        "  line 8, in B.Inner.f, indented 8 spaces\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n"
        "def f(self):\n"
        "    return 0"
    )

    result = apply_patch(original, patch)

    assert not result.success
    assert result.error == expected_error


def test_apply_patch_ambiguous_reindent_at_module_level_does_not_suggest_scope():
    original = (
        "if A:\n"
        "    x = 1\n"
        "    y = 2\n"
        "if B:\n"
        "    x = 1\n"
        "    y = 2\n"
    )
    patch = (
        "<<<<<<< SEARCH\n"
        "x = 1\n"
        "y = 2\n"
        "=======\n"
        "x = 3\n"
        ">>>>>>> REPLACE\n"
    )
    expected_error = (
        "block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) -- copy it with the file's indentation and enough context to match once:\n"
        "  line 2, at module level, indented 4 spaces\n"
        "  line 5, at module level, indented 4 spaces\n"
        "x = 1\n"
        "y = 2"
    )

    result = apply_patch(original, patch)

    assert not result.success and result.error == expected_error


def test_apply_patch_scoped_exactly_indented_patch_changes_only_named_method():
    original = (
        "class A:\n"
        "    def f(self, x):\n"
        "        if x:\n"
        "            return 0\n"
        "\n"
        "    def g(self, x):\n"
        "        if x:\n"
        "            return 0\n"
    )
    patch = (
        "### IN: A.g\n"
        "<<<<<<< SEARCH\n"
        "        if x:\n"
        "            return 0\n"
        "=======\n"
        "        if x:\n"
        "            return 2\n"
        ">>>>>>> REPLACE\n"
    )
    expected = (
        "class A:\n"
        "    def f(self, x):\n"
        "        if x:\n"
        "            return 0\n"
        "\n"
        "    def g(self, x):\n"
        "        if x:\n"
        "            return 2\n"
    )

    result = apply_patch(original, patch)

    assert result.success and result.code == expected
