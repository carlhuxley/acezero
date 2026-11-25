# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for features/license_header_stamp.feature."""

from types import SimpleNamespace

import pytest

from acezero.cli.config import ProjectConfig
from acezero.cli.main import _finish_build_files
from acezero.utils.license_header import has_header, should_stamp, stamp, validate_header

HEADER = ["# A", "# B"]


def test_validate_header_accepts_2025_spdx_copyright_and_apache_lines():
    result = validate_header(
        [
            "# SPDX-FileCopyrightText: 2025 X",
            "# SPDX-License-Identifier: Apache-2.0",
        ]
    )

    assert isinstance(result, list) and result == []


def test_validate_header_reports_invalid_input_and_line_problems_in_order():
    assert validate_header("# x") == ["license_header must be a list of strings"]
    assert validate_header([]) == ["license_header is empty"]
    assert validate_header(["# ok", "no hash", "# two\nlines"]) == [
        "license_header line 2 must start with '#'",
        "license_header line 3 must be one line",
    ]


def test_validate_header_rejects_a_tuple_containing_a_non_string():
    assert validate_header(("# ok", 3)) == ["license_header must be a list of strings"]


def test_has_header_skips_shebang_and_encoding_and_requires_the_full_header():
    header = ["# A", "# B"]

    assert (
        has_header(
            "#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n# A  \n# B\nx = 1\n",
            header,
        )
        is True
    )
    assert has_header("# A\nx = 1\n", header) is False
    assert has_header("# A\n", header) is False


def test_stamp_inserts_header_after_shebang_before_import():
    assert (
        stamp(
            "#!/usr/bin/env python\nimport os\n",
            ["# A", "# B"],
        )
        == "#!/usr/bin/env python\n# A\n# B\n\nimport os\n"
    )


def test_stamp_is_idempotent_and_stamps_whitespace_only_source():
    header = ["# A", "# B"]
    source = "x = 1\n"
    stamped = stamp(source, header)

    assert stamped == "# A\n# B\n\nx = 1\n"
    assert stamp(stamped, header) == stamped
    assert stamp("  \n", header) == "# A\n# B\n"


def test_should_stamp_only_new_or_previously_headered_python_files():
    header = ["# A", "# B"]

    assert should_stamp("acezero/new.py", None, "x = 1\n", header) is True
    assert should_stamp("acezero/kept.py", "# A\n# B\n\nx = 1\n", "x = 2\n", header) is True
    assert should_stamp("acezero/theirs.py", "x = 1\n", "x = 2\n", header) is False
    assert should_stamp("acezero/done.py", None, "# A\n# B\n\nx = 1\n", header) is False
    assert should_stamp("acezero/gone.py", "x = 1\n", None, header) is False
    assert should_stamp("web/app.ts", None, "let x = 1\n", header) is False


def test_project_config_loads_license_header_and_defaults_missing_header_to_none(tmp_path):
    with_header = tmp_path / "with-header" / ".ace" / "config.yaml"
    with_header.parent.mkdir(parents=True, exist_ok=True)
    with_header.write_text('license_header:\n  - "# A"\n  - "# B"\n')

    without_header = tmp_path / "without-header" / ".ace" / "config.yaml"
    without_header.parent.mkdir(parents=True, exist_ok=True)
    without_header.write_text("{}\n")

    assert ProjectConfig.load(with_header.parent.parent).license_header == ["# A", "# B"]
    assert ProjectConfig.load(without_header.parent.parent).license_header is None


def test_project_config_rejects_license_header_line_without_hash(tmp_path):
    config_path = tmp_path / ".ace" / "config.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text('license_header:\n  - "no hash"\n')

    with pytest.raises(ValueError) as exc_info:
        ProjectConfig.load(tmp_path)

    assert str(exc_info.value) == "license_header: license_header line 1 must start with '#'"


def test_a_code_line_mentioning_encoding_is_not_an_encoding_line():
    """[R2]/[R3], added in review: only comments are encoding lines."""
    source = 'data = open("x", encoding="utf-8").read()\n'
    assert not has_header(source, HEADER)
    assert stamp(source, HEADER) == "# A\n# B\n\n" + source


def _project(tmp_path, *files):
    """Files the build left, as {snapshot key: Path}, like ace tdd's snapshot_files."""
    snapshot_files = {}
    for key, text in files:
        path = tmp_path / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        snapshot_files[key] = path
    build_paths = (tmp_path / "tests" / "test_none.py", tmp_path / "src" / "none.py")
    return snapshot_files, build_paths


def _config(tmp_path, header):
    return SimpleNamespace(project_root=tmp_path, license_header=header)


def test_the_end_of_a_build_stamps_the_files_it_created_even_without_ruff(tmp_path):
    """[R6], scenario 10: its build cycle failed (PATCH_APPLY_FAILED) and
    the test was rolled back; written by hand. tests/conftest.py turns ruff
    off, so _finish_build_files returns None after stamping."""
    files, build_paths = _project(tmp_path, ("src/new.py", "x = 1\n"), ("src/theirs.py", "y = 2\n"))

    result = _finish_build_files(
        _config(tmp_path, HEADER),
        build_paths,
        files,
        before={"src/new.py": None, "src/theirs.py": "y = 1\n"},
    )

    assert result is None
    assert files["src/new.py"].read_text() == "# A\n# B\n\nx = 1\n"
    assert files["src/theirs.py"].read_text() == "y = 2\n"


def test_without_a_header_or_a_before_nothing_is_stamped(tmp_path):
    """[R7]"""
    files, build_paths = _project(tmp_path, ("src/new.py", "x = 1\n"))

    _finish_build_files(_config(tmp_path, None), build_paths, files, before={"src/new.py": None})
    assert files["src/new.py"].read_text() == "x = 1\n"

    _finish_build_files(_config(tmp_path, HEADER), build_paths, files, before=None)
    assert files["src/new.py"].read_text() == "x = 1\n"


def test_the_number_of_stamped_files_is_printed(tmp_path, capsys):
    """[R8]"""
    files, build_paths = _project(
        tmp_path, ("src/first.py", "x = 1\n"), ("tests/test_first.py", "y = 2\n")
    )
    before = {"src/first.py": None, "tests/test_first.py": None}

    _finish_build_files(_config(tmp_path, HEADER), build_paths, files, before=before)
    assert "  Licence header: stamped 2 file(s)" in capsys.readouterr().out

    _finish_build_files(_config(tmp_path, HEADER), build_paths, files, before=before)
    assert "Licence header" not in capsys.readouterr().out
