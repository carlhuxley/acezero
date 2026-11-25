# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/lint_feedback.py (features/lint_feedback.feature)."""

import inspect

from acezero.utils.lint_feedback import explicit_imports, lint_prompt, parse_ruff_concise


def test_parse_ruff_concise_parses_mixed_fixable_findings_and_summary():
    output = (
        "acezero/utils/x.py:1:8: F401 [*] `os` imported but unused\n"
        "acezero/utils/x.py:2:1: F403 `from m import *` used; unable to detect undefined names\n"
        "acezero/utils/x.py:5:17: B905 `zip()` without an explicit `strict=` parameter\n"
        "Found 3 errors.\n"
        "[*] 1 fixable with the `--fix` option.\n"
    )

    assert parse_ruff_concise(output=output) == [
        {
            "path": "acezero/utils/x.py",
            "line": 1,
            "col": 8,
            "code": "F401",
            "message": "`os` imported but unused",
            "fixable": True,
        },
        {
            "path": "acezero/utils/x.py",
            "line": 2,
            "col": 1,
            "code": "F403",
            "message": "`from m import *` used; unable to detect undefined names",
            "fixable": False,
        },
        {
            "path": "acezero/utils/x.py",
            "line": 5,
            "col": 17,
            "code": "B905",
            "message": "`zip()` without an explicit `strict=` parameter",
            "fixable": False,
        },
    ]


def test_parse_ruff_concise_returns_empty_list_for_empty_output():
    assert parse_ruff_concise(output="") == []


def test_parse_ruff_concise_ignores_all_checks_passed_output():
    assert parse_ruff_concise(output="All checks passed!\n") == []


def test_parse_ruff_concise_ignores_zero_errors_summary():
    assert parse_ruff_concise(output="Found 0 errors.\n") == []


def test_lint_prompt_lists_mixed_ruff_findings_in_order():
    assert lint_prompt(
        findings=parse_ruff_concise(
            output=(
                "acezero/utils/x.py:1:8: F401 [*] `os` imported but unused\n"
                "acezero/utils/x.py:2:1: F403 `from m import *` used; unable to detect undefined names\n"
                "acezero/utils/x.py:5:17: B905 `zip()` without an explicit `strict=` parameter\n"
                "Found 3 errors.\n"
                "[*] 1 fixable with the `--fix` option.\n"
            )
        )
    ) == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 1: F401 `os` imported but unused\n"
        "- line 2: F403 `from m import *` used; unable to detect undefined names\n"
        "- line 5: B905 `zip()` without an explicit `strict=` parameter"
    )


def test_lint_prompt_caps_findings_and_reports_remaining_count():
    assert lint_prompt(
        findings=[
            {
                "path": "acezero/utils/x.py",
                "line": 1,
                "col": 8,
                "code": "F401",
                "message": "`os` imported but unused",
                "fixable": True,
            },
            {
                "path": "acezero/utils/x.py",
                "line": 2,
                "col": 1,
                "code": "F403",
                "message": "`from m import *` used; unable to detect undefined names",
                "fixable": False,
            },
            {
                "path": "acezero/utils/x.py",
                "line": 5,
                "col": 17,
                "code": "B905",
                "message": "`zip()` without an explicit `strict=` parameter",
                "fixable": False,
            },
        ],
        max_items=2,
    ) == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 1: F401 `os` imported but unused\n"
        "- line 2: F403 `from m import *` used; unable to detect undefined names\n"
        "- ... and 1 more"
    )


def test_lint_prompt_returns_empty_string_when_findings_are_empty():
    assert lint_prompt(findings=[]) == ""


def test_explicit_imports_replaces_star_import_with_used_module_names():
    assert explicit_imports(
        test_code="from src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n    assert Cart()\n",
        module_name="src.calc",
        module_source=(
            "import os\n"
            "from pathlib import Path\n"
            "\n"
            "LIMIT = 3\n"
            "size: int = 0\n"
            "\n"
            "\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "\n"
            "\n"
            "class Cart:\n"
            "    pass\n"
        ),
    ) == (
        "from src.calc import Cart, add\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert add(1, 2) == 3\n"
        "    assert Cart()\n"
    )


def test_explicit_imports_keeps_limit_and_add_for_type_error_test():
    assert explicit_imports(
        test_code=(
            "import pytest\n"
            "from src.calc import *\n"
            "\n"
            "\n"
            "def test_a(tmp_path):\n"
            "    with pytest.raises(TypeError):\n"
            "        add(LIMIT)\n"
        ),
        module_name="src.calc",
        module_source=(
            "import os\n"
            "from pathlib import Path\n"
            "\n"
            "LIMIT = 3\n"
            "size: int = 0\n"
            "\n"
            "\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "\n"
            "\n"
            "class Cart:\n"
            "    pass\n"
        ),
    ) == (
        "import pytest\n"
        "from src.calc import LIMIT, add\n"
        "\n"
        "\n"
        "def test_a(tmp_path):\n"
        "    with pytest.raises(TypeError):\n"
        "        add(LIMIT)\n"
    )


def test_explicit_imports_omits_module_name_shadowed_by_lambda():
    assert explicit_imports(
        test_code=(
            "from src.calc import *\n"
            "\n"
            "\n"
            "def test_a():\n"
            "    add = lambda a, b: 0\n"
            "    assert add(1, 2) == 0\n"
        ),
        module_name="src.calc",
        module_source=(
            "import os\n"
            "from pathlib import Path\n"
            "\n"
            "LIMIT = 3\n"
            "size: int = 0\n"
            "\n"
            "\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "\n"
            "\n"
            "class Cart:\n"
            "    pass\n"
        ),
    ) == (
        "\n"
        "\n"
        "def test_a():\n"
        "    add = lambda a, b: 0\n"
        "    assert add(1, 2) == 0\n"
    )


def test_explicit_imports_selects_used_imports_and_assignment_names():
    assert explicit_imports(
        test_code=(
            "from src.calc import *\n"
            "\n"
            "\n"
            "def test_a():\n"
            "    assert Path('x') and os.sep and size == 0\n"
        ),
        module_name="src.calc",
        module_source=(
            "import os\n"
            "from pathlib import Path\n"
            "\n"
            "LIMIT = 3\n"
            "size: int = 0\n"
            "\n"
            "\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "\n"
            "\n"
            "class Cart:\n"
            "    pass\n"
        ),
    ) == (
        "from src.calc import Path, os, size\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert Path('x') and os.sep and size == 0\n"
    )


def test_explicit_imports_removes_star_import_when_test_name_is_not_in_module():
    assert explicit_imports(
        test_code=(
            "from src.calc import *\n"
            "\n"
            "\n"
            "def test_a():\n"
            "    assert missing() == 1\n"
        ),
        module_name="src.calc",
        module_source=(
            "import os\n"
            "from pathlib import Path\n"
            "\n"
            "LIMIT = 3\n"
            "size: int = 0\n"
            "\n"
            "\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "\n"
            "\n"
            "class Cart:\n"
            "    pass\n"
        ),
    ) == "\n\ndef test_a():\n    assert missing() == 1\n"


def test_explicit_imports_leaves_existing_explicit_import_unchanged():
    assert explicit_imports(
        test_code="from src.calc import add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n",
        module_name="src.calc",
        module_source="def add(a, b):\n    return a + b\n",
    ) == "from src.calc import add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n"


def test_explicit_imports_leaves_unrelated_star_import_unchanged():
    test_code = (
        "from src.other import *\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert add(1, 2) == 3\n"
    )

    assert explicit_imports(
        test_code=test_code,
        module_name="src.calc",
        module_source="def add(a, b):\n    return a + b\n",
    ) == test_code


def test_explicit_imports_leaves_nested_star_import_unchanged():
    test_code = (
        "if True:\n"
        "    from src.calc import *\n"
        "\n"
        "\n"
        "def test_a():\n"
        "    assert add(1, 2) == 3\n"
    )

    assert explicit_imports(
        test_code=test_code,
        module_name="src.calc",
        module_source="def add(a, b):\n    return a + b\n",
    ) == test_code


def test_explicit_imports_leaves_unparseable_test_code_unchanged():
    test_code = "from src.calc import *\n\n\ndef test_a(:\n"

    assert explicit_imports(
        test_code=test_code,
        module_name="src.calc",
        module_source="def add(a, b):\n    return a + b\n",
    ) == "from src.calc import *\n\n\ndef test_a(:\n"


def test_explicit_imports_leaves_unparseable_module_source_unchanged():
    test_code = "from src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n"

    assert explicit_imports(
        test_code=test_code,
        module_name="src.calc",
        module_source="def add(a, b:\n",
    ) == "from src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n"


# --- Hand-written: cases outside the spec's examples ---


def test_lint_prompt_caps_at_20_by_default():
    # ACE gave max_items a None default: no cap at all.
    findings = [{"line": n, "code": "E501", "message": "Line too long"} for n in range(1, 22)]

    assert inspect.signature(lint_prompt).parameters["max_items"].default == 20
    assert lint_prompt(findings=findings).endswith("- line 20: E501 Line too long\n- ... and 1 more")


def test_a_private_module_name_the_test_uses_is_imported():
    # ACE dropped names starting with "_" and honoured __all__.
    module = "__all__ = ['add']\n\n\ndef add(a, b):\n    return a + b\n\n\ndef _helper():\n    return 1\n"
    test = "from src.calc import *\n\n\ndef test_a():\n    assert _helper() == 1\n"

    assert explicit_imports(test_code=test, module_name="src.calc", module_source=module) == (
        "from src.calc import _helper\n\n\ndef test_a():\n    assert _helper() == 1\n"
    )


def test_a_name_the_test_file_imports_itself_is_not_imported_again():
    # ACE ignored the test file's own top-level bindings, so this gave
    # "from src.calc import Path" beside "from pathlib import Path" (F811).
    module = "from pathlib import Path\n\n\ndef add(a, b):\n    return a + b\n"
    test = "from pathlib import Path\n\nfrom src.calc import *\n\n\ndef test_a():\n    assert add(1, 2) and Path('x')\n"

    assert explicit_imports(test_code=test, module_name="src.calc", module_source=module) == (
        "from pathlib import Path\n\nfrom src.calc import add\n\n\ndef test_a():\n    assert add(1, 2) and Path('x')\n"
    )


def test_except_and_match_names_are_bindings():
    module = "err = 1\ncase = 2\n\n\ndef add(a, b):\n    return a + b\n"
    test = (
        "from src.calc import *\n\n\ndef test_a():\n    try:\n        add(1, 2)\n"
        "    except TypeError as err:\n        assert err\n    match add(1, 2):\n"
        "        case 3 as case:\n            assert case\n"
    )

    assert explicit_imports(test_code=test, module_name="src.calc", module_source=module).startswith(
        "from src.calc import add\n"
    )
