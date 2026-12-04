# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import copy
import inspect

import acezero.utils.missing_imports as missing_imports_module
from acezero.utils.missing_imports import add_missing_imports, defined_names


def test_defined_names_includes_top_level_sync_async_functions_and_classes():
    source = "def a():\n    pass\n\n\nasync def b():\n    pass\n\n\nclass C:\n    pass\n"
    assert defined_names(source) == frozenset({"a", "b", "C"})


def test_defined_names_includes_all_top_level_assignment_targets():
    source = "x = 1\ny: int = 2\nz += 3\n(p, [q, *r]) = s = (1, [2, 3])\n"
    assert defined_names(source) == frozenset({"x", "y", "z", "p", "q", "r", "s"})


def test_defined_names_does_not_count_imports_as_definitions():
    source = (
        "import copy\n"
        "import a.b\n"
        "import x as y\n"
        "from m import n\n"
        "from m import n as k\n"
        "from . import rel\n"
    )
    assert defined_names(source) == frozenset()


def test_defined_names_ignores_definitions_inside_compound_statements():
    source = "if True:\n    hidden = 1\ntry:\n    def f():\n        pass\nexcept Exception:\n    pass\n"
    assert defined_names(source) == frozenset()


def test_defined_names_ignores_attribute_and_subscript_assignment_targets():
    source = "def outer():\n    inner = 1\n\n\nobj.attr = 2\nitems[0] = 3\n"
    assert defined_names(source) == frozenset({"outer"})


def test_defined_names_counts_assignment_after_import():
    assert defined_names("from elsewhere import copy\ncopy = copy\n") == frozenset({"copy"})


def test_defined_names_returns_empty_for_malformed_function_definition():
    assert defined_names("def broken(:\n") == frozenset()


def test_defined_names_returns_empty_for_empty_source():
    assert defined_names("") == frozenset()


def test_first_test_imports_each_missing_name_from_its_selected_source(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    p = snapshot(decide(LIMIT))\n"
        "    assert copy.deepcopy(p) == p\n"
        "    assert only_here() is None\n"
    )
    expected = (
        "import copy\n"
        "from helpers import only_here\n"
        "from policy import LIMIT, decide\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    p = snapshot(decide(LIMIT))\n"
        "    assert copy.deepcopy(p) == p\n"
        "    assert only_here() is None\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_single_missing_name_from_module_defining_it(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert decide\n"
    expected = "from policy import decide\ndef test_a():\n    assert decide\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_missing_limit_from_policy(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert LIMIT\n"
    expected = "from policy import LIMIT\ndef test_a():\n    assert LIMIT\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_glob_from_policy(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert glob\n"
    expected = "from policy import glob\ndef test_a():\n    assert glob\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_snapshot_from_testkit_when_policy_does_not_define_it(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert snapshot\n"
    expected = "from testkit import snapshot\ndef test_a():\n    assert snapshot\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_import_follows_docstring_and_existing_leading_import(mi_impl, mi_siblings, mi_stdlib):
    test_source = '"""Tests."""\nimport pytest\n\n\ndef test_a():\n    assert decide\n'
    expected = '"""Tests."""\nimport pytest\nfrom policy import decide\n\n\ndef test_a():\n    assert decide\n'
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_stdlib_copy_is_imported_when_module_only_imports_it(mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert copy\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "from elsewhere import copy\n",
        {},
        mi_stdlib,
    ) == "import copy\ndef test_a():\n    assert copy\n"


def test_imports_re_as_a_missing_standard_library_name(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert re\n"
    expected = "import re\ndef test_a():\n    assert re\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_json_from_standard_library(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert json\n"
    expected = "import json\ndef test_a():\n    assert json\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_textwrap_from_standard_library(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert textwrap\n"
    expected = "import textwrap\ndef test_a():\n    assert textwrap\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_itertools_from_standard_library(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert itertools\n"
    expected = "import itertools\ndef test_a():\n    assert itertools\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_fakestd_from_standard_library_fixture(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert fakestd\n"
    expected = "import fakestd\ndef test_a():\n    assert fakestd\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_make_policy_from_sibling_that_defines_it(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert make_policy()\n",
        "policy",
        "from policy_testkit import make_policy\n\n\ndef decide(x):\n    return x\n",
        {"policy_testkit": "def make_policy():\n    return {}\n"},
        mi_stdlib,
    ) == "from policy_testkit import make_policy\ndef test_a():\n    assert make_policy()\n"


def test_imports_thing_from_sibling_that_defines_it_not_sibling_importing_it(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert thing()\n",
        "policy",
        "",
        {"a": "from b import thing\n", "b": "def thing():\n    return 1\n"},
        mi_stdlib,
    ) == "from b import thing\ndef test_a():\n    assert thing()\n"


def test_imports_json_from_policy_when_policy_defines_json(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert json.x\n",
        "policy",
        "json = object()\n",
        {},
        mi_stdlib,
    ) == "from policy import json\ndef test_a():\n    assert json.x\n"


def test_stdlib_copy_import_wins_when_module_and_sibling_only_import_copy(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert copy.copy(1)\n",
        "policy",
        "import copy\n",
        {"testkit": "from copy import copy\n"},
        mi_stdlib,
    ) == "import copy\ndef test_a():\n    assert copy.copy(1)\n"


def test_module_name_is_excluded_when_selecting_a_sibling_definition(mi_stdlib):
    test_source = "def test_a():\n    assert snapshot\n"
    assert add_missing_imports(
        test_source,
        "testkit",
        "",
        {
            "testkit": "def snapshot(value):\n    return value\n",
            "helpers": "def snapshot(value):\n    return value\n",
        },
        mi_stdlib,
    ) == "from helpers import snapshot\ndef test_a():\n    assert snapshot\n"


def test_module_class_definition_wins_over_sibling_import_for_copy(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert copy\n",
        "policy",
        "class copy:\n    pass\n",
        {"testkit": "import copy\n"},
        mi_stdlib,
    ) == "from policy import copy\ndef test_a():\n    assert copy\n"


def test_global_declaration_does_not_bind_a_missing_test_name(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    global LIMIT\n    assert LIMIT == 3\n"
    expected = "from policy import LIMIT\ndef test_a():\n    global LIMIT\n    assert LIMIT == 3\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_star_import_inside_module_conditional_leaves_test_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "if TYPE_CHECKING:\n"
        "    from typing import *\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_generated_import_follows_docstring_without_existing_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = '"""Tests."""\n\n\ndef test_a():\n    assert decide\n'
    expected = '"""Tests."""\nfrom policy import decide\n\n\ndef test_a():\n    assert decide\n'
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_imports_follow_docstring_and_multiple_existing_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        '"""Generated tests."""\n'
        "import pytest\n"
        "from policy import LIMIT\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide(snapshot(LIMIT))\n"
    )
    expected = (
        '"""Generated tests."""\n'
        "import pytest\n"
        "from policy import LIMIT\n"
        "from policy import decide\n"
        "from testkit import snapshot\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide(snapshot(LIMIT))\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_import_precedes_trailing_import_after_test_body(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert LIMIT\n"
        "\n"
        "\n"
        "import json\n"
    )
    expected = (
        "import pytest\n"
        "from policy import LIMIT\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert LIMIT\n"
        "\n"
        "\n"
        "import json\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_import_inference_leaves_already_bound_names_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "import copy\n"
        "from policy import decide\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    x = 1\n"
        "    assert decide(copy.copy(x)) == len([x])\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_helper_parameter_and_comprehension_names_need_no_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def helper(snapshot):\n"
        "    return snapshot\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert [n for n in range(2)] and helper(1)\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_later_module_assignment_binds_name_used_in_test(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert LIMIT\n\n\nLIMIT = 9\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == (
        "def test_a():\n    assert LIMIT\n\n\nLIMIT = 9\n"
    )


def test_loop_and_with_targets_are_bound_without_new_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    for make in [1]:\n"
        "        assert make\n"
        "    with open(__file__) as only_here:\n"
        "        assert only_here\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == (
        "def test_a():\n"
        "    for make in [1]:\n"
        "        assert make\n"
        "    with open(__file__) as only_here:\n"
        "        assert only_here\n"
    )


def test_walrus_lambda_parameter_and_dunder_names_need_no_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    assert (decide := 2) and decide\n"
        "    assert (lambda glob: glob)(1)\n"
        "    assert __name__\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_exception_target_and_builtin_name_leave_test_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    try:\n"
        "        pass\n"
        "    except ValueError as snapshot:\n"
        "        assert snapshot\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_nonlocal_binding_keeps_nested_closure_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def outer():\n"
        "    copy = 1\n"
        "\n"
        "    def inner():\n"
        "        nonlocal copy\n"
        "        return copy\n"
        "    return inner\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_class_method_self_and_class_name_are_already_bound(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "class TestA:\n"
        "    def test_a(self):\n"
        "        assert isinstance(self, TestA)\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_policy_star_import_leaves_test_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = "from policy import *\n\n\ndef test_a():\n    assert decide(snapshot(1))\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == (
        "from policy import *\n\n\ndef test_a():\n    assert decide(snapshot(1))\n"
    )


def test_testkit_star_import_leaves_test_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = "import pytest\nfrom testkit import *\n\n\ndef test_a():\n    assert decide\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_malformed_test_source_with_unclosed_function_is_returned_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a(:\n    assert decide\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == (
        "def test_a(:\n    assert decide\n"
    )


def test_empty_test_source_remains_empty(mi_impl, mi_siblings, mi_stdlib):
    assert add_missing_imports("", "policy", mi_impl, mi_siblings, mi_stdlib) == ""


def test_missing_imports_module_is_standalone_with_only_safe_imports():
    source = inspect.getsource(missing_imports_module)
    imports = [
        line for line in source.splitlines()
        if line.startswith(("import ", "from "))
    ]

    assert set(imports) <= {"import ast", "import builtins", "import symtable"}
    assert not any(
        hasattr(missing_imports_module, name)
        for name in ("IMPL", "SIBLINGS", "STDLIB", "Path", "open", "sys", "importlib")
    )
    assert not any(
        text in source
        for text in (
            "open(",
            "read_text",
            "importlib",
            "find_spec",
            "stdlib_module_names",
            "import sys",
        )
    )


def test_import_inference_is_deterministic_and_does_not_mutate_inputs(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert decide(snapshot(copy.copy(1)))\n"
    siblings = copy.deepcopy(mi_siblings)
    stdlib = set(mi_stdlib)

    first = add_missing_imports(test_source, "policy", mi_impl, siblings, mi_stdlib)
    second = add_missing_imports(test_source, "policy", mi_impl, siblings, mi_stdlib)
    third = add_missing_imports(test_source, "policy", mi_impl, siblings, mi_stdlib)

    assert first == second == third
    assert siblings == mi_siblings and set(mi_stdlib) == stdlib


def test_defined_names_includes_decorated_top_level_definitions():
    source = (
        "@decorator\n"
        "def decorated_sync():\n"
        "    pass\n"
        "\n"
        "@decorator\n"
        "async def decorated_async():\n"
        "    pass\n"
        "\n"
        "@decorator\n"
        "class DecoratedClass:\n"
        "    def method(self):\n"
        "        pass\n"
    )
    assert defined_names(source) == frozenset(
        {"decorated_sync", "decorated_async", "DecoratedClass"}
    )


def test_comprehension_target_does_not_hide_name_read_in_its_iterable(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert [snapshot for snapshot in [decide]]\n"
    expected = (
        "from policy import decide\n"
        "def test_a():\n"
        "    assert [snapshot for snapshot in [decide]]\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_function_local_assignment_binds_name_before_its_assignment(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert later\n    later = 1\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_nested_reads_and_dotted_attributes_import_definitions_from_each_source(
    mi_impl, mi_siblings, mi_stdlib
):
    test_source = (
        "def test_a():\n"
        "    assert snapshot(decide(LIMIT)).value\n"
    )
    expected = (
        "from acezero.utils.policy import LIMIT, decide\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    assert snapshot(decide(LIMIT)).value\n"
    )
    assert add_missing_imports(
        test_source,
        "acezero.utils.policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == expected


def test_defined_names_counts_augmented_assignment_after_import():
    assert defined_names("import copy\ncopy += 1\n") == frozenset({"copy"})


def test_defined_names_returns_empty_for_comment_only_source():
    assert defined_names("  # only a comment\n\n") == frozenset()


def test_module_definition_precedes_sibling_definition_for_same_name(mi_stdlib):
    test_source = "def test_a():\n    assert snapshot(1) == 2\n"
    expected = "from policy import snapshot\ndef test_a():\n    assert snapshot(1) == 2\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "def snapshot(value):\n    return value + 1\n",
        {"testkit": "def snapshot(value):\n    return value + 2\n"},
        mi_stdlib,
    ) == expected


def test_missing_limit_in_test_default_imports_it_from_policy(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a(value=LIMIT):\n    assert value\n"
    expected = "from policy import LIMIT\ndef test_a(value=LIMIT):\n    assert value\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_defined_sibling_takes_precedence_over_stdlib(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert copy\n"
    assert add_missing_imports(
        test_source,
        "policy",
        mi_impl,
        {"testkit": "def copy():\n    return None\n"},
        mi_stdlib,
    ) == "from testkit import copy\ndef test_a():\n    assert copy\n"


def test_imports_only_here_from_helpers_for_test_function(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert only_here\n"
    expected = "from helpers import only_here\ndef test_a():\n    assert only_here\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_ambiguous_sibling_definitions_defer_to_stdlib(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert json\n",
        "policy",
        "",
        {"s0": "json = 1\n", "s1": "class json:\n    pass\n"},
        mi_stdlib,
    ) == "import json\ndef test_a():\n    assert json\n"


def test_stdlib_copy_import_ignores_sibling_that_only_uses_copy(mi_impl, mi_siblings, mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert copy\n",
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "import copy\ndef test_a():\n    assert copy\n"


def test_imports_re_for_missing_regex_match_reference(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert re.fullmatch('a+', 'aaa')\n"
    expected = "import re\ndef test_a():\n    assert re.fullmatch('a+', 'aaa')\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imports_multiple_standard_library_modules_in_sorted_order(mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    assert json.loads('{}') == {} and textwrap.dedent('  x') == 'x'\n"
    )
    expected = (
        "import json\n"
        "import textwrap\n"
        "def test_a():\n"
        "    assert json.loads('{}') == {} and textwrap.dedent('  x') == 'x'\n"
    )
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == expected


def test_comprehension_target_does_not_bind_name_after_comprehension(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert [copy for copy in range(1)] and copy\n"
    expected = "import copy\ndef test_a():\n    assert [copy for copy in range(1)] and copy\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_itertools_import_is_sorted_before_policy_and_sibling_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    values = snapshot([decide(LIMIT)])\n"
        "    assert list(itertools.islice(values, 1)) == [decide(LIMIT)]\n"
    )
    expected = (
        "import itertools\n"
        "from policy import LIMIT, decide\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    values = snapshot([decide(LIMIT)])\n"
        "    assert list(itertools.islice(values, 1)) == [decide(LIMIT)]\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_fakestd_attribute_and_sibling_import_are_both_inferred(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert fakestd.marker == snapshot(1)\n"
    expected = (
        "import fakestd\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    assert fakestd.marker == snapshot(1)\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_nested_function_reads_missing_name_from_defining_sibling(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    def check():\n"
        "        return only_here\n"
        "    assert check() is None\n"
    )
    expected = (
        "from helpers import only_here\n"
        "def test_a():\n"
        "    def check():\n"
        "        return only_here\n"
        "    assert check() is None\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_imported_module_name_does_not_override_unique_sibling_definition(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert make\n",
        "policy",
        "import make\n",
        {"s0": "import thing\n", "s1": "class make:\n    pass\n"},
        mi_stdlib,
    ) == "from s1 import make\ndef test_a():\n    assert make\n"


def test_exception_target_remains_bound_after_its_handler(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    try:\n"
        "        pass\n"
        "    except ValueError as snapshot:\n"
        "        pass\n"
        "    assert snapshot\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_import_inference_public_functions_require_every_argument():
    assert all(
        parameter.default is inspect.Parameter.empty
        for function in (add_missing_imports, defined_names)
        for parameter in inspect.signature(function).parameters.values()
    )


def test_lambda_default_reads_import_names_from_their_defining_modules(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert (lambda value=snapshot(decide(LIMIT)): value)()\n"
    expected = (
        "from policy import LIMIT, decide\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    assert (lambda value=snapshot(decide(LIMIT)): value)()\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_module_class_definition_wins_over_sibling_import_for_token(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert token\n",
        "policy",
        "class token:\n    pass\n",
        {"testkit": "import token\n"},
        mi_stdlib,
    ) == "from policy import token\ndef test_a():\n    assert token\n"


def test_class_body_reads_are_imported_from_their_defining_sources(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "class TestA:\n"
        "    assert only_here is None\n"
        "\n"
        "    def test_a(self):\n"
        "        assert snapshot(decide(LIMIT))\n"
    )
    expected = (
        "from helpers import only_here\n"
        "from policy import LIMIT, decide\n"
        "from testkit import snapshot\n"
        "class TestA:\n"
        "    assert only_here is None\n"
        "\n"
        "    def test_a(self):\n"
        "        assert snapshot(decide(LIMIT))\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_ambiguous_textwrap_sibling_definitions_defer_to_stdlib(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert textwrap\n",
        "policy",
        "",
        {"s0": "textwrap = 1\n", "s1": "class textwrap:\n    pass\n"},
        mi_stdlib,
    ) == "import textwrap\ndef test_a():\n    assert textwrap\n"


def test_dotted_attribute_root_comes_from_its_defining_sibling(mi_stdlib):
    test_source = "def test_a():\n    assert foo.bar\n"
    expected = "from helpers import foo\ndef test_a():\n    assert foo.bar\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "",
        {"helpers": "foo = object()\n"},
        mi_stdlib,
    ) == expected


def test_function_local_import_binds_name_without_module_import(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    import json\n"
        "    assert json.loads('{}') == {}\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_arbitrary_dunder_name_does_not_get_imported(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert __custom__\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_testkit_module_definition_is_imported_from_its_own_name(mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert snapshot\n"
    assert add_missing_imports(
        test_source,
        "testkit",
        "def snapshot(value):\n    return value\n",
        mi_siblings,
        mi_stdlib,
    ) == "from testkit import snapshot\ndef test_a():\n    assert snapshot\n"


def test_existing_policy_import_is_preserved_when_snapshot_is_added(mi_impl, mi_siblings, mi_stdlib):
    test_source = "from policy import decide\n\n\ndef test_a():\n    assert decide(snapshot(1))\n"
    expected = "from policy import decide\nfrom testkit import snapshot\n\n\ndef test_a():\n    assert decide(snapshot(1))\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_import_follows_multiline_docstring_without_existing_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = '"""Generated\ntests."""\n\n\ndef test_a():\n    assert decide\n'
    expected = '"""Generated\ntests."""\nfrom policy import decide\n\n\ndef test_a():\n    assert decide\n'
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_import_follows_docstring_and_existing_future_import(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        '"""Tests."""\n'
        "from __future__ import annotations\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide\n"
    )
    expected = (
        '"""Tests."""\n'
        "from __future__ import annotations\n"
        "from policy import decide\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_import_is_inserted_before_trailing_import_regression(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert LIMIT\n"
        "\n"
        "\n"
        "import json\n"
    )
    expected = (
        "import pytest\n"
        "from policy import LIMIT\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert LIMIT\n"
        "\n"
        "\n"
        "import json\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_class_decorators_bases_and_body_reads_get_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "@decide\n"
        "class TestA(only_here):\n"
        "    def test_a(self):\n"
        "        assert json.loads('{}') == {}\n"
    )
    expected = (
        "import json\n"
        "from helpers import only_here\n"
        "from policy import decide\n"
        "@decide\n"
        "class TestA(only_here):\n"
        "    def test_a(self):\n"
        "        assert json.loads('{}') == {}\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_nested_comprehension_targets_and_helper_parameters_need_no_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def summarize(records, scale):\n"
        "    return {key: [value * scale for value in values] for key, values in records}\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert summarize([('a', [1, 2])], 2) == {'a': [2, 4]}\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_comprehension_walrus_binds_name_in_enclosing_test_scope(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    values = [(snapshot := item) for item in [1]]\n"
        "    assert snapshot == values[0]\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_conditional_function_assignment_binds_name_for_entire_scope(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    if False:\n"
        "        conditional_value = 1\n"
        "    assert conditional_value\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_class_body_comprehension_imports_its_missing_iterable_name(mi_impl, mi_siblings, mi_stdlib):
    test_source = "class TestA:\n    values = [item for item in snapshot]\n"
    expected = "from testkit import snapshot\nclass TestA:\n    values = [item for item in snapshot]\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_nonlocal_closure_binding_does_not_hide_a_missing_sibling_name(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def outer():\n"
        "    snapshot = 1\n"
        "\n"
        "    def inner():\n"
        "        nonlocal snapshot\n"
        "        return snapshot, only_here\n"
        "    return inner\n"
    )
    expected = (
        "from helpers import only_here\n"
        "def outer():\n"
        "    snapshot = 1\n"
        "\n"
        "    def inner():\n"
        "        nonlocal snapshot\n"
        "        return snapshot, only_here\n"
        "    return inner\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_subclass_and_base_names_are_bound_in_method_scope(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "class TestBase:\n"
        "    pass\n"
        "\n"
        "class TestChild(TestBase):\n"
        "    def test_child(self):\n"
        "        assert isinstance(self, TestChild)\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_trailing_star_import_leaves_test_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert decide(snapshot(1))\n\nfrom policy import *\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_comment_only_test_source_remains_unchanged(mi_impl, mi_siblings, mi_stdlib):
    test_source = "# generated test\n\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_add_missing_imports_has_exact_required_parameter_names_and_no_defaults():
    parameters = inspect.signature(add_missing_imports).parameters

    assert list(parameters) == [
        "test_source",
        "module_name",
        "module_source",
        "siblings",
        "stdlib",
    ]
    assert all(
        parameter.default is inspect.Parameter.empty
        for function in (add_missing_imports, defined_names)
        for parameter in inspect.signature(function).parameters.values()
    )


def test_import_inference_is_repeatable_for_combined_stdlib_and_sibling_names(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    assert json.loads('{}') == {} and snapshot(decide(glob))\n"
    )
    siblings = copy.deepcopy(mi_siblings)
    original_stdlib = mi_stdlib
    expected = (
        "import json\n"
        "from policy import decide, glob\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    assert json.loads('{}') == {} and snapshot(decide(glob))\n"
    )

    results = [
        add_missing_imports(test_source, "policy", mi_impl, siblings, mi_stdlib)
        for _ in range(3)
    ]

    assert results == [expected, expected, expected]
    assert siblings == mi_siblings and mi_stdlib == original_stdlib


def test_generated_import_precedes_leading_comment_without_a_header(mi_impl, mi_siblings, mi_stdlib):
    test_source = "# generated test\n\ndef test_a():\n    assert LIMIT\n"
    expected = "from policy import LIMIT\n# generated test\n\ndef test_a():\n    assert LIMIT\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_class_body_assignment_binds_name_for_later_class_body_reads(mi_impl, mi_siblings, mi_stdlib):
    test_source = "class TestA:\n    value = 1\n    assert value\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_defined_names_ignores_star_import_while_counting_direct_definition():
    source = "from package import *\n\ndef local_helper():\n    pass\n"
    assert defined_names(source) == frozenset({"local_helper"})


def test_defined_names_ignores_definitions_inside_with_for_and_while_statements():
    source = (
        "with manager as context:\n"
        "    exposed = 1\n"
        "    def nested():\n"
        "        pass\n"
        "for item in values:\n"
        "    other = 2\n"
        "while condition:\n"
        "    class Hidden:\n"
        "        pass\n"
    )
    assert defined_names(source) == frozenset()


def test_defined_names_ignores_annotated_attribute_and_augmented_subscript_targets():
    source = "obj.value: int = 1\nitems[0] += 2\n"
    assert defined_names(source) == frozenset()


def test_defined_names_ignores_definitions_inside_match_cases():
    source = (
        "match subject:\n"
        "    case {'value': captured}:\n"
        "        exposed = captured\n"
        "        def nested():\n"
        "            pass\n"
        "        class Hidden:\n"
        "            pass\n"
    )
    assert defined_names(source) == frozenset()


def test_defined_names_returns_empty_for_malformed_assignment_source():
    assert defined_names("value =\n") == frozenset()


def test_defined_names_counts_annotation_without_assignment_value():
    assert defined_names("payload: Payload\n") == frozenset({"payload"})


def test_infers_imports_from_destructured_module_assignments(mi_stdlib):
    test_source = "def test_targets():\n    assert (primary, rest, helper, json)\n"
    expected = (
        "import json\n"
        "from helpers import helper\n"
        "from policy import primary, rest\n"
        "def test_targets():\n"
        "    assert (primary, rest, helper, json)\n"
    )
    assert add_missing_imports(
        test_source,
        "policy",
        "(primary, [secondary, *rest]) = (1, [2, 3])\n",
        {"helpers": "class helper:\n    pass\n"},
        mi_stdlib,
    ) == expected


def test_imports_single_augmented_assignment_name_from_dotted_module(mi_stdlib):
    test_source = "def test_guard():\n    assert guard\n"
    expected = "from acezero.utils.red_guard import guard\ndef test_guard():\n    assert guard\n"
    assert add_missing_imports(
        test_source,
        "acezero.utils.red_guard",
        "guard += 1\n",
        {},
        mi_stdlib,
    ) == expected


def test_stdlib_copy_is_not_taken_from_sibling_using_an_import_alias(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert copy\n",
        "policy",
        "",
        {"testkit": "import copy as copier\n\ndef snapshot(value):\n    return copier.deepcopy(value)\n"},
        mi_stdlib,
    ) == "import copy\ndef test_a():\n    assert copy\n"


def test_imports_json_used_in_module_level_annotation(mi_stdlib):
    test_source = "payload: json.JSONDecoder\n"

    assert add_missing_imports(
        test_source,
        "policy",
        "",
        {},
        mi_stdlib,
    ) == "import json\npayload: json.JSONDecoder\n"


def test_imports_textwrap_used_in_module_level_annotation(mi_stdlib):
    test_source = "formatter: textwrap.TextWrapper\n"

    assert add_missing_imports(
        test_source,
        "policy",
        "",
        {},
        mi_stdlib,
    ) == "import textwrap\nformatter: textwrap.TextWrapper\n"


def test_imports_from_multiple_modules_use_plain_sorted_module_and_name_order(mi_stdlib):
    test_source = (
        "def test_order():\n"
        "    assert lower and Upper and zebra and helper\n"
    )
    expected = (
        "from Alpha import helper\n"
        "from policy import Upper, lower\n"
        "from zeta import zebra\n"
        "def test_order():\n"
        "    assert lower and Upper and zebra and helper\n"
    )

    assert add_missing_imports(
        test_source,
        "policy",
        "lower = 1\nUpper = 2\n",
        {
            "zeta": "def zebra():\n    return None\n",
            "Alpha": "def helper():\n    return None\n",
        },
        mi_stdlib,
    ) == expected


def test_fakestd_fixture_name_is_imported_in_module_level_annotation(mi_stdlib):
    test_source = "payload: fakestd.Marker\n"
    expected = "import fakestd\npayload: fakestd.Marker\n"

    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == expected


def test_unresolved_name_stays_unimported_when_test_already_imports_module(mi_impl, mi_siblings, mi_stdlib):
    test_source = "from policy import decide\n\ndef test_a():\n    assert forgotten_helper\n"
    assert add_missing_imports(
        test_source,
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == test_source


def test_conditional_policy_assignment_does_not_override_stdlib_json(mi_stdlib):
    test_source = "def test_json():\n    assert json.loads('{}') == {}\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "if False:\n    json = object()\n",
        {},
        mi_stdlib,
    ) == "import json\ndef test_json():\n    assert json.loads('{}') == {}\n"


def test_stdlib_itertools_import_wins_over_module_and_sibling_imports(mi_stdlib):
    test_source = "def test_a():\n    assert itertools.count(1)\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "import itertools as tools\n",
        {"testkit": "from itertools import count\n"},
        mi_stdlib,
    ) == "import itertools\ndef test_a():\n    assert itertools.count(1)\n"


def test_json_is_imported_when_module_only_imports_it(mi_stdlib):
    test_source = "def test_json():\n    assert json.loads('{}') == {}\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "import json\n",
        {},
        mi_stdlib,
    ) == "import json\ndef test_json():\n    assert json.loads('{}') == {}\n"


def test_module_assignment_definition_wins_over_sibling_import_for_copy(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert copy\n",
        "policy",
        "copy = object()\n",
        {"testkit": "import copy\n"},
        mi_stdlib,
    ) == "from policy import copy\ndef test_a():\n    assert copy\n"


def test_function_decorator_name_is_imported_from_its_defining_sibling(mi_impl, mi_siblings, mi_stdlib):
    test_source = "@only_here\ndef test_a():\n    pass\n"
    expected = "from helpers import only_here\n@only_here\ndef test_a():\n    pass\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_ambiguous_sibling_re_definitions_defer_to_stdlib(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert re\n",
        "policy",
        "",
        {"s0": "def re():\n    return None\n", "s1": "re = object()\n"},
        mi_stdlib,
    ) == "import re\ndef test_a():\n    assert re\n"


def test_unresolved_dotted_attribute_root_is_left_unimported(mi_impl, mi_siblings, mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert foo.bar\n",
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "def test_a():\n    assert foo.bar\n"


def test_module_under_test_is_excluded_while_selecting_other_sibling_definitions(mi_siblings, mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert snapshot and only_here\n",
        "testkit",
        "",
        mi_siblings,
        mi_stdlib,
    ) == "from helpers import only_here\ndef test_a():\n    assert snapshot and only_here\n"


def test_mixed_missing_names_follow_docstring_and_existing_import_from_sorted_sources(mi_stdlib):
    test_source = (
        '"""Tests."""\n'
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide(only_here())\n"
    )
    expected = (
        '"""Tests."""\n'
        "import pytest\n"
        "from helpers import only_here\n"
        "from policy import decide\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert decide(only_here())\n"
    )

    assert add_missing_imports(
        test_source,
        "policy",
        "def decide(value):\n    return value\n",
        {"helpers": "def only_here():\n    return 1\n"},
        mi_stdlib,
    ) == expected


def test_generated_import_block_follows_docstring_and_existing_import_for_mixed_sources(
    mi_impl, mi_siblings, mi_stdlib
):
    test_source = (
        '"""Generated checks."""\n'
        "import pytest\n"
        "\n"
        "def test_mixed_sources():\n"
        "    assert json.loads('{}') == {} and only_here() is None and LIMIT == 3\n"
    )
    expected = (
        '"""Generated checks."""\n'
        "import pytest\n"
        "import json\n"
        "from helpers import only_here\n"
        "from policy import LIMIT\n"
        "\n"
        "def test_mixed_sources():\n"
        "    assert json.loads('{}') == {} and only_here() is None and LIMIT == 3\n"
    )

    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_generated_import_block_precedes_trailing_import_for_multiple_sources(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "import pytest\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert snapshot(decide(LIMIT)) and copy.deepcopy({}) == {}\n"
        "\n"
        "\n"
        "import json\n"
    )
    expected = (
        "import pytest\n"
        "import copy\n"
        "from policy import LIMIT, decide\n"
        "from testkit import snapshot\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert snapshot(decide(LIMIT)) and copy.deepcopy({}) == {}\n"
        "\n"
        "\n"
        "import json\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_nested_global_declaration_imports_name_from_module(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    def check():\n"
        "        global LIMIT\n"
        "        return LIMIT\n"
        "    assert check() == 3\n"
    )
    expected = (
        "from policy import LIMIT\n"
        "def test_a():\n"
        "    def check():\n"
        "        global LIMIT\n"
        "        return LIMIT\n"
        "    assert check() == 3\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_helper_parameter_and_comprehension_names_remain_unchanged_regression(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def helper(snapshot):\n"
        "    return snapshot\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert [n for n in range(2)] and helper(1)\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_mixed_inference_skips_module_name_sibling_but_imports_helper(mi_stdlib):
    test_source = (
        "def test_mixed_sources():\n"
        "    assert helper_only() and policy_only()\n"
    )
    expected = (
        "from helpers import helper_only\n"
        "def test_mixed_sources():\n"
        "    assert helper_only() and policy_only()\n"
    )

    assert add_missing_imports(
        test_source,
        "policy",
        "",
        {
            "policy": "def policy_only():\n    return True\n",
            "helpers": "def helper_only():\n    return True\n",
        },
        mi_stdlib,
    ) == expected


def test_module_level_assignment_imports_missing_name_from_sibling(mi_impl, mi_siblings, mi_stdlib):
    test_source = "result = only_here()\n"
    expected = "from helpers import only_here\nresult = only_here()\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_nested_lambda_parameter_walrus_and_package_dunder_need_no_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    assert (assigned := (lambda value: value)(__name__)) == __package__\n"
        "    assert assigned\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_exception_target_captured_by_nested_function_and_builtins_need_no_imports(
    mi_impl, mi_siblings, mi_stdlib
):
    test_source = (
        "def test_a():\n"
        "    try:\n"
        "        pass\n"
        "    except LookupError as caught:\n"
        "        def check():\n"
        "            return isinstance(caught, BaseException)\n"
        "        assert check()\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_defined_names_deduplicates_a_top_level_name_rebound_by_a_function():
    source = "a = 0\ndef a():\n    return None\n\nasync def b():\n    return None\n\nclass C:\n    pass\n"
    assert defined_names(source) == frozenset({"a", "b", "C"})


def test_defined_names_excludes_walrus_and_comprehension_targets():
    source = "result = [(captured := item) for item in values]\n"
    assert defined_names(source) == frozenset({"result"})


def test_imports_class_pattern_name_from_module_definition():
    test_source = (
        "def test_match():\n"
        "    match payload:\n"
        "        case Snapshot():\n"
        "            pass\n"
    )
    expected = (
        "from policy import Snapshot\n"
        "def test_match():\n"
        "    match payload:\n"
        "        case Snapshot():\n"
        "            pass\n"
    )

    assert add_missing_imports(
        test_source,
        "policy",
        "class Snapshot:\n    pass\n",
        {},
        frozenset(),
    ) == expected


def test_defined_names_ignores_definitions_inside_finally_clause():
    source = "try:\n    pass\nfinally:\n    hidden = 1\n    class Hidden:\n        pass\n"
    assert defined_names(source) == frozenset()


def test_defined_names_excludes_attribute_and_subscript_targets_in_chained_assignment():
    source = "container.value = items[index] = 2\n"
    assert defined_names(source) == frozenset()


def test_class_body_global_declaration_imports_missing_name_from_sibling(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "class TestA:\n"
        "    global only_here\n"
        "    assert only_here is None\n"
    )
    expected = (
        "from helpers import only_here\n"
        "class TestA:\n"
        "    global only_here\n"
        "    assert only_here is None\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_defined_names_returns_empty_for_whitespace_only_source():
    assert defined_names("\n\t\n") == frozenset()


def test_generated_import_preserves_aliased_existing_import(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "from policy import decide as choose\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert choose(LIMIT) == 3\n"
    )
    expected = (
        "from policy import decide as choose\n"
        "from policy import LIMIT\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert choose(LIMIT) == 3\n"
    )

    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_or_pattern_capture_is_bound_without_importing_its_name(mi_stdlib):
    test_source = (
        "def test_or_pattern():\n"
        "    match payload:\n"
        "        case {'left': captured} | {'right': captured}:\n"
        "            assert captured\n"
    )
    expected = (
        "from policy import payload\n"
        "def test_or_pattern():\n"
        "    match payload:\n"
        "        case {'left': captured} | {'right': captured}:\n"
        "            assert captured\n"
    )

    assert add_missing_imports(test_source, "policy", "payload = {}\n", {}, mi_stdlib) == expected


def test_mixed_inference_sorts_helper_imports_and_skips_module_name_sibling(mi_stdlib):
    test_source = (
        "def test_mixed_sources():\n"
        "    assert zebra_helper() and alpha_helper() and policy_only()\n"
    )
    expected = (
        "from Alpha import alpha_helper\n"
        "from z_helpers import zebra_helper\n"
        "def test_mixed_sources():\n"
        "    assert zebra_helper() and alpha_helper() and policy_only()\n"
    )

    assert add_missing_imports(
        test_source,
        "policy",
        "",
        {
            "z_helpers": "def zebra_helper():\n    return True\n",
            "policy": "def policy_only():\n    return True\n",
            "Alpha": "def alpha_helper():\n    return True\n",
        },
        mi_stdlib,
    ) == expected


def test_name_with_only_a_leading_dunder_pair_is_imported_from_module(mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert __custom\n"
    expected = "from policy import __custom\ndef test_a():\n    assert __custom\n"

    assert add_missing_imports(
        test_source,
        "policy",
        "__custom = 1\n",
        mi_siblings,
        mi_stdlib,
    ) == expected


def test_module_import_alone_does_not_supply_an_unresolved_name(mi_stdlib):
    test_source = "def test_a():\n    assert helper\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "from elsewhere import helper\n",
        {},
        mi_stdlib,
    ) == test_source


def test_ambiguous_make_definitions_leave_test_source_unchanged(mi_impl, mi_siblings, mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert make\n",
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "def test_a():\n    assert make\n"


def test_unlisted_string_name_is_left_unimported(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert string\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == test_source


def test_unresolved_call_attribute_stays_unimported_while_defined_name_is_imported(
    mi_impl, mi_siblings, mi_stdlib
):
    unresolved_source = "def test_a():\n    assert make().value\n"
    assert add_missing_imports(
        unresolved_source,
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == unresolved_source

    defined_name_source = "def test_a():\n    assert decide(1)\n"
    assert add_missing_imports(
        defined_name_source,
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "from policy import decide\ndef test_a():\n    assert decide(1)\n"


def test_module_name_sibling_is_excluded_before_standard_library_fallback(mi_stdlib):
    test_source = "def test_copy():\n    assert copy\n"
    assert add_missing_imports(
        test_source,
        "testkit",
        "",
        {"testkit": "def copy(value):\n    return value\n"},
        mi_stdlib,
    ) == "import copy\ndef test_copy():\n    assert copy\n"


def test_module_import_and_sibling_import_do_not_supply_other(mi_stdlib):
    test_source = "def test_a():\n    assert other()\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "from helpers import other\n",
        {"helpers": "from elsewhere import other\n"},
        mi_stdlib,
    ) == "def test_a():\n    assert other()\n"


def test_unresolved_dotted_attribute_with_empty_sources_stays_unchanged(mi_stdlib):
    test_source = "def test_a():\n    assert foo.bar\n"
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == (
        "def test_a():\n    assert foo.bar\n"
    )


def test_fakestd_attribute_and_unlisted_string_name_import_only_fakestd(mi_stdlib):
    test_source = "def test_a():\n    assert fakestd.x and string.ascii_letters\n"
    expected = "import fakestd\ndef test_a():\n    assert fakestd.x and string.ascii_letters\n"
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == expected


def test_unresolved_brand_new_name_remains_unimported(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert brand_new\n"
    assert add_missing_imports(
        test_source,
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "def test_a():\n    assert brand_new\n"


def test_before_policy_exists_imports_only_defined_sibling_and_stdlib_names(mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert validate(snapshot(1)) == re.escape('x')\n"
    expected = (
        "import re\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    assert validate(snapshot(1)) == re.escape('x')\n"
    )

    assert add_missing_imports(test_source, "policy", "", mi_siblings, mi_stdlib) == expected


def test_ambiguous_sibling_name_gets_no_import(mi_impl, mi_siblings, mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert make\n",
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "def test_a():\n    assert make\n"


def test_string_not_in_stdlib_fixture_gets_no_import(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert string\n"
    expected = "def test_a():\n    assert string\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_undefined_brand_new_gets_no_import(mi_impl, mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert brand_new\n"
    expected = "def test_a():\n    assert brand_new\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_other_only_imported_by_module_and_sibling_gets_no_import(mi_stdlib):
    assert add_missing_imports(
        "def test_a():\n    assert other()\n",
        "policy",
        "from helpers import other\n",
        {"helpers": "from elsewhere import other\n"},
        mi_stdlib,
    ) == "def test_a():\n    assert other()\n"


def test_dotted_attribute_with_undefined_root_gets_no_import(mi_stdlib):
    test_source = "def test_a():\n    assert foo.bar\n"
    expected = "def test_a():\n    assert foo.bar\n"
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == expected


def test_fake_stdlib_and_nonstdlib_attribute_names_use_distinct_import_sources(mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    assert fakestd.x and string.ascii_letters\n"
    )
    expected = (
        "import fakestd\n"
        "def test_a():\n"
        "    assert fakestd.x and string.ascii_letters\n"
    )
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == expected


def test_before_module_exists_only_snapshot_and_re_are_imported(
    mi_siblings, mi_stdlib
):
    test_source = "def test_a():\n    assert validate(snapshot(1)) == re.escape('x')\n"
    expected = (
        "import re\n"
        "from testkit import snapshot\n"
        "def test_a():\n"
        "    assert validate(snapshot(1)) == re.escape('x')\n"
    )
    assert add_missing_imports(test_source, "policy", "", mi_siblings, mi_stdlib) == expected


def test_testkit_as_module_under_test_is_not_its_own_sibling(mi_siblings, mi_stdlib):
    test_source = "def test_a():\n    assert snapshot\n"
    expected = "def test_a():\n    assert snapshot\n"
    assert add_missing_imports(test_source, "testkit", "", mi_siblings, mi_stdlib) == expected


def test_match_pattern_capture_is_bound_without_importing_it(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    match payload:\n"
        "        case {'value': captured}:\n"
        "            assert captured\n"
    )
    expected = (
        "def test_a():\n"
        "    match payload:\n"
        "        case {'value': captured}:\n"
        "            assert captured\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_function_annotation_reads_are_missing_names(mi_stdlib):
    test_source = "def test_a(value: Payload):\n    assert value\n"
    expected = "def test_a(value: Payload):\n    assert value\n"
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == expected


def test_class_namespace_does_not_bind_name_in_method_scope(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "class TestA:\n"
        "    value = 1\n"
        "\n"
        "    def test_a(self):\n"
        "        assert value\n"
    )
    expected = (
        "class TestA:\n"
        "    value = 1\n"
        "\n"
        "    def test_a(self):\n"
        "        assert value\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_malformed_sibling_does_not_define_a_missing_name(mi_stdlib):
    test_source = "def test_a():\n    assert only_here\n"
    expected = "def test_a():\n    assert only_here\n"
    assert add_missing_imports(
        test_source,
        "policy",
        "",
        {"broken": "def only_here(:\n"},
        mi_stdlib,
    ) == expected


def test_module_level_annotation_reads_are_missing_names(mi_impl, mi_siblings, mi_stdlib):
    test_source = "payload: Payload\n\ndef test_a():\n    assert payload\n"
    expected = "payload: Payload\n\ndef test_a():\n    assert payload\n"
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_async_loop_and_context_targets_are_bound_without_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "async def test_a():\n"
        "    async for snapshot in records:\n"
        "        assert snapshot\n"
        "    async with manager as only_here:\n"
        "        assert only_here\n"
    )
    expected = (
        "async def test_a():\n"
        "    async for snapshot in records:\n"
        "        assert snapshot\n"
        "    async with manager as only_here:\n"
        "        assert only_here\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_sequence_match_star_and_as_captures_are_bound_without_imports(mi_impl, mi_siblings, mi_stdlib):
    test_source = (
        "def test_a():\n"
        "    match payload:\n"
        "        case [head, *tail] as captured:\n"
        "            assert head and tail and captured\n"
    )
    expected = (
        "def test_a():\n"
        "    match payload:\n"
        "        case [head, *tail] as captured:\n"
        "            assert head and tail and captured\n"
    )
    assert add_missing_imports(test_source, "policy", mi_impl, mi_siblings, mi_stdlib) == expected


def test_unprovided_string_name_is_left_unimported(mi_stdlib):
    test_source = "def test_a():\n    assert string\n"
    assert add_missing_imports(test_source, "policy", "", {}, mi_stdlib) == test_source
