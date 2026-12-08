# Built via:
#   ace tdd --feature features/playbook_ids.feature \
#           --impl acezero/playbook/manager.py --edit acezero/storage/schemas.py \
#           --model openrouter/openai/gpt-6-luna-pro
# Part 2 (archive, run journal, rollback, atomic save; [R1]-[R5]) not built
# yet. To build only its scenarios:
#   ace tdd --feature features/playbook_ids.feature \
#     --impl acezero/playbook/manager.py --edit acezero/storage/schemas.py \
#     --scenario "A removed bullet goes to the archive" \
#     --scenario "An evicted bullet goes to the archive" \
#     --scenario "Deprecating and superseding archive with their reasons" \
#     --scenario "A build's changes are journaled under its run" \
#     --scenario "Without a run nothing is journaled" \
#     --scenario "Rolling back a run undoes what it did" \
#     --scenario "A bullet added and removed in the same run stays archived" \
#     --scenario "A run is rolled back once" \
#     --scenario "An archived bullet can be restored" \
#     --scenario "A failed save leaves the playbook file as it was" \
#     --model openrouter/openai/gpt-6-luna-pro
#   then part 2's glue by hand.
#
# Part 1: a bullet ID is never issued twice, even after the bullet holding
# the highest one is deprecated.
#
# Today (checked 2026-11-01): PlaybookManager._load_playbook sets
# _bullet_counter to the highest ctx-NNNNN still in any loaded playbook
# (acezero/playbook/manager.py, "Update bullet counter"), and deprecate_bullet
# removes the bullet. On 2026-11-01 the directive for an earlier commit deprecated
# ctx-02848..02852, then the highest IDs; the red_append build's next
# manager started at ctx-02847 and issued ctx-02848, 02850 and 02851 again
# for different bullets. Receipts record a content hash too, so history can
# be untangled, but anything keyed by ID alone (a directive's bullet_id, an
# audit event's bullet_id) became ambiguous.
#
# 1. PlaybookMetadata (acezero/storage/schemas.py) gains
#      highest_issued_id: int = 0
#    the highest ctx number this playbook's manager had issued when the
#    playbook was last saved.
#
# 2. PlaybookManager (acezero/playbook/manager.py)
#    - Loading: _bullet_counter is the largest of, over every loaded
#      playbook, its metadata's highest_issued_id (0 when the key is
#      absent, as in every playbook saved before this feature) and the
#      highest ctx-NNNNN among its bullets. The counter stays one per
#      manager, as today: IDs are unique across all playbooks, not per
#      playbook (every project's bullets come from the same sequence).
#      The bullet scan is kept: it migrates playbooks without the key and
#      never lets the counter fall below an ID already in use.
#    - _save_playbook writes "highest_issued_id": _bullet_counter into the
#      saved playbook's "metadata", next to total_bullets. Every save
#      writes it, including one after a deprecation or eviction.
#    - _load_playbook reads it into PlaybookMetadata.highest_issued_id
#      (0 when absent).
#    - add_bullet is unchanged: _bullet_counter += 1, then
#      generate_bullet_id(_bullet_counter).
#
# Not here:
# - Repairing IDs already reused (ctx-02848, 02850, 02851). Their content
#   hashes tell them apart.
# - Two managers in separate processes (a build and an apply-directive
#   running at once) each issuing the same next ID. Today's counter has
#   that race too.
# - PostgresPlaybookAdapter, whose IDs carry a timestamp.
#
# Testing strategy:
# - tests/test_playbook_ids.py; each test builds a PlaybookManager on
#   tmp_path / "playbooks" (storage_path=str(...)), as
#   tests/test_playbook_manager.py's _manager does. Playbook JSON is
#   written to that directory before the manager is constructed; a
#   reload is a second PlaybookManager on the same directory.
# - Bullets are added with add_bullet(playbook_id, BulletCreate(...)) and
#   deprecated with deprecate_bullet; embeddings are stubbed so no model
#   loads.
# - Assert exact IDs ("ctx-02867") and the exact saved metadata value read
#   back from the JSON file.
#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-11-12): no rule is lost, and a build's changes to the
# playbook can be rolled back.
#
# Today (checked 2026-11-12): a rule that leaves the playbook is gone. On
# 2026-11-12 a patcher build ran with openrouter/mistralai/codestral-2508
# passed by mistake. Its Reflector learned 39 rules, among them snippets of
# the code later discarded in review, and making room for them evicted 47
# older rules (4 with helpful_count > 0). The audit log keeps only an
# evicted rule's content hash (PLAYBOOK_BULLET_EVICTED), the playbook keeps
# nothing, and data/playbooks/*.json is gitignored, so those 47 cannot be
# restored. The 39 were removed by hand, found by matching content hashes
# against PATTERN_LEARNED events, since a bullet's created_by_model is
# never filled in. Rules leave the playbook in four places, none of which
# keeps them: remove_bullet (dedup, supersede, deprecate_bullet), and
# _make_room's eviction, which filters the section list directly.
# Separately, _save_playbook opens the 9 MB file with "w" and json.dumps
# into it: a reader during a save saw a half-written file (2026-11-12), and
# a crash mid-save would leave one.
#
# 2a. PlaybookBase (acezero/storage/schemas.py), next to tombstones:
#       archive: list[dict] = []
#         bullets taken out of sections, oldest first: each the bullet as
#         _save_playbook writes it under "sections", plus "archived_at"
#         (ISO time), "archived_reason" (str) and "archived_run" (str or
#         None).
#       run_journal: dict[str, dict] = {}
#         per run id: {"added": [ids], "archived": [ids], "before": {id:
#         {"helpful_count", "harmful_count", "confidence_score"}},
#         "rolled_back_at": None or an ISO time}.
#     _save_playbook writes both under those keys; _load_playbook reads them
#     ([] and {} when absent, as in every playbook saved before this).
#
# 2b. PlaybookManager (acezero/playbook/manager.py):
#   [R1] A bullet leaves sections only into the archive. remove_bullet
#        gains a keyword reason: str = "removed" and archives the bullet
#        with it before returning True. deprecate_bullet passes
#        f"deprecated: {reason}" (and still adds its tombstone); a supersede
#        in apply_delta passes f"superseded by {new bullet id}"; _make_room
#        archives each victim with "evicted: section token budget". The
#        archive is never read for retrieval, budgets, dedup, tombstone
#        matching or statistics: get_all_bullets, get_section_bullets and
#        the rest return sections only, as today.
#   [R2] PlaybookManager.run_id: str | None = None. While it is set: each
#        bullet add_bullet adds (so apply_delta's too) has its id appended
#        to run_journal[run_id]["added"]; each archived bullet has its id
#        appended to ["archived"] and archived_run set to run_id;
#        update_bullet_feedback, the first time in that run it changes a
#        bullet, stores that bullet's helpful_count, harmful_count and
#        confidence_score from before the change under ["before"][id]. The
#        entry is created on first use with all four keys. While run_id is
#        None nothing is journaled and archived_run is None.
#   [R3] rollback_run(playbook_id, run_id) -> dict. ValueError when run_id
#        is not in run_journal. When the entry's rolled_back_at is set it
#        returns {"archived": 0, "restored": 0, "reverted": 0} and changes
#        nothing. Otherwise, journaling nothing while it runs:
#          1. each id in "added" still in sections is archived with reason
#             f"rolled back run {run_id}" (no tombstone);
#          2. each id in "archived" but not in "added" that has an archive
#             entry and is not in sections is restored as restore_bullet
#             does ([R4]); the section's token budget is not checked;
#          3. each id in "before" still in sections gets those three values
#             back.
#        Then it sets rolled_back_at, saves once and returns the three
#        counts: {"archived": n1, "restored": n2, "reverted": n3}.
#   [R4] restore_bullet(playbook_id, bullet_id) -> Bullet: the latest
#        archive entry with that id goes back to its section without its
#        archived_* keys, leaves the archive, and any tombstone with that id
#        is removed. ValueError when no archive entry has the id, or the id
#        is already in sections.
#   [R5] _save_playbook writes the JSON to file_path.with_name(
#        f".{file_path.name}.tmp") and then Path.replace()s it onto
#        file_path. When writing raises, the playbook file is unchanged, the
#        temp file is removed and the exception propagates.
#
# 2c. Glue, by hand after the build:
#   - acezero/audit/schemas.py: AuditEventType.PLAYBOOK_RUN_ROLLED_BACK;
#     rollback_run emits it through _emit_audit with {"run_id", "archived",
#     "restored", "reverted"}. PLAYBOOK_BULLET_RESTORED likewise for
#     restore_bullet.
#   - acezero/cli/factory.py, the manager `ace tdd` builds: run_id =
#     f"{feature stem}@{build start, UTC ISO to the second}"; the run
#     snapshot (.ace/runs/<stem>.snapshot.json, acezero/cli/main.py) records
#     it as "playbook_run".
#   - acezero/playbook/maintenance.py, prune_low_confidence_bullets: calls
#     remove_bullet(..., reason="pruned: low confidence") for each pruned
#     bullet instead of rebuilding the section lists.
#   - `ace playbook runs [--playbook ID]` lists run_journal newest first:
#     run id, added, archived, feedback changed, rolled back or not.
#     `ace playbook rollback RUN_ID [--playbook ID]` and `ace playbook
#     restore BULLET_ID [--playbook ID]` call rollback_run and
#     restore_bullet and print what changed. --playbook defaults to the
#     project's playbook_id.
#
# Not in scope: rules lost before this ships (the 47); filling in
# created_by_model; limiting the archive's size (it keeps embeddings, so a
# restore needs no model); two processes saving at once (the atomic save
# stops torn files, not lost updates); PostgresPlaybookAdapter.
#
# Testing strategy for part 2: as part 1 (tmp_path playbooks, embeddings
# stubbed). Set run_id directly. Read archive and run_journal back from the
# saved JSON. For [R2]-[R3], make an eviction with a small
# token_budget_per_section on the manager. For [R5], make json.dump raise
# after writing part of the output.

#
# ---------------------------------------------------------------------------
# Part 3 (spec 2026-12-07): a section full of proven bullets still learns.
# To build only its scenarios:
#   ace tdd --feature features/playbook_ids.feature \
#     --impl acezero/playbook/manager.py --test tests/test_playbook_eviction.py \
#     --scenario "A full section of proven bullets evicts its least proven one" \
#     --scenario "Unproven bullets are still evicted before proven ones" \
#     --scenario "A curated bullet is never evicted" \
#     --scenario "A section of curated bullets refuses the new bullet" \
#     --scenario "Evicting a proven bullet is audited with its counts" \
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-12-07): _make_room evicts only bullets that
# acezero.utils.curated_rules.evictable allows: not curated, and
# helpful_count <= harmful_count. helpful_count only grows, so one helpful
# mark makes a bullet permanent. In a long-lived playbook (budget 10000
# tokens a section) code_snippets holds 109 bullets, all proven, and
# test_assertion_rules 126, 119 proven; three builds dropped 10 new bullets
# with "No room in section ... even after evicting every unproven bullet".
#
# 3. PlaybookManager._make_room (acezero/playbook/manager.py):
#   [R6] Every bullet in the section that is not curated (CURATED_TAG), not
#        superseded by the delta and not added earlier in the same
#        apply_delta call is a candidate. Candidates are evicted in today's
#        order, lowest first: helpful_count - harmful_count, then
#        confidence_score, then last_used (created_at when unset). So
#        unproven and net-harmful bullets still go first, and a proven
#        bullet goes only when they cannot make room.
#   [R7] Curated bullets are never evicted. When the new bullet cannot fit
#        even after every candidate is gone, nothing is evicted, the bullet
#        is skipped, and the warning reads
#          "No room in section '<section>' (token budget <budget>) even
#           after evicting every uncurated bullet; skipping new bullet"
#   [R8] A proven bullet's eviction is audited as an unproven one's is
#        (_emit_eviction: PLAYBOOK_BULLET_EVICTED with its helpful_count
#        and harmful_count, reason "section token budget").
#   Unchanged: evict_when_full False evicts nothing; a bullet larger than
#   the whole budget evicts nothing; acezero.utils.curated_rules.evictable
#   keeps its meaning (other readers use it).
#
# Not in scope: reporting a skipped bullet in the cycle summary; decaying
# helpful_count; merging a new lesson into its closest bullet; a reserved
# share of the budget for unproven bullets (a section of proven bullets
# now keeps one slot for newcomers, which the next newcomer takes unless
# the first has proven itself by then).
#
# Testing strategy for part 3: tests/test_playbook_eviction.py. A
# PlaybookManager(storage_path=str(tmp_path / "playbooks")) with
# token_budget_per_section = 10 (40 characters) and
# get_or_create_playbook("pb1"). Bullets are 20-character strings ("a" *
# 20) added with add_bullet("pb1", BulletCreate(section="troubleshooting",
# content=..., tags=[...])), marked with update_bullet_feedback("pb1", id,
# "helpful"), and the new one is apply_delta("pb1",
# [DeltaBullet(content="c" * 20, section="troubleshooting")]). Patch
# acezero.playbook.manager.get_embedding_service with a stub whose
# embed_text returns [0.0]. Read the section back with
# get_section_bullets("pb1", "troubleshooting"); audit with
# manager.audit_client = MagicMock(); the warning with caplog on logger
# "acezero.playbook.manager".

Feature: The playbook never reuses an ID or loses a rule
  As ACE
  I want IDs never reissued, removed rules archived, each build's changes journaled and full sections still learning
  So that a bad build's lessons can be rolled back, nothing a rule ever said is lost and new lessons are not refused

  Scenario: The counter starts from the metadata
    Given a playbook JSON whose "metadata" has "highest_issued_id": 2866 and whose highest bullet is ctx-02800
    When a PlaybookManager loads it
    And a bullet is added to it
    Then the new bullet's ID is "ctx-02867"

  Scenario: Adding a bullet records the new highest ID
    Given a loaded playbook whose metadata has "highest_issued_id": 2866
    When a bullet is added to it
    Then the new bullet's ID is "ctx-02867"
    And the saved playbook JSON's "metadata" has "highest_issued_id": 2867

  Scenario: Deprecating the newest bullet does not lower the counter
    Given a loaded playbook whose metadata has "highest_issued_id": 2866
    And a bullet is added to it as "ctx-02867"
    When "ctx-02867" is deprecated
    And a new PlaybookManager loads the same directory
    And a bullet is added to it
    Then the new bullet's ID is "ctx-02868"
    And the saved playbook JSON's "metadata" has "highest_issued_id": 2868

  Scenario Outline: A playbook saved before this feature starts from its bullets
    Given a playbook JSON with <metadata> and whose highest bullet is <highest>
    When a PlaybookManager loads it
    And a bullet is added to it
    Then the new bullet's ID is <id>

    Examples:
      | metadata                        | highest     | id          |
      | no "highest_issued_id" key      | ctx-02866   | "ctx-02867" |
      | "highest_issued_id": 2800       | ctx-02866   | "ctx-02867" |
      | "highest_issued_id": 0          | no bullets  | "ctx-00001" |

  Scenario: The counter is shared across every playbook in the directory
    Given playbook "a" whose metadata has "highest_issued_id": 2866
    And playbook "b" whose metadata has "highest_issued_id": 100 and whose highest bullet is ctx-00100
    When a PlaybookManager loads the directory
    And a bullet is added to playbook "b"
    Then the new bullet's ID is "ctx-02867"
    And playbook "b"'s saved JSON "metadata" has "highest_issued_id": 2867

  @rule-R1
  Scenario: A removed bullet goes to the archive
    Given a loaded playbook with bullet "ctx-00001" in section "strategies_and_hard_rules"
    When remove_bullet is called for "ctx-00001" with reason "duplicate"
    Then get_all_bullets does not return "ctx-00001"
    And the saved playbook JSON's "archive" has one entry, with id "ctx-00001", the bullet's content, "archived_reason": "duplicate" and "archived_run": null

  @rule-R1
  Scenario: An evicted bullet goes to the archive
    Given a loaded playbook whose section "strategies_and_hard_rules" is full with unproven bullet "ctx-00001"
    When apply_delta adds a bullet to that section that only fits once "ctx-00001" is evicted
    Then the saved playbook JSON's "archive" has an entry with id "ctx-00001" and "archived_reason": "evicted: section token budget"

  @rule-R1
  Scenario: Deprecating and superseding archive with their reasons
    Given a loaded playbook with bullets "ctx-00001" and "ctx-00002"
    When "ctx-00001" is deprecated with reason "too specific"
    And apply_delta adds a bullet "ctx-00003" that supersedes "ctx-00002"
    Then the archive entry for "ctx-00001" has "archived_reason": "deprecated: too specific"
    And the playbook still has a tombstone with id "ctx-00001"
    And the archive entry for "ctx-00002" has "archived_reason": "superseded by ctx-00003"

  @rule-R2
  Scenario: A build's changes are journaled under its run
    Given a loaded playbook with unproven bullet "ctx-00001" filling section "strategies_and_hard_rules" and bullet "ctx-00002" with helpful_count 0, harmful_count 0 and confidence_score 0.5
    And the manager's run_id is "patcher@2026-11-12T06:18:44"
    When apply_delta adds a bullet "ctx-00003" that evicts "ctx-00001"
    And update_bullet_feedback marks "ctx-00002" helpful twice
    Then the saved playbook JSON's "run_journal" is {"patcher@2026-11-12T06:18:44": {"added": ["ctx-00003"], "archived": ["ctx-00001"], "before": {"ctx-00002": {"helpful_count": 0, "harmful_count": 0, "confidence_score": 0.5}}, "rolled_back_at": null}}
    And the archive entry for "ctx-00001" has "archived_run": "patcher@2026-11-12T06:18:44"

  @rule-R2
  Scenario: Without a run nothing is journaled
    Given a loaded playbook and a manager whose run_id is None
    When a bullet is added and another is removed
    Then the saved playbook JSON's "run_journal" is {}

  @rule-R3
  Scenario: Rolling back a run undoes what it did
    Given the playbook after "A build's changes are journaled under its run"
    When rollback_run is called for "patcher@2026-11-12T06:18:44"
    Then it returns {"archived": 1, "restored": 1, "reverted": 1}
    And get_all_bullets returns "ctx-00001" and "ctx-00002" but not "ctx-00003"
    And "ctx-00002" has helpful_count 0, harmful_count 0 and confidence_score 0.5
    And the archive has no entry for "ctx-00001" and its entry for "ctx-00003" has "archived_reason": "rolled back run patcher@2026-11-12T06:18:44"
    And the run's journal entry has a "rolled_back_at" time and no new ids

  @rule-R3
  Scenario: A bullet added and removed in the same run stays archived
    Given the manager's run_id is "r1"
    And apply_delta adds a bullet "ctx-00003" and then a bullet "ctx-00004" that supersedes it
    When rollback_run is called for "r1"
    Then it returns {"archived": 1, "restored": 0, "reverted": 0}
    And get_all_bullets returns neither "ctx-00003" nor "ctx-00004"

  @rule-R3
  Scenario: A run is rolled back once
    Given a run "r1" that added one bullet and has been rolled back
    When rollback_run is called for "r1" again
    Then it returns {"archived": 0, "restored": 0, "reverted": 0} and the saved playbook JSON is unchanged
    And rollback_run for "no-such-run" raises ValueError

  @rule-R4
  Scenario: An archived bullet can be restored
    Given "ctx-00001" was deprecated with reason "too specific"
    When restore_bullet is called for "ctx-00001"
    Then it returns the bullet, get_all_bullets returns "ctx-00001", and its saved JSON has no "archived_at", "archived_reason" or "archived_run"
    And the archive has no entry and the tombstones no entry with id "ctx-00001"
    And restore_bullet for "ctx-00001" again raises ValueError
    And restore_bullet for "ctx-09999" raises ValueError

  @rule-R5
  Scenario: A failed save leaves the playbook file as it was
    Given a loaded playbook saved to "acezero.json"
    And json.dump raises after writing part of its output
    When a bullet is added
    Then the exception propagates
    And "acezero.json" has the same bytes as before
    And there is no ".acezero.json.tmp" in the playbooks directory

  @rule-R6
  Scenario: A full section of proven bullets evicts its least proven one
    Given section "troubleshooting" holds "a" * 20 marked helpful three times and "b" * 20 marked helpful once, filling its 40-character budget
    When apply_delta adds "c" * 20 to "troubleshooting"
    Then apply_delta returns one bullet with content "c" * 20
    And the section holds the "a" * 20 bullet and then the new bullet

  @rule-R6
  Scenario: Unproven bullets are still evicted before proven ones
    Given section "troubleshooting" holds "a" * 20 with no feedback and "b" * 20 marked helpful once, filling its 40-character budget
    When apply_delta adds "c" * 20 to "troubleshooting"
    Then the section holds the "b" * 20 bullet and then the new bullet

  @rule-R7
  Scenario: A curated bullet is never evicted
    Given section "troubleshooting" holds "a" * 20 tagged "curated" with no feedback and "b" * 20 marked helpful twice, filling its 40-character budget
    When apply_delta adds "c" * 20 to "troubleshooting"
    Then the section holds the "a" * 20 bullet and then the new bullet

  @rule-R7
  Scenario: A section of curated bullets refuses the new bullet
    Given section "troubleshooting" holds "a" * 20 and "b" * 20, both tagged "curated", filling its 40-character budget
    When apply_delta adds "c" * 20 to "troubleshooting"
    Then apply_delta returns an empty list
    And the section still holds the "a" * 20 and "b" * 20 bullets in that order
    And a warning is logged: "No room in section 'troubleshooting' (token budget 10) even after evicting every uncurated bullet; skipping new bullet"

  @rule-R8
  Scenario: Evicting a proven bullet is audited with its counts
    Given section "troubleshooting" holds "a" * 20 marked helpful three times and "b" * 20 marked helpful twice, filling its 40-character budget
    And the manager's audit_client is a MagicMock
    When apply_delta adds "c" * 20 to "troubleshooting"
    Then audit_client.emit_simple is called once with event_type PLAYBOOK_BULLET_EVICTED
    And its payload has the "b" * 20 bullet's id, "helpful_count": 2, "harmful_count": 0 and "reason": "section token budget"
