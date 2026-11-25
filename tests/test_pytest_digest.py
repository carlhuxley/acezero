# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for failure_digest (features/pytest_failure_digest.feature)."""

from acezero.utils.pytest_digest import failure_digest


def test_failure_digest_extracts_failure_blocks_before_warning_summary():
    output = (
        "test_x.py::test_ok PASSED\n"
        "=================================== FAILURES ===================================\n"
        "_________________________________ test_strips __________________________________\n"
        "test_x.py:9: in test_strips\n"
        "    assert result == \"hi-there\"\n"
        "E   AssertionError: assert 'hi,-there!' == 'hi-there'\n"
        "E\n"
        "E     - hi-there\n"
        "__________________________________ test_boom ___________________________________\n"
        "test_x.py:11: in test_boom\n"
        "    {}[\"missing\"]\n"
        "E   KeyError: 'missing'\n"
        "=============================== warnings summary ===============================\n"
        "test_x.py::test_ok\n"
        "  test_x.py:4: DeprecationWarning: old api\n"
        "E   not a failure line\n"
        "=========================== short test summary info ============================\n"
        "FAILED test_x.py::test_strips - AssertionError: assert 'hi,-there!' == 'hi-th...\n"
        "=================== 2 failed, 1 passed, 2 warnings in 0.02s ===================="
    )

    assert failure_digest(output, limit=500) == (
        "test_strips (test_x.py:9)\n"
        "E   AssertionError: assert 'hi,-there!' == 'hi-there'\n"
        "E     - hi-there\n"
        "test_boom (test_x.py:11)\n"
        "E   KeyError: 'missing'\n"
        "2 failed, 1 passed, 2 warnings in 0.02s"
    )


def test_failure_digest_extracts_import_collection_error_from_errors_section():
    output = (
        "==================================== ERRORS ====================================\n"
        "__________________________ ERROR collecting test_y.py __________________________\n"
        "Traceback:\n"
        "/usr/lib/python3.12/importlib/__init__.py:90: in import_module\n"
        "    return _bootstrap._gcd_import(name[level:], package, level)\n"
        "test_y.py:1: in <module>\n"
        "    from slugify_nope import slugify\n"
        "E   ModuleNotFoundError: No module named 'slugify_nope'\n"
        "=========================== short test summary info ============================\n"
        "ERROR test_y.py\n"
        "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
        "=============================== 1 error in 0.09s ==============================="
    )

    assert failure_digest(output, limit=500) == (
        "ERROR collecting test_y.py (test_y.py:1)\n"
        "E   ModuleNotFoundError: No module named 'slugify_nope'\n"
        "1 error in 0.09s"
    )


def test_failure_digest_includes_blocks_without_locations():
    output = (
        "=================================== FAILURES ===================================\n"
        "___________________________________ test_a ____________________________________\n"
        "something went wrong\n"
        "___________________________________ test_b ____________________________________\n"
        "E   ValueError: bad\n"
        "================================ 2 failed in 0.01s ============================="
    )

    assert failure_digest(output, limit=500) == (
        "test_a\n"
        "test_b\n"
        "E   ValueError: bad\n"
        "2 failed in 0.01s"
    )


def test_failure_digest_truncates_long_block_before_preserving_summary():
    output = (
        "=================================== FAILURES ===================================\n"
        "__________________________ test_long __________________________\n"
        + "E   assert 1234567890 == 0\n" * 40
        + "================ 1 failed in 0.50s ================"
    )

    digest = failure_digest(output, limit=200)

    assert len(digest) == 200
    assert digest.startswith("test_long\nE   assert 1234567890 == 0")
    assert digest.endswith("…\n1 failed in 0.50s")


def test_failure_digest_truncates_long_block_without_summary_at_limit():
    output = (
        "=================================== FAILURES ===================================\n"
        "__________________________ test_long __________________________\n"
        + "E   assert 1234567890 == 0\n" * 40
    )
    uncut_digest = "test_long\n" + "E   assert 1234567890 == 0\n" * 40

    assert failure_digest(output, limit=200) == uncut_digest[:199] + "…"


def test_failure_digest_preserves_outputs_without_failure_blocks():
    short_output = "1 failed: assert 0 == 4"
    long_output = "y" * 600 + " 1 failed"
    heading_only_output = "=================================== FAILURES ==================================="

    assert failure_digest(short_output, limit=500) == "1 failed: assert 0 == 4"
    assert failure_digest(long_output, limit=500) == long_output[-500:]
    assert failure_digest(heading_only_output, limit=500) == heading_only_output


def test_a_traceback_line_starting_with_e_is_not_an_e_line():
    """[R2], added in review: the location is looked for before the first
    "E " line; a traceback line like "Exception ..." does not end it."""
    output = (
        "=== FAILURES ===\n"
        "___ test_a ___\n"
        "Exception raised while calling helper:\n"
        "test_a.py:3: in test_a\n"
        "E   ValueError: bad\n"
        "=== 1 failed in 0.01s ===\n"
    )
    assert failure_digest(output, 500) == "test_a (test_a.py:3)\nE   ValueError: bad\n1 failed in 0.01s"


def test_failure_digest_keeps_failing_frame_locals_in_block_order():
    output = (
        "=================================== FAILURES ===================================\n"
        "____________________________________ test_a ____________________________________\n"
        "test_x.py:7: in test_a\n"
        "    report(MagicMock())\n"
        "test_x.py:5: in report\n"
        "    assert err is None, \"check should pass\"\n"
        "E   AssertionError: check should pass\n"
        "E   assert <MagicMock name='mock.pre_build_error' id='1364'> is None\n"
        "        count      = 3\n"
        "        err        = <MagicMock name='mock.pre_build_error' id='1364'>\n"
        "        result     = <MagicMock id='1363'>\n"
        "____________________________________ test_b ____________________________________\n"
        "test_y.py:4: in test_b\n"
        "    assert x[\"k\"] == 2\n"
        "E   assert 1 == 2\n"
        "        a_very_long_local_name = [0, 1, 2, 3, 4, 5, ...]\n"
        "        x          = {'k': 1}\n"
        "    not a local, only 4 spaces = 1\n"
        "=========================== short test summary info ============================\n"
        "FAILED test_x.py::test_a - AssertionError: check should pass\n"
        "============================== 2 failed in 0.05s ==============================="
    )

    assert failure_digest(output, limit=2000) == (
        "test_a (test_x.py:5)\n"
        "E   AssertionError: check should pass\n"
        "E   assert <MagicMock name='mock.pre_build_error' id='1364'> is None\n"
        "        count      = 3\n"
        "        err        = <MagicMock name='mock.pre_build_error' id='1364'>\n"
        "        result     = <MagicMock id='1363'>\n"
        "test_b (test_y.py:4)\n"
        "E   assert 1 == 2\n"
        "        a_very_long_local_name = [0, 1, 2, 3, 4, 5, ...]\n"
        "        x          = {'k': 1}\n"
        "2 failed in 0.05s"
    )


def test_failure_digest_drops_last_locals_first_to_fit_tight_limits():
    output = (
        "=================================== FAILURES ===================================\n"
        "____________________________________ test_a ____________________________________\n"
        "test_x.py:5: in test_a\n"
        "    assert value == 2\n"
        "E   assert 1 == 2\n"
        "        first      = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n"
        "        second     = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'\n"
        "        third      = 'ccccccccccccccccccccccccccccccccccccc'\n"
        "============================== 1 failed in 0.01s ==============================="
    )

    assert failure_digest(output, limit=150) == (
        "test_a (test_x.py:5)\n"
        "E   assert 1 == 2\n"
        "        first      = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n"
        "1 failed in 0.01s"
    )
    assert failure_digest(output, limit=56) == (
        "test_a (test_x.py:5)\n"
        "E   assert 1 == 2\n"
        "1 failed in 0.01s"
    )


def test_failure_digest_omits_bare_e_line_while_preserving_locals():
    output = (
        "=================================== FAILURES ===================================\n"
        "____________________________________ test_a ____________________________________\n"
        "test_x.py:3: in test_a\n"
        "    assert f() == {'a': 1}\n"
        "E   AssertionError: assert {} == {'a': 1}\n"
        "E   \n"
        "E     Right contains 1 more item\n"
        "        x          = 5\n"
        "============================== 1 failed in 0.01s ==============================="
    )

    assert failure_digest(output, limit=2000) == (
        "test_a (test_x.py:3)\n"
        "E   AssertionError: assert {} == {'a': 1}\n"
        "E     Right contains 1 more item\n"
        "        x          = 5\n"
        "1 failed in 0.01s"
    )
