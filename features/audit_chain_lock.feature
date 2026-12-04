# Concurrent appends to the audit store keep one unbroken hash chain.
#
# Hand-written, not built with ace tdd: acezero/audit/store.py needs
# sqlalchemy, which ACE's sandbox lacks, so no test of it can run there.
# Tests: tests/test_audit_chain_lock.py (hand-written).
#
# Today (checked 2026-12-03 at an earlier commit): AuditStore.append reads the last
# event's hash, then inserts the new event chained to it, in one session
# but with no lock between the read and the insert. Two processes
# appending at once can both read the same last hash, so two events share
# one prev_hash: the chain forks, and verify_full_chain() reports
# tampering from then on, permanently (the store is append-only, so the
# fork can't be repaired). Reproduced: 4 processes x 25 appends to one
# SQLite file left 2 prev_hash values shared by two events each.
# Every `ace` process (ace tdd, ace apply-directive, the MCP server, builds
# run side by side) writes the same default store, <ACE home>/.local/audit.db,
# so this happens in normal use.
#
# acezero/audit/store.py:
#   [R1] AuditStore.append holds the store's write lock from before it
#        reads the last hash until its transaction ends, so appends from
#        any number of processes or threads happen one at a time:
#        - SQLite: the transaction's first statement is "BEGIN IMMEDIATE",
#          which takes the database's write lock at once (a plain BEGIN
#          takes it only at the INSERT, after the read).
#        - PostgreSQL: the transaction's first statement is
#          "SELECT pg_advisory_xact_lock(<CHAIN_LOCK_KEY>)", a lock that
#          commit or rollback releases. CHAIN_LOCK_KEY is a fixed integer
#          constant in store.py. Not tested here (no PostgreSQL server or
#          driver in this environment); checked by reading.
#        - Any other database: unchanged, no lock (the store is used with
#          SQLite and PostgreSQL only).
#   [R2] A SQLite store waits up to 30 seconds for the write lock
#        (create_engine(..., connect_args={"timeout": 30})) rather than
#        sqlite3's default 5, so a burst of appends waits instead of
#        failing with "database is locked". Other databases' engines are
#        created as before.
#   [R3] Nothing else changes: an append's hash, its event and every other
#        method behave as before for a single writer.
#
# Not here: repairing a chain that has already forked; the UI broadcast,
# which append sends before its transaction commits.

Feature: Concurrent audit appends keep one hash chain
  As a person relying on the audit trail
  I want appends from several ACE processes at once to chain one after another
  So that the chain never forks and verify_full_chain only reports real tampering

  @rule-R1
  Scenario: A SQLite append starts by taking the write lock
    Given a SQLite AuditStore in tmp_path with its tables created
    When one event is appended, recording every SQL statement the engine runs
    Then the first statement of the append is "BEGIN IMMEDIATE"
    And it comes before the SELECT of the last hash and the INSERT

  @rule-R1 @rule-R3
  Scenario: Processes appending at once leave one unbroken chain
    Given a SQLite AuditStore file in tmp_path with its tables created
    When 4 separate Python processes, started together, each append 25 events to it
    Then the store holds 100 events
    And verify_full_chain() == (True, None)
    And no two events share a prev_hash
    And each event's prev_hash is the event_hash of the event before it by id, and the first event's is None

  @rule-R2
  Scenario: A SQLite store waits for the lock rather than failing
    Given a SQLite AuditStore file in tmp_path with its tables created
    And another connection holds the database's write lock for 6 seconds, longer than sqlite3's default wait
    When an event is appended
    Then the append succeeds after the lock is released
    And verify_full_chain() == (True, None)
