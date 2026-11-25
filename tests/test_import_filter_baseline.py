# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.agents.import_filter import ForbiddenImportError, ImportFilter


def test_baseline_does_not_allow_new_blocked_import():
    baseline = "import shutil\n"
    code = "import shutil\nimport subprocess\n"

    with pytest.raises(ForbiddenImportError, match="subprocess"):
        ImportFilter().check(code, baseline=baseline)


def test_baseline_import_shutil_is_allowed_in_candidate():
    baseline = (
        "import shutil\n"
        "\n"
        "def podman_available():\n"
        "    return shutil.which('podman') is not None\n"
    )
    code = "import shutil\nimport pytest\n\nx = shutil.which('podman')\n"

    ImportFilter().check(code, baseline=baseline)


@pytest.mark.parametrize(
    "baseline",
    [
        "import subprocess",
        "import subprocess as sp",
        "from subprocess import PIPE",
        "def f():\n    import subprocess\n",
    ],
)
def test_baseline_subprocess_import_forms_are_allowed(baseline):
    ImportFilter().check(
        "import subprocess\nfrom subprocess import run\n",
        baseline=baseline,
    )


def test_shutil_import_without_baseline_is_rejected():
    with pytest.raises(ForbiddenImportError, match="shutil"):
        ImportFilter().check("import shutil")


def test_unparseable_baseline_does_not_allow_new_shutil_import():
    baseline = "def broken(:\n"

    with pytest.raises(ForbiddenImportError, match="shutil"):
        ImportFilter().check("import shutil\n", baseline=baseline)


def test_blocked_module_access_through_pathlib_is_rejected():
    with pytest.raises(
        ForbiddenImportError,
        match=r"Forbidden module access: \.os",
    ):
        ImportFilter().check(
            "import pathlib\n\nvalue = pathlib.os.environ.get('X')\n"
        )


def test_pathlib_os_access_has_exact_forbidden_module_message():
    with pytest.raises(ForbiddenImportError) as exc_info:
        ImportFilter().check(
            "import pathlib\n\nvalue = pathlib.os.environ.get('X')\n"
        )

    assert str(exc_info.value) == "Forbidden module access: .os"


def test_blocked_module_attribute_access_through_json_is_rejected():
    with pytest.raises(ForbiddenImportError, match="subprocess"):
        ImportFilter().check("import json\n\njson.subprocess.run(['ls'])\n")


def test_baseline_os_allows_indirect_pathlib_os_access():
    baseline = "import os\n"
    code = "import pathlib\n\nvalue = pathlib.os.system('x')\n"

    ImportFilter().check(code, baseline=baseline)


def test_pathlib_path_parent_name_access_is_allowed():
    ImportFilter().check("import pathlib\n\np = pathlib.Path('.').parent.name\n")


def test_os_environment_access_is_allowed():
    ImportFilter().check(
        "import os\nurl = os.environ.get('AUDIT_DATABASE_URL')"
    )


def test_os_popen_is_rejected_with_exact_forbidden_attribute_message():
    with pytest.raises(ForbiddenImportError) as exc_info:
        ImportFilter().check("import os\nos.popen('ls')")

    assert str(exc_info.value) == "Forbidden os attribute: os.popen"


def test_bare_os_reference_via_getattr_is_rejected_with_exact_message():
    with pytest.raises(ForbiddenImportError) as exc_info:
        ImportFilter().check("import os\nfn = getattr(os, 'sys' + 'tem')\n")

    assert str(exc_info.value) == "Forbidden os usage: bare reference to os"


def test_from_os_import_environ_and_getenv_is_allowed():
    ImportFilter().check("from os import environ, getenv")


def test_dynamic_import_of_os_is_rejected():
    with pytest.raises(ForbiddenImportError, match="os"):
        ImportFilter().check("mod = __import__('os')\nmod.environ.get('X')\n")


def test_baseline_os_allows_existing_process_control_and_directory_access():
    baseline = "import os\n\ndef run():\n    os.system('ls')\n"
    code = (
        "import os\n"
        "\n"
        "def run():\n"
        "    os.system('ls')\n"
        "    os.listdir('.')\n"
    )

    ImportFilter().check(code, baseline=baseline)


def test_safe_os_attrs_exports_the_specified_allowlist():
    from acezero.agents.import_filter import SAFE_OS_ATTRS

    assert SAFE_OS_ATTRS == frozenset(
        {
            "environ",
            "getenv",
            "path",
            "sep",
            "pathsep",
            "linesep",
            "fspath",
            "PathLike",
        }
    )

# Every row of the feature's Scenario Outlines (ACE's build tested one row each).
@pytest.mark.parametrize("code", [
    "import os\nurl = os.environ.get('AUDIT_DATABASE_URL')",
    "import os\nos.environ['X'] = '1'",
    "import os\nhome = os.getenv('HOME', '')",
    "import os.path\np = os.path.join('a', 'b')",
    "import os as o\nparts = 'a:b'.split(o.pathsep)",
    "import os\np = os.fspath(x)",
    "import os",
    "import os.path as p\nq = p.join('a', 'b')",
])
def test_safe_os_usage_is_allowed(code):
    ImportFilter().check(code)


@pytest.mark.parametrize("code, message", [
    ("import os\nos.system('ls')", "Forbidden os attribute: os.system"),
    ("import os\nos.popen('ls')", "Forbidden os attribute: os.popen"),
    ("import os\nos.listdir('.')", "Forbidden os attribute: os.listdir"),
    ("import os as o\no.kill(1, 9)", "Forbidden os attribute: os.kill"),
    ("import os\nos.environ.get('X')\nos.fork()", "Forbidden os attribute: os.fork"),
    ("import os.path\nos.system('x')", "Forbidden os attribute: os.system"),
])
def test_other_os_attributes_are_rejected(code, message):
    with pytest.raises(ForbiddenImportError) as exc:
        ImportFilter().check(code)
    assert str(exc.value) == message


@pytest.mark.parametrize("code", [
    "from os import environ, getenv",
    "from os import sep, pathsep, linesep, fspath, PathLike, path",
    "from os.path import join, dirname",
])
def test_from_os_safe_names_are_allowed(code):
    ImportFilter().check(code)


@pytest.mark.parametrize("code, message", [
    ("from os import system", "Forbidden import: from os import system"),
    ("from os import environ, execv", "Forbidden import: from os import execv"),
    ("from os import *", "Forbidden import: from os import *"),
])
def test_from_os_unsafe_names_are_rejected(code, message):
    with pytest.raises(ForbiddenImportError) as exc:
        ImportFilter().check(code)
    assert str(exc.value) == message


def test_baseline_os_also_allows_bare_references():
    ImportFilter().check("import os\nfn = getattr(os, 'system')\n", baseline="import os\n")


def test_os_rules_do_not_apply_when_os_is_not_blocklisted():
    ImportFilter(blocklist=["requests"]).check("import os\nos.system('x')\nfn = getattr(os, 'y')")
