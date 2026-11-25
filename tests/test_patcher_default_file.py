# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

from acezero.utils.patcher import apply_multi_file_patch


def test_unmarked_search_replace_block_applies_to_default_file_in_multi_file_mode(tmp_path: Path):
    files = {
        "src/a.py": "def f():\n    return 1\n",
        "src/b.py": "X = 1\n",
    }
    unmarked_patch = (
        "<<<<<<< SEARCH\n"
        "    return 1\n"
        "=======\n"
        "    return 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, unmarked_patch, default_file="src/a.py")

    assert result.success is True
    assert "return 2" in result.patched["src/a.py"]
    assert result.patched["src/b.py"] == "X = 1\n"
    assert result.blocks_applied == 1


def test_unmarked_block_without_default_file_reports_missing_file_sections_error(tmp_path: Path):
    files = {
        "src/a.py": "def f():\n    return 1\n",
        "src/b.py": "X = 1\n",
    }
    unmarked_patch = (
        "<<<<<<< SEARCH\n"
        "    return 1\n"
        "=======\n"
        "    return 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, unmarked_patch)

    assert result.success is False
    assert "no '### FILE: <name>' sections" in result.error


def test_unmarked_block_with_default_file_absent_from_files_errors_naming_that_path(tmp_path: Path):
    files = {
        "src/a.py": "def f():\n    return 1\n",
        "src/b.py": "X = 1\n",
    }
    unmarked_patch = (
        "<<<<<<< SEARCH\n"
        "    return 1\n"
        "=======\n"
        "    return 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, unmarked_patch, default_file="src/c.py")

    assert result.success is False
    assert result.error
    assert "src/c.py" in result.error


def test_prose_without_search_replace_blocks_fails_even_with_default_file(tmp_path: Path):
    files = {
        "src/a.py": "def f():\n    return 1\n",
        "src/b.py": "X = 1\n",
    }
    prose_response = "I could not produce a patch."

    result = apply_multi_file_patch(files, prose_response, default_file="src/a.py")

    assert result.success is False


def test_marked_block_for_src_b_ignores_default_file_and_leaves_src_a_untouched(tmp_path: Path):
    files = {
        "src/a.py": "def f():\n    return 1\n",
        "src/b.py": "X = 1\n",
    }
    marked_patch = (
        "### FILE: src/b.py\n"
        "<<<<<<< SEARCH\n"
        "X = 1\n"
        "=======\n"
        "X = 2\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, marked_patch, default_file="src/a.py")

    assert result.success is True
    assert "X = 2" in result.patched["src/b.py"]
    assert "return 1" in result.patched["src/a.py"]


def test_unmarked_block_default_file_syntax_error_yields_unsuccessful_result(tmp_path: Path):
    files = {
        "src/a.py": "def f():\n    return 1\n",
        "src/b.py": "X = 1\n",
    }
    syntax_error_patch = (
        "<<<<<<< SEARCH\n"
        "    return 1\n"
        "=======\n"
        "    return (\n"
        ">>>>>>> REPLACE\n"
    )

    result = apply_multi_file_patch(files, syntax_error_patch, default_file="src/a.py")

    assert result.success is False
