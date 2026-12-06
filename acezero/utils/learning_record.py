# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Path selection for learning records."""

from pathlib import Path

from acezero.config.paths import ace_home


def record_dir(
    project_root: Path,
    record_name: str,
    *,
    mode: str = "project",
    playbook_id: str | None = None,
    home: Path | None = None,
) -> Path:
    """Return the directory for a learning record."""
    valid_record_names = ("ingest", "directives")
    if record_name not in valid_record_names:
        raise ValueError(
            f"learning record kind must be one of {valid_record_names}, got {record_name!r}"
        )
    if mode == "project":
        return project_root / ".ace" / record_name
    if mode == "home":
        if not playbook_id:
            raise ValueError("learning_record: home needs a playbook_id")
        home_dir = home if home is not None else Path(ace_home())
        return home_dir / "learning" / playbook_id / record_name
    raise ValueError(
        f"learning_record must be one of ('project', 'home'), got {mode!r}"
    )


def resolve_directive(
    directive_path: Path,
    project_root: Path,
    *,
    mode: str = "project",
    playbook_id: str | None = None,
    home: Path | None = None,
) -> Path:
    """Return the path for a directive in the selected directives record directory."""
    directives_dir = record_dir(
        project_root,
        "directives",
        mode=mode,
        playbook_id=playbook_id,
        home=home,
    )
    if directive_path.is_absolute():
        return directive_path
    is_home_relative_filename = (
        directive_path.parent == Path(".")
        and directive_path.name not in ("", ".", "..")
    )
    if mode == "home" and is_home_relative_filename:
        return directives_dir / directive_path
    return project_root / directive_path
