# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/red_guard.py (features/red_guard.feature).

Stdlib only: this module must never import acezero.agents.*. Every case is
EXISTING with the one edit its scenario row names.
"""

import pytest

from acezero.utils.red_guard import check_red, red_rejection, test_functions

EXISTING = """from src.calc import add, total


def test_a():
    assert add(1, 2) == 3


class TestCart:
    def test_total(self):
        assert total([]) == 0
"""
IMPORTS = "from src.calc import add, total\n"
TEST_A = "def test_a():\n    assert add(1, 2) == 3\n"
TEST_TOTAL = "    def test_total(self):\n        assert total([]) == 0\n"
TEST_B = "\n\ndef test_b():\n    assert add(2, 2) == 4\n"
TEST_C = "\n\nasync def test_c():\n    assert add(3, 3) == 6\n"
HELPER = "\n\ndef make_cart():\n    return []\n"
HELPER_CLASS = "\n\nclass Helper:\n    def test_x(self):\n        assert True\n"
UNPARSEABLE = "def test_a(:\n    pass"
EXISTING_TESTS = ["test_a", "TestCart.test_total"]


def edited(old, new, text=EXISTING):
    """text with its one occurrence of old replaced by new."""
    assert text.count(old) == 1, f"{old!r} must occur exactly once"
    return text.replace(old, new)


def result(new=(), dropped=(), changed=(), duplicates=(), errors=()):
    return {
        "new": list(new),
        "dropped": list(dropped),
        "changed": list(changed),
        "duplicates": list(duplicates),
        "errors": list(errors),
    }


# --- test_functions ---


def test_the_tests_pytest_would_collect_are_listed_in_file_order():
    assert test_functions(EXISTING) == EXISTING_TESTS


@pytest.mark.parametrize(
    ("addition", "extra"),
    [
        ("\n\nasync def test_b():\n    assert add(2, 2) == 4\n", ["test_b"]),
        (
            "\n\nclass TestOrder:\n    def test_count(self):\n        assert True\n",
            ["TestOrder.test_count"],
        ),
        ("\n\ndef test_a():\n    assert add(0, 0) == 0\n", ["test_a"]),
        (HELPER, []),
        ("\n\ndef check_test_total():\n    assert True\n", []),
        (HELPER_CLASS, []),
        ("\n\ndef test_outer():\n    def test_inner():\n        assert True\n", ["test_outer"]),
        (
            "\n\ndef build():\n    class TestInner:\n        def test_y(self):\n            assert True\n",
            [],
        ),
        # Hand-written: the prefix is "test_", not "test".
        ("\n\ndef testing_helper():\n    assert True\n", []),
        ("\n\nclass Tests:\n    def tests_helper(self):\n        assert True\n", []),
    ],
)
def test_only_collectable_tests_count(addition, extra):
    assert test_functions(EXISTING + addition) == EXISTING_TESTS + extra


def test_source_that_does_not_parse_has_no_test_list():
    assert test_functions(UNPARSEABLE) is None


# --- check_red: accepted ---


@pytest.mark.parametrize(
    ("code", "new"),
    [
        (EXISTING + TEST_B, ["test_b"]),
        (EXISTING + TEST_C, ["test_c"]),
        (
            edited(
                TEST_TOTAL,
                TEST_TOTAL + "\n    def test_empty(self):\n        assert total([]) == 0\n",
            ),
            ["TestCart.test_empty"],
        ),
        (
            edited(TEST_A, "def test_a(): assert add(1, 2) == 3  # reformatted\n") + TEST_B,
            ["test_b"],
        ),
        (EXISTING + TEST_B + HELPER, ["test_b"]),
    ],
)
def test_check_red_accepts_exactly_one_new_test_and_nothing_else_changed(code, new):
    assert check_red(code, EXISTING) == result(new=new)


# --- check_red: rejected ---


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (EXISTING, result(errors=["no new test"])),
        (
            edited("    assert add(1, 2) == 3\n", "    # still adds\n    assert add(1, 2) == 3\n"),
            result(errors=["no new test"]),
        ),
        (EXISTING + HELPER, result(errors=["no new test"])),
        (EXISTING + HELPER_CLASS, result(errors=["no new test"])),
        (
            edited("add(1, 2) == 3", "add(1, 2) == 4") + TEST_B,
            result(new=["test_b"], changed=["test_a"], errors=["changed existing tests: test_a"]),
        ),
        (
            edited(TEST_TOTAL, "    @pytest.mark.skip\n" + TEST_TOTAL) + TEST_B,
            result(
                new=["test_b"],
                changed=["TestCart.test_total"],
                errors=["changed existing tests: TestCart.test_total"],
            ),
        ),
        (
            edited(TEST_A + "\n\n", "") + TEST_B,
            result(new=["test_b"], dropped=["test_a"], errors=["dropped existing tests: test_a"]),
        ),
        (
            edited("class TestCart:", "class TestBasket:"),
            result(
                new=["TestBasket.test_total"],
                dropped=["TestCart.test_total"],
                errors=["dropped existing tests: TestCart.test_total"],
            ),
        ),
        (
            EXISTING + TEST_B + TEST_C,
            result(new=["test_b", "test_c"], errors=["more than one new test: test_b, test_c"]),
        ),
        (
            EXISTING + "\n\ndef test_a():\n    assert True\n",
            result(
                changed=["test_a"],
                duplicates=["test_a"],
                errors=["duplicate tests: test_a", "changed existing tests: test_a", "no new test"],
            ),
        ),
        (
            IMPORTS,
            result(
                dropped=EXISTING_TESTS,
                errors=["dropped existing tests: test_a, TestCart.test_total", "no new test"],
            ),
        ),
    ],
)
def test_check_red_rejects_a_rewrite_that_proves_nothing_or_weakens_a_test(code, expected):
    assert check_red(code, EXISTING) == expected


def test_the_first_cycle_starts_from_an_empty_file():
    assert check_red(IMPORTS + "\n\n" + TEST_A, "") == result(new=["test_a"])
    assert check_red(IMPORTS, "") == result(errors=["no new test"])


def test_a_file_that_does_not_parse_is_left_to_the_pulse():
    assert check_red(UNPARSEABLE, EXISTING) == result()
    assert check_red(EXISTING, UNPARSEABLE) == result()


def test_the_rejection_names_every_error_and_how_to_fix_it():
    assert red_rejection(["changed existing tests: test_a", "no new test"]) == (
        "RED_INVALID: changed existing tests: test_a; no new test -- "
        "keep every existing test unchanged and append exactly one new test"
    )


# --- Hand-written: rules the scenarios do not combine ---


def test_dropped_comes_before_changed():
    code = edited(TEST_A + "\n\n", "", edited("total([]) == 0", "total([]) == 1")) + TEST_B

    assert check_red(code, EXISTING)["errors"] == [
        "dropped existing tests: test_a",
        "changed existing tests: TestCart.test_total",
    ]


def test_a_duplicate_in_code_is_compared_by_its_last_definition():
    # The second test_a is a copy of the original, so the one Python keeps is
    # unchanged; the duplicate is still reported.
    code = EXISTING + "\n\n" + TEST_A.replace("add(1, 2) == 3", "True") + "\n\n" + TEST_A + TEST_B

    assert check_red(code, EXISTING) == result(
        new=["test_b"], duplicates=["test_a"], errors=["duplicate tests: test_a"]
    )


def test_a_duplicate_in_the_existing_file_is_not_an_error():
    existing = EXISTING + "\n\ndef test_a():\n    assert add(5, 5) == 10\n"
    code = edited(TEST_A + "\n\n", "", existing) + TEST_B

    assert check_red(code, existing) == result(new=["test_b"])


def test_check_red_takes_code_then_existing_by_name():
    assert check_red(code=EXISTING + TEST_B, existing=EXISTING) == result(new=["test_b"])


def test_test_functions_is_not_collected_as_a_test():
    assert test_functions.__test__ is False
