# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Which proposed delta bullets the playbook actually added.

Core: TDDCycleRunner._learn uses it after Curator.apply_updates, and the
a curator mode plugin's learning gate can use it too.
"""
from collections import Counter


def applied_deltas(playbook_manager, playbook_id, delta_bullets, applied_ids) -> list:
    """The proposed delta bullets that apply_updates actually added.

    apply_delta skips redundant bullets and ones a full section can't make
    room for, and apply_updates only returns the ids it added. Each delta is
    matched to an added bullet by content, at most once.
    """
    ids = set(applied_ids)
    added = Counter(
        b.content for b in playbook_manager.get_all_bullets(playbook_id) if b.id in ids
    )
    applied = []
    for delta in delta_bullets:
        if added[delta.content] > 0:
            added[delta.content] -= 1
            applied.append(delta)
    return applied
