# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""missing_imports glue (features/missing_test_imports.feature, "Hand-written
after the build"): PythonLanguagePod.run_red gives RED's merged test file its
own imports before the star-import fallback, so a test never gets copy or a
sibling's helpers through the implementation (ACEZero #1).

Hand-written: ACE's sandbox cannot import the pod. Mocked worker and
orchestrator, as in tests/test_red_guard_wiring.py.
"""

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod, _sibling_modules

FIRST_RED = (
    "def test_decide():\n"
    "    p = make_policy()\n"
    "    assert copy.deepcopy(p) == p\n"
    "    assert decide(p) == 'DENY'\n"
)


def _spec(tmp_path, impl=None):
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "src" / "testkit.py").write_text("import copy\n\n\ndef make_policy():\n    return {}\n")
    impl_file = tmp_path / "src" / "policy.py"
    if impl is not None:
        impl_file.write_text(impl)
    return PodSpec(
        feature_requirement="decide",
        test_file=tmp_path / "tests" / "test_policy.py",
        implementation_file=impl_file,
        cycle_number=1,
    )


def _pod(tmp_path, reply):
    worker = MagicMock()
    worker.generate_test.return_value = reply
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="FAILED tests/test_policy.py::test_decide - NameError"
    )
    return PythonLanguagePod(worker, tmp_path, orchestrator), orchestrator


def test_first_red_test_gets_its_own_imports_not_a_star_import(tmp_path):
    # The implementation importing the helper and copy must not make the
    # test take them from it -- the failure ACEZero #1 reported.
    impl = "import copy\nfrom testkit import make_policy\n\n\ndef decide(p):\n    return 'DENY'\n"
    pod, orchestrator = _pod(tmp_path, FIRST_RED)
    spec = _spec(tmp_path, impl)

    result = pod.run_red(spec)

    expected = "import copy\nfrom policy import decide\nfrom testkit import make_policy\n" + FIRST_RED
    assert result.error is None
    assert orchestrator.pulse.call_args.args[0]["test_policy.py"] == expected
    assert spec.test_file.read_text() == expected


def test_a_name_no_module_defines_yet_is_left_to_the_star_import(tmp_path):
    """decide doesn't exist yet: GREEN will write it, and until then the
    fallback star import is what lets the test reach it. copy and the helper
    are still the test's own imports."""
    pod, orchestrator = _pod(tmp_path, FIRST_RED)
    spec = _spec(tmp_path)

    pod.run_red(spec)

    expected = "from policy import *\nimport copy\nfrom testkit import make_policy\n" + FIRST_RED
    assert orchestrator.pulse.call_args.args[0]["test_policy.py"] == expected


def test_a_name_still_missing_after_the_reply_is_imported_beside_its_own_imports(tmp_path):
    reply = "from policy import decide\n\n\n" + FIRST_RED
    pod, orchestrator = _pod(tmp_path, reply)
    spec = _spec(tmp_path)

    pod.run_red(spec)

    expected = "from policy import decide\nimport copy\nfrom testkit import make_policy\n\n\n" + FIRST_RED
    assert orchestrator.pulse.call_args.args[0]["test_policy.py"] == expected


def test_a_reply_with_a_star_import_is_left_to_the_fallback(tmp_path):
    reply = "from policy import *\n\n\n" + FIRST_RED
    pod, orchestrator = _pod(tmp_path, reply)
    spec = _spec(tmp_path)

    pod.run_red(spec)

    assert orchestrator.pulse.call_args.args[0]["test_policy.py"] == reply.rstrip("\n") + "\n"


def test_sibling_files_keys_become_importable_module_names():
    files = {
        "testkit.py": "a",
        "acezero/utils/red_guard.py": "b",
        "acezero/agents/__init__.py": "c",
        "tests/conftest.py": "d",
        "tests/__init__.py": "e",
    }

    assert _sibling_modules(files) == {
        "testkit": "a",
        "acezero.utils.red_guard": "b",
        "acezero.agents": "c",
    }


SPEC_WITH_IMPORTS = (
    "# Testing strategy: the test starts with\n"
    "#   import pkg.policy as policy_module\n"
    "#   from tools import make_policy\n"
    "Feature: decide\n"
)


def test_a_name_the_spec_imports_gets_the_spec_line_first(tmp_path):
    """Part 2: the spec's import lines win over a sibling that
    defines the same name (testkit.make_policy here), and give an alias
    no module defines its import instead of leaving it to GREEN."""
    impl = "def decide(p):\n    return 'DENY'\n"
    reply = (
        "def test_decide():\n"
        "    p = make_policy()\n"
        "    assert policy_module.decide(p) == 'DENY'\n"
    )
    pod, orchestrator = _pod(tmp_path, reply)
    spec = _spec(tmp_path, impl)
    spec.gherkin_context = SPEC_WITH_IMPORTS

    pod.run_red(spec)

    written = orchestrator.pulse.call_args.args[0]["test_policy.py"]
    # The star-import fallback still comes first: the test never imports
    # "policy" by that name.
    assert written == (
        "from policy import *\n"
        "import pkg.policy as policy_module\n"
        "from tools import make_policy\n" + reply
    )
    assert "from testkit import make_policy" not in written


def test_without_a_feature_file_nothing_changes(tmp_path):
    impl = "import copy\nfrom testkit import make_policy\n\n\ndef decide(p):\n    return 'DENY'\n"
    pod, orchestrator = _pod(tmp_path, FIRST_RED)
    spec = _spec(tmp_path, impl)
    assert spec.gherkin_context is None

    pod.run_red(spec)

    expected = "import copy\nfrom policy import decide\nfrom testkit import make_policy\n" + FIRST_RED
    assert orchestrator.pulse.call_args.args[0]["test_policy.py"] == expected
