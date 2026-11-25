# Built via:
#   ace tdd --feature features/audit_db_isolation.feature \
#           --impl acezero/audit/local_client.py \
#           --edit tests/conftest.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: the test suite writes into the real,
# hash-chained audit log at .local/audit.db. 235 ROUTING_DECISION events
# came from tests (playbooks "test-project" and
# "test_routes_via_adaptive_broke0", models like "ollama/q2"), mixed into
# the same chain as real builds. Cause: default_local_audit_url()
# hard-codes <repo>/.local/audit.db, LocalAuditClient() falls back to it,
# and nothing lets a test redirect it. Those events can't be deleted
# without breaking the chain, so this only stops new ones.
#
# Two parts, both deterministic:
#   1. default_local_audit_url() in acezero/audit/local_client.py returns the
#      AUDIT_DATABASE_URL environment variable when it is set and not blank
#      (after strip()), else the existing sqlite:///<repo>/.local/audit.db
#      URL exactly as today. AUDIT_DATABASE_URL is the name ACE already
#      uses (acezero/contracts/contract_architect.py), so do
#      not invent a new one. Only that function changes; LocalAuditClient
#      and every other caller pick the override up through it.
#   2. tests/conftest.py gains one function-scoped autouse fixture that
#      uses monkeypatch.setenv to set AUDIT_DATABASE_URL to
#      f"sqlite:///{tmp_path / 'audit.db'}" for every test. Add it below
#      the existing imports; do not change the three existing session
#      fixtures. A test that needs the real default calls
#      monkeypatch.delenv("AUDIT_DATABASE_URL", raising=False) itself.
#
# Tests MUST NOT read or write the real .local/audit.db: the default-path
# scenarios compare URL strings only and never open the database.
# Use pytest's monkeypatch for every environment change, never os.environ
# assignment.
#
# Import as: from acezero.audit.local_client import LocalAuditClient, default_local_audit_url

Feature: Keep tests out of the real audit log
  As a developer running ACE's test suite
  I want every test to write audit events to a throwaway database
  So that the real hash-chained audit log only records real builds

  Scenario: Without the override the default path is unchanged
    Given AUDIT_DATABASE_URL is removed from the environment
    When default_local_audit_url() is called
    Then the result is "sqlite:///" followed by the absolute path of the repo's .local/audit.db
    And the repo root is located from Path(acezero.audit.local_client.__file__), three parents up

  Scenario: AUDIT_DATABASE_URL overrides the default
    Given AUDIT_DATABASE_URL is set to "sqlite:////tmp/elsewhere/audit.db"
    When default_local_audit_url() is called
    Then the result is "sqlite:////tmp/elsewhere/audit.db"

  Scenario: An empty override is ignored
    Given AUDIT_DATABASE_URL is set to ""
    When default_local_audit_url() is called
    Then the result ends with "/.local/audit.db"

  Scenario: A whitespace-only override is ignored
    Given AUDIT_DATABASE_URL is set to "   "
    When default_local_audit_url() is called
    Then the result ends with "/.local/audit.db"

  Scenario: LocalAuditClient with no arguments writes to the override
    Given AUDIT_DATABASE_URL is set to a sqlite URL for a file under tmp_path
    When LocalAuditClient() is constructed
    Then its database_url equals that URL
    And the sqlite file exists under tmp_path

  Scenario: An explicit database_url still wins over the override
    Given AUDIT_DATABASE_URL is set to a sqlite URL for "a.db" under tmp_path
    When LocalAuditClient(database_url=<sqlite URL for "b.db" under tmp_path>) is constructed
    Then its database_url is the "b.db" URL

  Scenario: Every test runs against its own throwaway audit database
    Given the autouse fixture in tests/conftest.py
    When a test reads AUDIT_DATABASE_URL without setting it
    Then the value is "sqlite:///" followed by str(tmp_path / "audit.db") for that same test's tmp_path
    And default_local_audit_url() returns that value
    And it does not end with "/.local/audit.db"
