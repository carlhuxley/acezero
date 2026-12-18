# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.focused_view import focused_view, scope_blocks

SOURCE = '''"""Orders."""
import re

LIMIT = 3


def total(items):
    """Sum them."""
    def add(a, b):
        return a + b
    return sum(items)


def tax(amount):
    return amount * 0.2


class Cart:
    """A cart."""

    size = 0

    def add(self, item):
        self.size += 1
        return self.size

    @property
    def empty(self):
        """True when nothing was added."""
        size = self.size
        return size == 0


class Order:
    def place(self):
        return True


def one(): return 1
'''

EXPECTED_VIEW = '''"""Orders."""
import re

LIMIT = 3


def total(items):
    """Sum them."""
    ...  # lines 9-11 not shown


def tax(amount):
    return amount * 0.2


class Cart:
    """A cart."""

    size = 0

    def add(self, item):
        self.size += 1
        return self.size

    @property
    def empty(self):
        """True when nothing was added."""
        ...  # lines 30-31 not shown


class Order:
    ...  # lines 35-36 not shown


def one(): return 1
'''


def test_focused_view_shows_cart_add_and_folds_other_bodies():
    assert focused_view(SOURCE, {"Cart.add"}) == EXPECTED_VIEW


def test_focused_view_shows_cart_and_folds_its_methods():
    expected_view = '''"""Orders."""
import re

LIMIT = 3


def total(items):
    """Sum them."""
    ...  # lines 9-11 not shown


def tax(amount):
    return amount * 0.2


class Cart:
    """A cart."""

    size = 0

    def add(self, item):
        ...  # lines 24-25 not shown

    @property
    def empty(self):
        """True when nothing was added."""
        ...  # lines 30-31 not shown


class Order:
    ...  # lines 35-36 not shown


def one(): return 1
'''
    assert focused_view(SOURCE, {"Cart"}) == expected_view


def test_focused_view_shows_total_and_keeps_its_nested_function():
    expected_view = '''"""Orders."""
import re

LIMIT = 3


def total(items):
    """Sum them."""
    def add(a, b):
        return a + b
    return sum(items)


def tax(amount):
    return amount * 0.2


class Cart:
    """A cart."""

    ...  # lines 21-31 not shown


class Order:
    ...  # lines 35-36 not shown


def one(): return 1
'''
    assert focused_view(SOURCE, {"total"}) == expected_view


def test_focused_view_showing_every_unit_returns_source_unchanged():
    assert focused_view(
        SOURCE,
        {"total", "tax", "Cart", "Cart.add", "Cart.empty", "Order", "Order.place", "one"},
    ) == SOURCE


def test_focused_view_ignores_names_that_are_not_units():
    assert focused_view(SOURCE, {"nope", "<imports>", "Cart.nope"}) == focused_view(SOURCE, set())


def test_focused_view_returns_unparseable_source_unchanged():
    source = "def f(:\n"
    assert focused_view(source, {"f"}) == source


def test_cart_add_view_lines_occur_once_in_source():
    view = focused_view(SOURCE, {"Cart.add"})
    copied_lines = "        self.size += 1\n        return self.size\n"

    assert copied_lines in view
    assert SOURCE.count(copied_lines) == 1


TWIN = '''def first(x):
    if x < 1:
        raise ValueError("x")
    return x


def second(x):
    if x < 1:
        raise ValueError("x")
    return -x
'''

REPLY = '''<<<<<<< SEARCH
    if x < 1:
=======
    if x <= 1:
>>>>>>> REPLACE
'''


def test_scope_blocks_scopes_repeated_search_to_the_shown_unit():
    assert scope_blocks(REPLY, TWIN, {"second"}) == "### IN: second\n" + REPLY


def test_scope_blocks_leaves_search_unchanged_when_two_shown_units_match():
    assert scope_blocks(REPLY, TWIN, {"first", "second"}) == REPLY


def test_scope_blocks_preserves_all_directive_before_search():
    assert scope_blocks("### ALL\n" + REPLY, TWIN, {"second"}) == "### ALL\n" + REPLY


def test_scope_blocks_leaves_unique_return_search_unchanged():
    reply = "<<<<<<< SEARCH\n    return -x\n=======\n    return 0\n>>>>>>> REPLACE\n"

    assert scope_blocks(reply, TWIN, {"second"}) == reply


def test_scope_blocks_prefers_shown_method_over_its_class():
    reply = (
        "<<<<<<< SEARCH\n"
        "        return self.size\n"
        "=======\n"
        "        return 1\n"
        ">>>>>>> REPLACE\n"
    )
    source = SOURCE + "\n\ndef extra(self):\n        return self.size\n"

    assert scope_blocks(reply, source, {"Cart", "Cart.add"}).startswith(
        "### IN: Cart.add\n<<<<<<< SEARCH\n"
    )


def test_focused_view_shows_tax_and_folds_other_bodies():
    expected_view = '''"""Orders."""
import re

LIMIT = 3


def total(items):
    """Sum them."""
    ...  # lines 9-11 not shown


def tax(amount):
    return amount * 0.2


class Cart:
    """A cart."""

    ...  # lines 21-31 not shown


class Order:
    ...  # lines 35-36 not shown


def one(): return 1
'''
    assert focused_view(SOURCE, {"tax"}) == expected_view


def test_focused_view_does_not_fold_a_one_line_method_body():
    source = "class A:\n    def one(self):\n        return 1\n\n    def two(self):\n        return 2\n"
    assert focused_view(source, {"A.one"}) == source


def test_focused_view_folds_multiline_single_statement_body():
    source = "def long():\n    return (1 +\n            2)\n\n\ndef other():\n    return 0\n"
    expected = "def long():\n    ...  # lines 2-3 not shown\n\n\ndef other():\n    return 0\n"

    assert focused_view(source, {"other"}) == expected


def test_scope_blocks_scopes_repeated_search_to_shown_class():
    reply = (
        "<<<<<<< SEARCH\n"
        "        return self.size\n"
        "=======\n"
        "        return 1\n"
        ">>>>>>> REPLACE\n"
    )
    source = SOURCE + "\n\ndef extra(self):\n        return self.size\n"

    assert scope_blocks(reply, source, {"Cart"}).startswith(
        "### IN: Cart\n<<<<<<< SEARCH\n"
    )


def test_scope_blocks_returns_reply_unchanged_for_unparseable_source():
    assert scope_blocks(REPLY, "def f(:\n", {"f"}) == REPLY
