# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/audit_chain_lock.feature: concurrent appends keep one hash chain.

Hand-written: acezero/audit/store.py needs sqlalchemy, which ACE's sandbox
lacks. Real SQLite files in tmp_path; the concurrency test runs separate
Python processes, as separate `ace` commands would.
"""

import sqlite3
import subprocess
import sys
import threading
import time
import uuid

from sqlalchemy import event

from acezero.audit.schemas import AuditEvent, AuditEventType
from acezero.audit.store import AuditStore


def _event(actor_id="w", i=0):
    return AuditEvent(
        event_id=str(uuid.uuid4()),
        event_type=AuditEventType.PATTERN_LEARNED,
        actor_type="system",
        actor_id=actor_id,
        payload={"i": i},
    )


def _store(tmp_path):
    db = tmp_path / "audit.db"
    store = AuditStore(f"sqlite:///{db}")
    store.create_tables()
    return store, db


def test_a_sqlite_append_starts_by_taking_the_write_lock(tmp_path):
    store, _ = _store(tmp_path)
    statements = []

    @event.listens_for(store.engine, "before_cursor_execute")
    def _record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.strip())

    store.append(_event())

    assert statements[0] == "BEGIN IMMEDIATE", statements
    kinds = [s.split()[0].upper() for s in statements]
    assert kinds.index("SELECT") > 0 and kinds.index("INSERT") > 0, statements


_WRITER = """
import sys, uuid
from acezero.audit.schemas import AuditEvent, AuditEventType
from acezero.audit.store import AuditStore

url, name, start = sys.argv[1], sys.argv[2], float(sys.argv[3])
store = AuditStore(url)
import time
while time.time() < start:
    time.sleep(0.001)
for i in range(25):
    store.append(AuditEvent(event_id=str(uuid.uuid4()),
                            event_type=AuditEventType.PATTERN_LEARNED,
                            actor_type="system", actor_id=name, payload={"i": i}))
"""


def test_processes_appending_at_once_leave_one_unbroken_chain(tmp_path):
    store, db = _store(tmp_path)
    start = time.time() + 3  # every process imports, then all begin together
    writers = [
        subprocess.Popen(
            [sys.executable, "-c", _WRITER, f"sqlite:///{db}", f"w{n}", str(start)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for n in range(4)
    ]
    for writer in writers:
        _, err = writer.communicate(timeout=120)
        assert writer.returncode == 0, err

    rows = sqlite3.connect(db).execute(
        "SELECT prev_hash, event_hash FROM audit_events ORDER BY id"
    ).fetchall()
    assert len(rows) == 100
    assert store.verify_full_chain() == (True, None)
    prev_hashes = [prev for prev, _ in rows]
    assert len(set(prev_hashes)) == len(prev_hashes)
    assert prev_hashes[0] is None
    for (_, earlier_hash), (prev, _) in zip(rows, rows[1:], strict=False):
        assert prev == earlier_hash


def test_a_sqlite_store_waits_for_the_lock_rather_than_failing(tmp_path):
    store, db = _store(tmp_path)
    holder = sqlite3.connect(db, isolation_level=None, check_same_thread=False)
    holder.execute("BEGIN IMMEDIATE")
    released = threading.Event()

    def _release():
        time.sleep(6)
        holder.execute("COMMIT")
        released.set()

    threading.Thread(target=_release).start()
    store.append(_event())

    assert released.is_set()
    assert store.verify_full_chain() == (True, None)
