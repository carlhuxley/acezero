# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import warnings

from acezero.utils.missing_imports import add_missing_imports, add_spec_imports, spec_imports


def test_spec_imports_extracts_only_valid_absolute_imports_from_comments():
    feature_text = (
        "# Testing strategy:\n"
        "#   import inspect\n"
        "#   import mypkg.model_router as broker_router\n"
        "#   from tests.conftest import (\n"
        "#       FakeEntryPoint,\n"
        "#       fake_entry_points,\n"
        "#   )\n"
        "#   from helpers import *\n"
        "#   from . import sibling\n"
        "# import it later, from the spec\n"
        "Feature: F\n"
        "  Scenario: S\n"
        "    Given import json\n"
    )
    assert spec_imports(feature_text) == (
        "import inspect",
        "import mypkg.model_router as broker_router",
        "from tests.conftest import FakeEntryPoint, fake_entry_points",
    )


def test_spec_imports_ignores_text_without_complete_import_comments():
    assert spec_imports("") == ()
    assert spec_imports("Feature: F\n  Scenario: S\n    Given import json\n") == ()
    assert spec_imports("#   from x import (\n#       a,\nFeature: F\n") == ()


def test_add_spec_imports_adds_only_spec_imports_binding_missing_names():
    test = "def test_a():\n    assert broker_router.route_model and MagicMock and json\n"
    result = add_spec_imports(
        test,
        (
            "import inspect",
            "import mypkg.model_router as broker_router",
            "from unittest.mock import MagicMock, call",
        ),
    )
    assert result == (
        "import mypkg.model_router as broker_router\n"
        "from unittest.mock import MagicMock, call\n"
        + test
    )


def test_add_spec_imports_places_import_after_existing_import_header():
    test = "import pytest\n\n\ndef test_a():\n    assert model_router.X\n"
    assert add_spec_imports(
        test, ("from mypkg import model_router",)
    ) == (
        "import pytest\n"
        "from mypkg import model_router\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert model_router.X\n"
    )


def test_spec_import_precedes_sibling_import_in_combined_result(mi_impl, mi_siblings, mi_stdlib):
    test = "def test_a():\n    assert only_here() and snapshot(1)\n"
    assert add_missing_imports(
        add_spec_imports(test, ("from pkg.tools import only_here",)),
        "policy",
        mi_impl,
        mi_siblings,
        mi_stdlib,
    ) == "from pkg.tools import only_here\nfrom testkit import snapshot\n" + test


def test_add_spec_imports_skips_ambiguous_and_unbindable_names():
    test = "def test_a():\n    assert only_here()\n"
    assert add_spec_imports(
        test, ("from a import only_here", "from b import only_here")
    ) == test
    assert add_spec_imports(test, ()) == test
    assert add_spec_imports(test, ("from a import (",)) == test


def test_add_spec_imports_returns_unsafe_or_already_imported_tests_unchanged():
    assert add_spec_imports(
        "from policy import *\n\n\ndef test_a():\n    assert broker_router\n",
        ("import x as broker_router",),
    ) == "from policy import *\n\n\ndef test_a():\n    assert broker_router\n"
    assert add_spec_imports(
        "def test_a(:\n    assert broker_router\n",
        ("import x as broker_router",),
    ) == "def test_a(:\n    assert broker_router\n"
    assert add_spec_imports(
        "import x as broker_router\n\n\ndef test_a():\n    assert broker_router\n",
        ("import x as broker_router",),
    ) == "import x as broker_router\n\n\ndef test_a():\n    assert broker_router\n"


def test_docstring_import_header_is_preserved_without_deprecation_warnings():
    test = '"""Doc."""\nimport os\n\n\ndef test_a():\n    assert x\n'
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = add_spec_imports(test, ("import y as x",))
        extracted = spec_imports("#   import y as x\n")

    assert result == '"""Doc."""\nimport os\nimport y as x\n\n\ndef test_a():\n    assert x\n'
    assert extracted == ("import y as x",)
