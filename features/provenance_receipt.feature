# Not built yet. To build: `ace tdd --feature features/provenance_receipt.feature
#   --impl acezero/audit/provenance_receipt.py` (ADR 008, Phase 1).
#
# Pure module: no acezero.* imports, so it stays importable in the sandbox.
# Standard library only (hashlib, json, pathlib, datetime).
#
# Collaborators are duck-typed:
#   - chain: audit-chain lookup with
#       tip() -> (event_id: str, event_hash: str, event_count: int)
#       hash_of(event_id: str) -> str | None   (None when the event is absent)
#       record_receipt(receipt_hash: str, path: str, playbook_id: str,
#                      feature_path: str) -> None
#           (host-side: a PROVENANCE_RECEIPT_WRITTEN audit event)
#       receipt_issued(receipt_hash: str) -> bool
#       issued_receipts(playbook_id: str) -> list[str]   (receipt paths)
#     Tests use an in-memory fake; host-side it wraps AuditStore.
#   - now: zero-arg callable returning a timezone-aware UTC datetime.
#
# Public API:
#   build_receipt(project_root, feature_path, generated_paths, *, playbook_id,
#                 model, success, cycles, chain, now) -> dict
#   receipt_hash(receipt: dict) -> str
#   write_receipt(project_root, receipt, chain) -> Path
#       records the receipt via chain.record_receipt, then writes the file
#   verify_receipt(project_root, receipt, chain) -> dict with keys
#       "receipt_valid" (bool), "chain_valid" (bool), "issued" (bool),
#       "drifted_files" (sorted list[str]), "missing_files" (sorted list[str])
#   missing_receipts(project_root, playbook_id, chain) -> sorted list[str]
#       receipt paths chain.issued_receipts lists that are not on disk
#
# Receipt shape (all paths project-relative POSIX strings, never absolute):
#   {"schema_version": 1, "created_at": "<ISO-8601 UTC>",
#    "playbook_id": ..., "model": ..., "success": bool, "cycles": int,
#    "feature": {"path": ..., "sha256": ...},
#    "files": {"<path>": "<sha256>", ...},
#    "audit": {"event_id": ..., "event_hash": ..., "event_count": int},
#    "receipt_hash": "<sha256 of canonical JSON of every other field>"}
# Canonical JSON = json.dumps(obj, sort_keys=True, separators=(",", ":")).
#
# Host-side wiring after generation (not part of this build): call
# build_receipt + write_receipt from acezero/cli/main.py::_build_feature with
# handle.file_paths_for(feature_path) and an AuditStore-backed chain.

Feature: Per-project provenance receipts
  As an operator of ACE building code into a target repository
  I want each build to leave a verifiable receipt in that repository
  So that generated code carries a link to the audit evidence that produced it

  Background:
    Given a temporary project directory "proj" containing "features/widget.feature", "src/widget.py" and "tests/test_widget.py" with known contents
    And a fake chain whose tip is ("evt-42", "a" * 64, 42) and which maps "evt-42" to "a" * 64
    And the fake chain records receipts in memory
    And a fixed clock returning 2026-10-19T07:30:00 UTC

  Scenario: Build a receipt for a finished feature build
    When build_receipt is called for "features/widget.feature" with generated paths "src/widget.py" and "tests/test_widget.py", playbook_id "proj", model "openrouter/openai/gpt-6-luna-pro", success true and cycles 3
    Then the receipt's "schema_version" is 1
    And the receipt's "created_at" is "2026-10-19T07:30:00+00:00"
    And the receipt's "feature" is {"path": "features/widget.feature", "sha256": the SHA-256 hex digest of that file's bytes}
    And the receipt's "files" maps "src/widget.py" and "tests/test_widget.py" to the SHA-256 hex digests of their bytes
    And the receipt's "audit" is {"event_id": "evt-42", "event_hash": "a" * 64, "event_count": 42}
    And no path anywhere in the receipt is absolute
    And the receipt's "receipt_hash" equals receipt_hash of the receipt

  Scenario: Generated paths given as absolute paths are stored project-relative
    When build_receipt is called with generated paths given as absolute paths inside "proj"
    Then the receipt's "files" keys are "src/widget.py" and "tests/test_widget.py"

  Scenario: The receipt hash is canonical and excludes itself
    Given a receipt built for "features/widget.feature"
    When receipt_hash is computed on a copy of that receipt with its keys inserted in reverse order
    Then it equals the receipt's "receipt_hash"
    And changing the receipt's "receipt_hash" field alone does not change receipt_hash of the receipt
    And changing the receipt's "cycles" to 4 changes receipt_hash of the receipt

  Scenario: A missing generated file is an error and nothing is written
    When build_receipt is called with generated path "src/missing.py" which does not exist
    Then a FileNotFoundError is raised whose message contains "src/missing.py"
    And the directory "proj/.ace/provenance" does not exist

  Scenario: Write the receipt into the project's provenance directory
    Given a receipt built for "features/widget.feature"
    When write_receipt is called for "proj" with the fake chain
    Then the returned path is "proj/.ace/provenance/20261019T073000Z_widget.json"
    And the directories are created if they did not exist
    And the file contains the receipt as JSON with sorted keys, indent 2 and a trailing newline
    And the fake chain recorded the receipt's "receipt_hash" with path ".ace/provenance/20261019T073000Z_widget.json", playbook_id "proj" and feature path "features/widget.feature"

  Scenario: Receipts are append-only
    Given a receipt already written to "proj/.ace/provenance/20261019T073000Z_widget.json"
    When write_receipt is called again for "proj" with the same receipt and the fake chain
    Then a FileExistsError is raised
    And the existing file's contents are unchanged
    And the fake chain holds exactly one record of the receipt

  Scenario: Verify an untouched receipt
    Given a receipt built and written for "features/widget.feature"
    When verify_receipt is called with the same fake chain
    Then the result is {"receipt_valid": true, "chain_valid": true, "issued": true, "drifted_files": [], "missing_files": []}

  Scenario: A generated file edited after the build is reported as drift
    Given a receipt built for "features/widget.feature"
    And "src/widget.py" has since been changed
    When verify_receipt is called with the same fake chain
    Then "drifted_files" is ["src/widget.py"]
    And "receipt_valid" is true
    And "chain_valid" is true

  Scenario: A generated file deleted after the build is reported as missing
    Given a receipt built for "features/widget.feature"
    And "tests/test_widget.py" has since been deleted
    When verify_receipt is called with the same fake chain
    Then "missing_files" is ["tests/test_widget.py"]
    And "drifted_files" is []

  Scenario: A tampered receipt fails its own hash check
    Given a receipt built for "features/widget.feature"
    And the receipt's "success" has been changed from true to false without recomputing "receipt_hash"
    When verify_receipt is called with the same fake chain
    Then "receipt_valid" is false

  Scenario Outline: The audit history behind a receipt has changed
    Given a receipt built for "features/widget.feature"
    And a second fake chain in which "evt-42" <chain_state>
    When verify_receipt is called with the second fake chain
    Then "chain_valid" is false
    And "receipt_valid" is true

    Examples:
      | chain_state                    |
      | maps to "b" * 64               |
      | is absent (hash_of returns None) |

  Scenario: A receipt the audit store never issued is reported as not issued
    Given a receipt built for "features/widget.feature" but never written through write_receipt
    And its "cycles" changed to 1 and "receipt_hash" recomputed to match
    When verify_receipt is called with the same fake chain
    Then "receipt_valid" is true
    And "chain_valid" is true
    And "issued" is false

  Scenario: An issued receipt deleted from the repo is reported as missing
    Given receipts written through write_receipt for "features/widget.feature" at 2026-10-19T07:30:00 UTC and 2026-10-19T08:00:00 UTC
    And "proj/.ace/provenance/20261019T073000Z_widget.json" has since been deleted
    When missing_receipts is called for "proj" and playbook_id "proj" with the fake chain
    Then the result is [".ace/provenance/20261019T073000Z_widget.json"]

  Scenario: No receipts missing
    Given a receipt written through write_receipt for "features/widget.feature"
    When missing_receipts is called for "proj" and playbook_id "proj" with the fake chain
    Then the result is []
