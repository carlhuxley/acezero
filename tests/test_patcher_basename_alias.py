# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.patcher import apply_multi_file_patch


def test_basename_marker_resolves_to_unique_full_key_for_gate():
    files = {
        "acezero/agents/runner.py": "def run():\n    return 1\n",
        "acezero/core/curator/gate.py": "X = 1\n",
    }
    patch_text = (
        "### FILE: gate.py\n"
        "<<<<<<< SEARCH\n"
        "X = 1\n"
        "=======\n"
        "X = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is True
    assert "X = 2" in result.patched["acezero/core/curator/gate.py"]
    assert "gate.py" not in result.patched


def test_ambiguous_basename_marker_error_names_every_candidate_key():
    files = {
        "src/a/module.py": "A = 1\n",
        "src/b/module.py": "B = 1\n",
    }
    patch_text = (
        "### FILE: module.py\n"
        "<<<<<<< SEARCH\n"
        "A = 1\n"
        "=======\n"
        "A = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is False
    assert isinstance(result.error, str)
    assert len(result.error) > 0
    candidates = [key for key in files if key.endswith("/module.py")]
    assert len(candidates) == 2
    for key in candidates:
        assert key in result.error


def test_exact_full_key_marker_patches_gate_without_alias():
    files = {
        "acezero/agents/runner.py": "def run():\n    return 1\n",
        "acezero/core/curator/gate.py": "X = 1\n",
    }
    patch_text = (
        "### FILE: acezero/core/curator/gate.py\n"
        "<<<<<<< SEARCH\n"
        "X = 1\n"
        "=======\n"
        "X = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is True
    assert "X = 2" in result.patched["acezero/core/curator/gate.py"]


# NOTE: This test asserts the same behavior as
# test_ambiguous_basename_marker_error_names_every_candidate_key above
# (same files, same patch, same error-candidate assertions). It is kept
# under a unique name as requested, but it adds no new coverage and will
# pass or fail together with that test.
def test_bare_basename_marker_error_lists_both_module_py_candidates():
    files = {
        "src/a/module.py": "A = 1\n",
        "src/b/module.py": "B = 1\n",
    }
    patch_text = (
        "### FILE: module.py\n"
        "<<<<<<< SEARCH\n"
        "A = 1\n"
        "=======\n"
        "A = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is False
    assert isinstance(result.error, str)
    assert "src/a/module.py" in result.error
    assert "src/b/module.py" in result.error


def test_basename_and_full_key_sections_merge_into_single_file_blocks():
    files = {
        "acezero/agents/runner.py": "def run():\n    return 1\n",
        "acezero/core/curator/gate.py": "X = 1\n",
    }
    patch_text = (
        "### FILE: acezero/agents/runner.py\n"
        "<<<<<<< SEARCH\n"
        "    return 1\n"
        "=======\n"
        "    return 2\n"
        ">>>>>>> REPLACE\n"
        "### FILE: runner.py\n"
        "<<<<<<< SEARCH\n"
        "def run():\n"
        "=======\n"
        "def run() -> int:\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is True
    patched_runner = result.patched["acezero/agents/runner.py"]
    assert "def run() -> int:" in patched_runner
    assert "return 2" in patched_runner
    assert result.blocks_applied == 2


def test_unknown_file_marker_matching_no_target_basename_is_rejected():
    files = {
        "acezero/agents/runner.py": "def run():\n    return 1\n",
        "acezero/core/curator/gate.py": "X = 1\n",
    }
    patch_text = (
        "### FILE: unknown.py\n"
        "<<<<<<< SEARCH\n"
        "X = 1\n"
        "=======\n"
        "X = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, patch_text)

    assert result.success is False
    assert isinstance(result.error, str)
    assert "not in the target set" in result.error
