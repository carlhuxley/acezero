# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.red_test_view import red_test_view


def test_red_view_folds_birth_and_keeps_fixtures_and_last_two_tests_whole():
    source = """\
import pytest

from src.kinds import kind


@pytest.fixture
def titles():
    names = ["Birth Index", "1939 Register"]
    return names


def test_birth(titles):
    result = kind(titles[0])
    assert result == "birth"


def test_census(titles):
    result = kind(titles[1])
    assert result == "census"


@pytest.mark.parametrize("title", ["Deaths", "Death Index"])
def test_death(title):
    result = kind(title)
    assert result == "death"
"""
    expected = """\
import pytest

from src.kinds import kind


@pytest.fixture
def titles():
    names = ["Birth Index", "1939 Register"]
    return names


def test_birth(titles):
    ...  # lines 13-14 not shown


def test_census(titles):
    result = kind(titles[1])
    assert result == "census"


@pytest.mark.parametrize("title", ["Deaths", "Death Index"])
def test_death(title):
    result = kind(title)
    assert result == "death"
"""

    assert red_test_view(source) == expected


def test_red_view_with_zero_examples_folds_the_only_test_body():
    source = (
        "def helper():\n"
        "    value = 1\n"
        "    return value\n"
        "\n"
        "\n"
        "def test_one():\n"
        "    value = helper()\n"
        "    assert value == 1\n"
    )
    expected = (
        "def helper():\n"
        "    value = 1\n"
        "    return value\n"
        "\n"
        "\n"
        "def test_one():\n"
        "    ...  # lines 7-8 not shown\n"
    )

    assert red_test_view(source, examples=0) == expected


def test_red_view_folds_class_test_bodies_but_keeps_setup_and_census_whole():
    source = """\
from src.kinds import kind


class TestKinds:
    def setup_method(self):
        self.title = "Birth Index"
        self.other = "x"

    def test_birth(self):
        result = kind(self.title)
        assert result == "birth"

    def test_other(self):
        result = kind(self.other)
        assert result == "other"


def test_census():
    result = kind("1939 Register")
    assert result == "census"
"""
    expected = """\
from src.kinds import kind


class TestKinds:
    def setup_method(self):
        self.title = "Birth Index"
        self.other = "x"

    def test_birth(self):
        ...  # lines 10-11 not shown

    def test_other(self):
        ...  # lines 14-15 not shown


def test_census():
    result = kind("1939 Register")
    assert result == "census"
"""

    assert red_test_view(source, 1) == expected


def test_red_view_leaves_exactly_two_tests_unchanged():
    source = (
        "def test_one():\n"
        "    value = 1\n"
        "    assert value == 1\n"
        "\n"
        "\n"
        "def test_two():\n"
        "    value = 2\n"
        "    assert value == 2\n"
    )

    assert red_test_view(source) == source


def test_red_view_preserves_malformed_test_source_exactly():
    source = "def test_one(:\n    pass\n"

    assert red_test_view(source) == "def test_one(:\n    pass\n"


def test_red_view_keeps_dataclass_and_test_class_visible():
    source = (
        "from dataclasses import dataclass\n"
        "\n"
        "\n"
        "@dataclass\n"
        "class Row:\n"
        "    title: str\n"
        "    kind: str\n"
        "\n"
        "\n"
        "class TestRows:\n"
        "    def test_birth(self):\n"
        "        row = Row('Birth Index', 'birth')\n"
        "        assert row.kind == 'birth'\n"
        "\n"
        "    def test_death(self):\n"
        "        row = Row('Deaths', 'death')\n"
        "        assert row.kind == 'death'\n"
    )
    expected = (
        "from dataclasses import dataclass\n"
        "\n"
        "\n"
        "@dataclass\n"
        "class Row:\n"
        "    title: str\n"
        "    kind: str\n"
        "\n"
        "\n"
        "class TestRows:\n"
        "    def test_birth(self):\n"
        "        ...  # lines 12-13 not shown\n"
        "\n"
        "    def test_death(self):\n"
        "        row = Row('Deaths', 'death')\n"
        "        assert row.kind == 'death'\n"
    )

    assert red_test_view(source, 1) == expected
