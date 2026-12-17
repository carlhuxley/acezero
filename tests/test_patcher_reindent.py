# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for features/patcher_reindent.feature (issue #25)."""

from acezero.utils.patcher import apply_patch


def _block(search: str, replace: str) -> str:
    """One SEARCH/REPLACE block, as tests/test_patcher.py builds them."""
    return f"<<<<<<< SEARCH\n{search}\n=======\n{replace}\n>>>>>>> REPLACE"


def test_apply_patch_reindents_cart_method_and_added_method():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = (
        "<<<<<<< SEARCH\n"
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.quantity for item in self.items)\n"
        "=======\n"
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.quantity for item in self.items)\n"
        "\n"
        "def total(self) -> int:\n"
        "    return self.subtotal()\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    assert result.success is True
    assert result.code == (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
        "\n"
        "    def total(self) -> int:\n"
        "        return self.subtotal()\n"
    )


def test_apply_patch_reindent_preserves_blank_replacement_lines():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = (
        "<<<<<<< SEARCH\n"
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.quantity for item in self.items)\n"
        "=======\n"
        "def subtotal(self) -> int:\n"
        "\n"
        "    return 0\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    assert result.success is True
    assert result.code == (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "\n"
        "        return 0\n"
    )


def test_apply_patch_reindents_tab_indented_method():
    original = "class C:\n\tdef f(self):\n\t\treturn 0\n"
    patch = (
        "<<<<<<< SEARCH\n"
        "def f(self):\n"
        "\treturn 0\n"
        "=======\n"
        "def f(self):\n"
        "\treturn 1\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    assert result.success is True
    assert result.code == "class C:\n\tdef f(self):\n\t\treturn 1\n"


def test_apply_patch_refuses_ambiguous_reindent_matches_with_locations():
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
    patch = _block("def f(self):\n    return 0", "x")

    result = apply_patch(original, patch)

    assert result.success is False
    assert result.error == (
        "block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) "
        "-- copy it with the file's indentation and enough context to match once:\n"
        "  line 2, in A.f, indented 4 spaces\n"
        "  line 8, in B.Inner.f, indented 8 spaces\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before "
        "<<<<<<< SEARCH to search only inside that def or class.\n"
        "def f(self):\n"
        "    return 0"
    )


def test_apply_patch_refuses_same_depth_reindent_matches_with_exact_locations():
    original = (
        "class A:\n"
        "    def f(self):\n"
        "        return 0\n"
        "\n"
        "\n"
        "class B:\n"
        "    def f(self):\n"
        "        return 0\n"
    )
    patch = _block("def f(self):\n    return 0", "x")

    result = apply_patch(original, patch)

    expected_error = (
        "block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) "
        "-- copy it with the file's indentation and enough context to match once:\n"
        "  line 2, in A.f, indented 4 spaces\n"
        "  line 7, in B.f, indented 4 spaces\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before "
        "<<<<<<< SEARCH to search only inside that def or class.\n"
        "def f(self):\n"
        "    return 0"
    )
    assert result.success is False and result.error == expected_error


def test_apply_patch_refuses_ambiguous_module_level_tab_reindent_matches():
    original = "if A:\n\tx = 1\n\ty = 2\nif B:\n\tx = 1\n\ty = 2\n"
    patch = _block("x = 1\ny = 2", "x = 3")

    result = apply_patch(original, patch)

    expected_error = (
        "block 1/1: SEARCH text is not in the file as written, but matches 2 locations once indented (ambiguous) "
        "-- copy it with the file's indentation and enough context to match once:\n"
        "  line 2, at module level, indented 1 tab\n"
        "  line 5, at module level, indented 1 tab\n"
        "x = 1\n"
        "y = 2"
    )
    assert result.success is False and result.error == expected_error


def test_apply_patch_all_reindents_repeated_methods_at_same_depth():
    original = (
        "class A:\n"
        "    def f(self):\n"
        "        return 0\n"
        "\n"
        "\n"
        "class B:\n"
        "    def f(self):\n"
        "        return 0\n"
    )
    patch = (
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "def f(self):\n"
        "    return 0\n"
        "=======\n"
        "def f(self):\n"
        "    return 1\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    assert result.success is True
    assert result.code == (
        "class A:\n"
        "    def f(self):\n"
        "        return 1\n"
        "\n"
        "\n"
        "class B:\n"
        "    def f(self):\n"
        "        return 1\n"
    )


def test_apply_patch_all_refuses_reindent_matches_at_different_indents():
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
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "def f(self):\n"
        "    return 0\n"
        "=======\n"
        "def f(self):\n"
        "    return 1\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    expected_error = (
        "block 1/1: SEARCH text after '### ALL' is not in the file as written, but matches once indented at 2 "
        "different indentations -- '### ALL' changes matches at one indentation only; use one block per indentation:\n"
        "  line 2, in A.f, indented 4 spaces\n"
        "  line 8, in B.Inner.f, indented 8 spaces\n"
        "def f(self):\n"
        "    return 0"
    )
    assert result.success is False and result.error == expected_error


def test_apply_patch_all_missing_search_reports_exact_verbatim_error():
    original = (
        "class A:\n"
        "    def f(self):\n"
        "        return 0\n"
        "\n"
        "\n"
        "class B:\n"
        "    def f(self):\n"
        "        return 0\n"
    )
    patch = (
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "def g(self):\n"
        "    return 0\n"
        "=======\n"
        "x\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    expected_error = (
        "block 1/1: SEARCH text after '### ALL' not found exactly "
        "('### ALL' never matches fuzzily). Copy the SEARCH text verbatim from the current file. "
        "SEARCH was:\n"
        "def g(self):\n"
        "    return 0"
    )
    assert result.success is False and result.error == expected_error


def test_apply_patch_all_exact_match_leaves_indented_lookalike_unchanged():
    original = "def f():\n    pass\n\n\nclass C:\n    def f():\n        pass\n"
    patch = (
        "### ALL\n"
        "<<<<<<< SEARCH\n"
        "def f():\n"
        "    pass\n"
        "=======\n"
        "def f():\n"
        "    return 1\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    expected_code = "def f():\n    return 1\n\n\nclass C:\n    def f():\n        pass\n"
    assert result.success is True and result.code == expected_code


def test_apply_patch_reindents_near_match_and_adds_cart_total():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = _block(
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.qty for item in self.items)",
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.quantity for item in self.items)\n"
        "\n"
        "def total(self) -> int:\n"
        "    return self.subtotal()",
    )

    result = apply_patch(original, patch)

    expected_code = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
        "\n"
        "    def total(self) -> int:\n"
        "        return self.subtotal()\n"
    )
    assert result.success is True and result.code == expected_code


def test_apply_patch_shifts_overindented_near_match_back_to_cart_method():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = _block(
        "        def subtotal(self) -> int:\n"
        "            return sum(item.price * item.qty for item in self.items)",
        "        def subtotal(self) -> int:\n"
        "            return sum(item.price * item.quantity for item in self.items) // 1",
    )

    result = apply_patch(original, patch)

    expected_code = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items) // 1\n"
    )
    assert result.success is True and result.code == expected_code


def test_apply_patch_in_cart_reindents_near_match_and_added_total():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = (
        "### IN: Cart\n"
        "<<<<<<< SEARCH\n"
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.qty for item in self.items)\n"
        "=======\n"
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.quantity for item in self.items)\n"
        "\n"
        "def total(self) -> int:\n"
        "    return self.subtotal()\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    expected_code = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
        "\n"
        "    def total(self) -> int:\n"
        "        return self.subtotal()\n"
    )
    assert result.success is True and result.code == expected_code


def test_apply_patch_reindents_cart_subtotal_near_match_to_zero():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = _block(
        "def subtotal(self) -> int:\n"
        "    return sum(item.price * item.qty for item in self.items)",
        "def subtotal(self) -> int:\n"
        "    return 0",
    )

    result = apply_patch(original, patch)

    expected_code = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return 0\n"
    )
    assert result.success is True and result.code == expected_code


def test_apply_patch_identifies_cart_outline_search_text():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    search = (
        "class Cart  (lines 1-6)\n"
        "  def add  (lines 2-3)\n"
        "  def subtotal  (lines 5-6)"
    )
    result = apply_patch(original, _block(search, "x"))

    assert result.success is False
    assert result.error == (
        "block 1/1: SEARCH text not found in the current file, even fuzzily "
        "(best match ratio 0.44 < 0.85). Copy the SEARCH text verbatim from "
        "the current file. SEARCH was:\n"
        "class Cart  (lines 1-6)\n"
        "  def add  (lines 2-3)\n"
        "  def subtotal  (lines 5-6)\n"
        "That SEARCH text is the file's outline from the prompt, not lines of "
        "the file: copy the SEARCH text from the module itself."
    )


def test_apply_patch_identifies_cart_outline_search_text_in_scoped_patch():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    search = (
        "class Cart  (lines 1-6)\n"
        "  def add  (lines 2-3)\n"
        "  def subtotal  (lines 5-6)"
    )
    patch = "### IN: Cart\n" + _block(search, "x")

    result = apply_patch(original, patch)

    assert result.success is False
    assert result.error == (
        "block 1/1: SEARCH text not found in Cart, even fuzzily "
        "(best match ratio 0.44 < 0.85). Copy the SEARCH text verbatim from "
        "the current file. SEARCH was:\n"
        "class Cart  (lines 1-6)\n"
        "  def add  (lines 2-3)\n"
        "  def subtotal  (lines 5-6)\n"
        "That SEARCH text is the file's outline from the prompt, not lines of "
        "the file: copy the SEARCH text from the module itself."
    )


def test_apply_patch_identifies_partial_cart_outline_search_text():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    search = (
        "  def add  (lines 2-3)\n"
        "  def subtotal  (lines 5-6)"
    )

    result = apply_patch(original, _block(search, "x"))

    expected_error = (
        "block 1/1: SEARCH text not found in the current file, even fuzzily "
        "(best match ratio 0.49 < 0.85). Copy the SEARCH text verbatim from "
        "the current file. SEARCH was:\n"
        "  def add  (lines 2-3)\n"
        "  def subtotal  (lines 5-6)\n"
        "That SEARCH text is the file's outline from the prompt, not lines of "
        "the file: copy the SEARCH text from the module itself."
    )
    assert result.success is False and result.error == expected_error


def test_apply_patch_missing_function_reports_exact_fuzzy_error():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = _block("def missing():\n    pass", "x")

    result = apply_patch(original, patch)

    expected_error = (
        "block 1/1: SEARCH text not found in the current file, even fuzzily "
        "(best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim from "
        "the current file. SEARCH was:\n"
        "def missing():\n"
        "    pass"
    )
    assert result.success is False and result.error == expected_error


def test_apply_patch_correctly_indented_cart_subtotal_returns_six():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    patch = (
        "<<<<<<< SEARCH\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
        "=======\n"
        "    def subtotal(self) -> int:\n"
        "        return 6\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_patch(original, patch)

    assert result.success is True
    assert result.code == (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return 6\n"
    )


def test_apply_patch_identifies_outdated_cart_outline_line_numbers():
    original = (
        "class Cart:\n"
        "    def add(self, item) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def subtotal(self) -> int:\n"
        "        return sum(item.price * item.quantity for item in self.items)\n"
    )
    search = (
        "class Cart  (lines 1-4)\n"
        "  def add  (lines 2-4)"
    )

    result = apply_patch(original, _block(search, "x"))

    expected_error = (
        "block 1/1: SEARCH text not found in the current file, even fuzzily "
        "(best match ratio 0.58 < 0.85). Copy the SEARCH text verbatim from "
        "the current file. SEARCH was:\n"
        "class Cart  (lines 1-4)\n"
        "  def add  (lines 2-4)\n"
        "That SEARCH text is the file's outline from the prompt, not lines of "
        "the file: copy the SEARCH text from the module itself."
    )
    assert result.success is False and result.error == expected_error
