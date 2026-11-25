# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0


import builtins
from pathlib import Path

from acezero.utils.test_setup_context import test_setup_context as build_setup_context


def test_returns_widget_helpers_and_fixture_for_importing_module():
    test_files = {
        "tests/test_widget.py": (
            "import pytest\n"
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_widget(size=1):\n"
            "    return Widget(size=size)\n"
            "\n\n"
            "@pytest.fixture\n"
            "def widget():\n"
            "    return make_widget()\n"
            "\n\n"
            "def test_size(widget):\n"
            "    assert widget.size == 1\n"
        )
    }

    assert build_setup_context(
        ["acezero.utils.widget"], test_files, ""
    ) == (
        "Setup code from existing tests of the modules this build touches. "
        "Build objects and test doubles the way these helpers and fixtures do; "
        "don't invent other shapes for them:\n"
        "```python\n"
        "# tests/test_widget.py\n"
        "import pytest\n"
        "from acezero.utils.widget import Widget\n"
        "\n"
        "def make_widget(size=1):\n"
        "    return Widget(size=size)\n"
        "\n"
        "@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n"
        "```"
    )


def test_returns_nothing_when_matching_file_has_no_helpers_and_others_do_not_match():
    test_files = {
        "tests/test_other.py": (
            "import acezero.utils.gadget\n"
            "\n\n"
            "def make_gadget():\n"
            "    return acezero.utils.gadget\n"
        ),
        "tests/test_broken.py": "def broken(:\n",
        "tests/test_plain.py": (
            "import acezero.utils.widget\n"
            "\n\n"
            "def test_plain():\n"
            "    pass\n"
        ),
    }

    assert build_setup_context(["acezero.utils.widget"], test_files, "") == ""


def test_includes_top_level_async_helper_but_excludes_class_method():
    test_files = {
        "tests/test_widget.py": (
            "import acezero.utils.widget\n"
            "\n\n"
            "async def make_async_widget():\n"
            "    return acezero.utils.widget\n"
            "\n\n"
            "class TestWidget:\n"
            "    def _build(self):\n"
            "        return None\n"
        )
    }

    result = build_setup_context(["acezero.utils.widget"], test_files, "")

    assert "async def make_async_widget" in result
    assert "def _build" not in result


def test_feature_mentioned_import_ranks_zzz_section_before_aaa_section():
    test_files = {
        "tests/test_aaa.py": (
            "from acezero.utils.widget import helper_fn\n"
            "\n\n"
            "def make_a():\n"
            "    return helper_fn()\n"
        ),
        "tests/test_zzz.py": (
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_z():\n"
            "    return Widget(size=2)\n"
        ),
    }

    result = build_setup_context(
        ["acezero.utils.widget"],
        test_files,
        "Feature: Widgets\n  Scenario: Create one\n    Given a Widget of size 2\n",
    )

    assert result.index("# tests/test_zzz.py") < result.index("# tests/test_aaa.py")


def test_feature_name_only_in_header_does_not_affect_section_order():
    test_files = {
        "tests/test_aaa.py": (
            "from acezero.utils.widget import helper_fn\n"
            "\n\n"
            "def make_a():\n"
            "    return helper_fn()\n"
        ),
        "tests/test_zzz.py": (
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_z():\n"
            "    return Widget(size=2)\n"
        ),
    }

    result = build_setup_context(
        ["acezero.utils.widget"],
        test_files,
        "# Widget appears only in this header comment\n"
        "Feature: Widgets\n"
        "  Scenario: Create one\n"
        "    Given a widget\n",
    )

    assert result.index("# tests/test_aaa.py") < result.index("# tests/test_zzz.py")


def test_module_named_test_file_precedes_alpha_file_on_equal_scores():
    test_files = {
        "tests/test_alpha.py": (
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_alpha():\n"
            "    return Widget()\n"
        ),
        "tests/unit/test_widget.py": (
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_widget():\n"
            "    return Widget()\n"
        ),
    }

    result = build_setup_context(["acezero.utils.widget"], test_files, "")

    assert result.index("# tests/unit/test_widget.py") < result.index(
        "# tests/test_alpha.py"
    )


def test_modules_take_turns_and_budget_skips_long_section():
    long_xs = "x" * 100
    test_files = {
        "tests/test_a.py": (
            "import acezero.a\n"
            "\n\n"
            "def make_a():\n"
            "    return 1\n"
        ),
        "tests/test_a2.py": (
            "import acezero.a\n"
            "\n\n"
            "def make_a2():\n"
            "    return 2\n"
        ),
        "tests/test_b.py": (
            "import acezero.b\n"
            "\n\n"
            "def make_b():\n"
            f"    return {long_xs!r}\n"
        ),
    }
    prefix = (
        "Setup code from existing tests of the modules this build "
        "touches. Build objects and test doubles the way these helpers "
        "and fixtures do; don't invent other shapes for them:\n"
        "```python\n"
    )
    section_a = (
        "# tests/test_a.py\n"
        "import acezero.a\n"
        "\n"
        "def make_a():\n"
        "    return 1\n"
    )
    section_b = (
        "# tests/test_b.py\n"
        "import acezero.b\n"
        "\n"
        "def make_b():\n"
        f"    return {long_xs!r}\n"
    )
    section_a2 = (
        "# tests/test_a2.py\n"
        "import acezero.a\n"
        "\n"
        "def make_a2():\n"
        "    return 2\n"
    )

    assert build_setup_context(
        ["acezero.a", "acezero.b"], test_files, "", budget=1000
    ) == prefix + "\n".join([section_a, section_b, section_a2]) + "```"
    assert build_setup_context(
        ["acezero.a", "acezero.b"], test_files, "", budget=128
    ) == prefix + "\n".join([section_a, section_a2]) + "```"


def test_returns_empty_when_no_modules_are_requested():
    test_files = {
        "tests/test_widget.py": (
            "import pytest\n"
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_widget(size=1):\n"
            "    return Widget(size=size)\n"
            "\n\n"
            "@pytest.fixture\n"
            "def widget():\n"
            "    return make_widget()\n"
            "\n\n"
            "def test_size(widget):\n"
            "    assert widget.size == 1\n"
        )
    }

    assert build_setup_context([], test_files, "") == ""


def test_uses_supplied_source_without_opening_test_files(monkeypatch):
    source = (
        "import pytest\n"
        "from acezero.utils.widget import Widget\n"
        "\n\n"
        "def make_widget(size=1):\n"
        "    return Widget(size=size)\n"
        "\n\n"
        "@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n"
        "\n\n"
        "def test_size(widget):\n"
        "    assert widget.size == 1\n"
    )

    def fail_open(*args, **kwargs):
        raise AssertionError("test_setup_context must not open files")

    monkeypatch.setattr(builtins, "open", fail_open)
    monkeypatch.setattr(Path, "open", fail_open)

    assert build_setup_context(
        ["acezero.utils.widget"], {"tests/test_widget.py": source}, ""
    ) == (
        "Setup code from existing tests of the modules this build touches. "
        "Build objects and test doubles the way these helpers and fixtures do; "
        "don't invent other shapes for them:\n"
        "```python\n"
        "# tests/test_widget.py\n"
        "import pytest\n"
        "from acezero.utils.widget import Widget\n"
        "\n"
        "def make_widget(size=1):\n"
        "    return Widget(size=size)\n"
        "\n"
        "@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n"
        "```"
    )


def test_default_budget_includes_large_helper_but_small_budget_skips_section():
    test_files = {
        "tests/test_widget.py": (
            "import pytest\n"
            "from acezero.utils.widget import Widget\n"
            "\n\n"
            "def make_widget(size=1):\n"
            "    return Widget(size=size)\n"
            "\n\n"
            "@pytest.fixture\n"
            "def widget():\n"
            "    return make_widget()\n"
            "\n\n"
            "def test_size(widget):\n"
            "    assert widget.size == 1\n"
            "\n\n"
            "def make_big():\n"
            f"    return {('x' * 14000)!r}\n"
        )
    }

    assert "def make_big" in build_setup_context(
        ["acezero.utils.widget"], test_files, ""
    )
    assert (
        build_setup_context(
            ["acezero.utils.widget"], test_files, "", budget=13000
        )
        == ""
    )


def test_budget_boundary_counts_the_entire_widget_section():
    source = (
        "import pytest\n"
        "from acezero.utils.widget import Widget\n"
        "\n\n"
        "def make_widget(size=1):\n"
        "    return Widget(size=size)\n"
        "\n\n"
        "@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n"
        "\n\n"
        "def test_size(widget):\n"
        "    assert widget.size == 1\n"
    )
    section = (
        "# tests/test_widget.py\n"
        "import pytest\n"
        "from acezero.utils.widget import Widget\n"
        "\ndef make_widget(size=1):\n"
        "    return Widget(size=size)\n"
        "\n@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n"
    )
    prefix = (
        "Setup code from existing tests of the modules this build touches. "
        "Build objects and test doubles the way these helpers and fixtures do; "
        "don't invent other shapes for them:\n"
        "```python\n"
    )

    assert build_setup_context(
        ["acezero.utils.widget"],
        {"tests/test_widget.py": source},
        "",
        budget=len(section),
    ) == prefix + section + "```"
    assert build_setup_context(
        ["acezero.utils.widget"],
        {"tests/test_widget.py": source},
        "",
        budget=len(section) - 1,
    ) == ""


def test_each_module_ranks_files_using_only_its_own_imported_names():
    test_files = {
        "tests/test_x.py": (
            "from acezero.a import thing\n"
            "from acezero.b import Bee\n"
            "\n\n"
            "def make_x():\n"
            "    return thing, Bee\n"
        ),
        "tests/test_w.py": (
            "from acezero.a import Ant\n"
            "\n\n"
            "def make_w():\n"
            "    return Ant\n"
        ),
    }

    result = build_setup_context(
        ["acezero.a", "acezero.b"],
        test_files,
        "Feature: Bees\n  Scenario: Find one\n    Given a Bee\n",
    )

    assert result.index("# tests/test_w.py") < result.index("# tests/test_x.py")


def test_the_own_test_file_preference_is_per_module():
    # Review of #114 pass 1 (hand-written): tests/test_b.py is module b's
    # own test file, not a's, so for a the path order decides.
    test_files = {
        "tests/test_b.py": (
            "from acezero.a import Ant\nfrom acezero.b import Bee\n\n\n"
            "def make_b():\n    return Bee()\n"
        ),
        "tests/test_aa.py": "from acezero.a import Ant\n\n\ndef make_aa():\n    return Ant()\n",
    }

    result = build_setup_context(["acezero.a", "acezero.b"], test_files, "")

    assert result.index("# tests/test_aa.py") < result.index("# tests/test_b.py")
