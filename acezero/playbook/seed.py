# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The seed playbook: curated rules a new playbook starts from.

Spec: features/seed_playbook.feature. The seed file is added to ACEZero
by a reviewed commit; without one a new playbook starts empty. Callers:
acezero/cli/factory.py and acezero/cli/project_builder.py, through
open_playbook.
"""

from __future__ import annotations

import json
from pathlib import Path

from acezero.storage.schemas import DeltaBullet
from acezero.utils.curated_rules import CURATED_TAG
from acezero.utils.lesson_memory import REVIEWED_TAG

SEED_SCHEMA = "ace.seed_playbook/1"
SEED_PATH = Path(__file__).parent / "seed_rules.json"


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def load_seed(path: Path | None = None) -> list[DeltaBullet]:
    """Return the seed's bullets, tagged reviewed and curated; [] when there is no seed file."""
    path = Path(SEED_PATH if path is None else path)
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    schema = data.get("schema") if isinstance(data, dict) else None
    if schema != SEED_SCHEMA:
        raise ValueError(f"{path}: schema must be {SEED_SCHEMA!r}, got {schema!r}")
    bullets = []
    for index, bullet in enumerate(data.get("bullets") or []):
        if not isinstance(bullet, dict):
            raise ValueError(f"{path}: bullet {index} must be an object")
        for field in ("section", "content"):
            if not _nonempty_str(bullet.get(field)):
                raise ValueError(f"{path}: bullet {index}: {field} must be a non-empty string")
        bullets.append(DeltaBullet(
            section=bullet["section"],
            content=bullet["content"],
            tags=[REVIEWED_TAG, CURATED_TAG],
        ))
    return bullets


def open_playbook(manager, playbook_id: str, path: Path | None = None) -> int:
    """Make sure the playbook exists, seeding it only when new; return how many bullets the seed added."""
    if manager.get_playbook(playbook_id) is not None:
        return 0
    seed = load_seed(path)
    manager.get_or_create_playbook(playbook_id)
    if not seed:
        return 0
    return len(manager.apply_delta(playbook_id, seed, honour_tombstones=False))
