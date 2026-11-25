# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

from acezero.cli.module_status_store import (
    MODULE_STATUS_RELPATH,
    load_module_status,
    save_module_status,
)


def test_saves_and_loads_status_when_ace_directory_is_missing(tmp_path):
    project_root = tmp_path
    assert not (project_root / ".ace").exists()

    save_module_status(project_root, {"db": "built", "api": "failed"})

    assert (project_root / ".ace" / "module_status.json").exists()
    assert MODULE_STATUS_RELPATH == Path(".ace") / "module_status.json"
    assert load_module_status(project_root) == {"api": "failed", "db": "built"}


def test_loads_empty_for_missing_malformed_non_object_and_directory_status_files(tmp_path):
    status_path = tmp_path / ".ace" / "module_status.json"
    assert load_module_status(tmp_path) == {}

    status_path.parent.mkdir(parents=True)
    results = []
    for contents in ("{not json", "[1, 2]", '"built"'):
        status_path.write_text(contents)
        results.append(load_module_status(tmp_path))

    status_path.unlink()
    status_path.mkdir()
    results.append(load_module_status(tmp_path))

    assert results == [{}, {}, {}, {}]


def test_saves_sorted_indented_json_and_replaces_previous_status(tmp_path):
    status_path = tmp_path / ".ace" / "module_status.json"

    save_module_status(tmp_path, {"web": "built", "core": "failed"})
    assert status_path.read_text() == '{\n  "core": "failed",\n  "web": "built"\n}'

    save_module_status(tmp_path, {"core": "built"})
    assert status_path.read_text() == '{\n  "core": "built"\n}'


def test_warns_once_with_exception_when_ace_path_is_a_plain_file(tmp_path, caplog):
    import logging

    logger_name = "acezero.cli.module_status_store"
    (tmp_path / ".ace").write_text("not a directory")
    caplog.set_level(logging.WARNING, logger=logger_name)

    result = save_module_status(tmp_path, {"db": "built"})

    assert result is None
    warnings = [
        record
        for record in caplog.records
        if record.name == logger_name and record.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "failed to persist module status" in warnings[0].getMessage()
    assert warnings[0].exc_info is not None
