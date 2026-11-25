# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/red_append.py (features/red_append.feature)."""

from acezero.utils.red_append import merge_red_reply
from acezero.utils.red_guard import check_red

EXISTING = (
    "from src.calc import add, total\n"
    "\n"
    "\n"
    "def test_a():\n"
    "    assert add(1, 2) == 3\n"
    "\n"
    "\n"
    "class TestCart:\n"
    "    def test_total(self):\n"
    "        assert total([]) == 0\n"
)
TEST_B = "def test_b():\n    assert add(2, 2) == 4"


def test_merge_red_reply_appends_test_b_and_reports_it_as_new():
    result = merge_red_reply(EXISTING, TEST_B)

    assert result == EXISTING + "\n\n" + TEST_B + "\n"
    checked = check_red(result, EXISTING)
    assert checked["new"] == ["test_b"]
    assert checked["errors"] == []


def test_merge_red_reply_deduplicates_existing_header_import():
    reply = "from src.calc import add, total\n\n\n" + TEST_B

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING + "\n\n" + TEST_B + "\n"


def test_merge_red_reply_inserts_new_import_after_existing_header():
    reply = "import pytest\n\n\n" + TEST_B

    result = merge_red_reply(EXISTING, reply)

    expected = (
        EXISTING.replace(
            "from src.calc import add, total\n",
            "from src.calc import add, total\nimport pytest\n",
            1,
        )
        + "\n\n"
        + TEST_B
        + "\n"
    )
    assert result == expected


def test_merge_red_reply_inserts_only_nonduplicate_reply_imports():
    reply = (
        "import pytest\n"
        "from src.calc import add, total\n"
        "import json\n"
        "\n"
        "\n"
        + TEST_B
    )

    result = merge_red_reply(EXISTING, reply)

    expected = (
        EXISTING.replace(
            "from src.calc import add, total\n",
            "from src.calc import add, total\nimport pytest\nimport json\n",
            1,
        )
        + "\n\n"
        + TEST_B
        + "\n"
    )
    assert result == expected


def test_merge_red_reply_inserts_subset_import_after_existing_header():
    reply = "from src.calc import add\n\n\n" + TEST_B

    result = merge_red_reply(EXISTING, reply)
    expected = (
        EXISTING.replace(
            "from src.calc import add, total\n",
            "from src.calc import add, total\nfrom src.calc import add\n",
            1,
        )
        + "\n\n"
        + TEST_B
        + "\n"
    )

    assert result == expected
    checked = check_red(result, EXISTING)
    assert checked["new"] == ["test_b"]
    assert checked["errors"] == []


def test_merge_red_reply_deduplicates_parenthesized_existing_import():
    reply = "from src.calc import (\n    add,\n    total,\n)\n\n\n" + TEST_B

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING + "\n\n" + TEST_B + "\n"


def test_merge_red_reply_keeps_helper_and_comment_before_new_test():
    reply = (
        "# Builds an empty cart.\n"
        "def make_cart():\n"
        "    return []\n"
        "\n"
        "\n"
        "def test_b():\n"
        "    assert total(make_cart()) == 0"
    )

    result = merge_red_reply(EXISTING, reply)

    assert result == (
        EXISTING
        + "\n\n"
        + "# Builds an empty cart.\n"
        "def make_cart():\n"
        "    return []\n"
        "\n"
        "\n"
        "def test_b():\n"
        "    assert total(make_cart()) == 0\n"
    )


def test_merge_red_reply_inserts_import_after_docstring_and_header_imports():
    existing = (
        '"""Calc tests."""\n'
        "from src.calc import add\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert add(1, 2) == 3\n"
    )
    reply = "import pytest\n\n\n" + TEST_B

    result = merge_red_reply(existing, reply)

    expected = (
        '"""Calc tests."""\n'
        "from src.calc import add\n"
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert add(1, 2) == 3\n"
        "\n"
        "\n"
        + TEST_B
        + "\n"
    )
    assert result == expected


def test_merge_red_reply_inserts_import_after_docstring_without_header_imports():
    existing = '"""Calc tests."""\n\n\ndef test_a():\n    assert True\n'
    reply = "import pytest\n\n\n" + TEST_B

    result = merge_red_reply(existing, reply)

    expected = (
        '"""Calc tests."""\n'
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "\n"
        + TEST_B
        + "\n"
    )
    assert result == expected
    checked = check_red(result, existing)
    assert checked["new"] == ["test_b"]
    assert checked["errors"] == []


def test_merge_red_reply_inserts_import_before_existing_test_without_header():
    existing = "def test_a():\n    assert True\n"
    reply = "import pytest\n\n\n" + TEST_B

    result = merge_red_reply(existing, reply)

    assert result == (
        "import pytest\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "\n"
        + TEST_B
        + "\n"
    )


def test_merge_red_reply_inserts_import_before_tests_and_preserves_later_import():
    existing = (
        "from src.calc import add\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "\n"
        "import json\n"
    )
    reply = "import pytest\n\n\n" + TEST_B

    result = merge_red_reply(existing, reply)

    assert result == (
        "from src.calc import add\n"
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "\n"
        "import json\n"
        "\n"
        "\n"
        + TEST_B
        + "\n"
    )


def test_merge_red_reply_preserves_complete_file_reply_with_existing_tests():
    result = merge_red_reply(EXISTING, EXISTING + "\n\n" + TEST_B)

    assert result == EXISTING + "\n\n" + TEST_B
    assert check_red(result, EXISTING)["errors"] == []


def test_merge_red_reply_preserves_complete_reply_with_changed_existing_test():
    reply = (
        EXISTING.replace("add(1, 2) == 3", "add(1, 2) == 4")
        + "\n\n"
        + TEST_B
    )

    result = merge_red_reply(EXISTING, reply)

    assert result == reply
    assert check_red(result, EXISTING)["errors"] == [
        "changed existing tests: test_a"
    ]


def test_merge_red_reply_with_existing_as_both_arguments_reports_no_new_test():
    result = merge_red_reply(EXISTING, EXISTING)

    assert result == EXISTING
    assert check_red(result, EXISTING)["errors"] == ["no new test"]


def test_merge_red_reply_appends_repeated_existing_test_and_reports_duplicate():
    result = merge_red_reply(
        EXISTING,
        "def test_a():\n    assert add(1, 2) == 3\n\n\n" + TEST_B,
    )

    assert result == (
        EXISTING
        + "\n\ndef test_a():\n    assert add(1, 2) == 3\n\n\n"
        + TEST_B
        + "\n"
    )
    assert check_red(result, EXISTING)["errors"] == ["duplicate tests: test_a"]


def test_merge_red_reply_returns_first_cycle_import_reply_unchanged():
    reply = "from src.calc import add\n\n\n" + TEST_B

    result = merge_red_reply("", reply)

    assert result == "from src.calc import add\n\n\n" + TEST_B


# Hand-written: the build left "The first cycle and files without tests
# [example 2]" without a test.
def test_merge_red_reply_appends_to_a_file_without_tests():
    result = merge_red_reply("from src.calc import add\n", TEST_B)

    assert result == "from src.calc import add\n\n\n" + TEST_B + "\n"


def test_merge_red_reply_deduplicates_import_for_minimal_existing_file():
    existing = "from src.calc import add\n"
    reply = "from src.calc import add\n\n\n" + TEST_B

    result = merge_red_reply(existing, reply)

    assert result == "from src.calc import add\n\n\n" + TEST_B + "\n"


def test_merge_red_reply_with_empty_reply_preserves_existing_and_reports_no_new_test():
    result = merge_red_reply(EXISTING, "")

    assert result == EXISTING
    assert check_red(result, EXISTING)["errors"] == ["no new test"]


def test_merge_red_reply_with_only_existing_import_preserves_file_and_reports_no_new_test():
    reply = "from src.calc import add, total\n"

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING
    assert check_red(result, EXISTING)["errors"] == ["no new test"]


def test_merge_red_reply_with_import_only_new_header_import_reports_no_new_test():
    result = merge_red_reply(EXISTING, "import pytest")

    expected = EXISTING.replace(
        "from src.calc import add, total\n",
        "from src.calc import add, total\nimport pytest\n",
        1,
    )
    assert result == expected
    assert check_red(result, EXISTING)["errors"] == ["no new test"]


def test_merge_red_reply_appends_malformed_reply_without_import_handling():
    reply = "import pytest\n\ndef test_b(:\n    pass"

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING + "\n\nimport pytest\n\ndef test_b(:\n    pass\n"


def test_merge_red_reply_appends_import_reply_when_existing_source_is_malformed():
    existing = "def test_a(:\n    pass\n"
    reply = "import pytest\n\n\n" + TEST_B

    result = merge_red_reply(existing, reply)

    assert result == (
        "def test_a(:\n"
        "    pass\n"
        "\n"
        "\n"
        "import pytest\n"
        "\n"
        "\n"
        + TEST_B
        + "\n"
    )


# --- Hand-written: cases outside the spec's examples ---


def test_an_import_after_the_test_still_goes_in_the_header():
    reply = TEST_B + "\n\n\nimport json\n"

    result = merge_red_reply(EXISTING, reply)

    assert result == (
        EXISTING.replace(
            "from src.calc import add, total\n",
            "from src.calc import add, total\nimport json\n",
            1,
        )
        + "\n\n"
        + TEST_B
        + "\n"
    )


def test_an_import_inside_a_helper_stays_in_the_helper():
    reply = "def make():\n    import json\n    return json\n\n\n" + TEST_B

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING + "\n\n" + reply + "\n"


def test_trailing_blank_lines_in_the_file_are_not_kept():
    result = merge_red_reply(EXISTING + "\n\n", TEST_B)

    assert result == EXISTING + "\n\n" + TEST_B + "\n"


def test_an_import_line_inside_a_string_is_kept():
    reply = 'def test_b():\n    assert """\nfrom src.calc import add, total\n""".strip()'

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING + "\n\n" + reply + "\n"


def test_a_test_class_method_is_matched_by_its_qualified_name():
    # TestOther.test_total is not TestCart.test_total, so this is an
    # addition, not the whole file.
    reply = (
        "def test_a():\n    assert add(1, 2) == 3\n\n\n"
        "class TestOther:\n    def test_total(self):\n        assert True"
    )

    result = merge_red_reply(EXISTING, reply)

    assert result == EXISTING + "\n\n" + reply + "\n"
