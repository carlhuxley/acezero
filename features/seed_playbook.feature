# Hand-written: small glue, built test-first without `ace tdd`.
#
# ACEZero ships a seed playbook: reviewed, curated rules in
# acezero/playbook/seed_rules.json, added by a reviewed commit. A new
# user's first build should start from those rules, not from an empty
# playbook. Without a seed file every playbook starts empty, as before.
#
# Seed file shape:
#   {"schema": "ace.seed_playbook/1",
#    "bullets": [{"id": "seed-001", "section": str, "content": str,
#                 "tags": ["curated"]}, ...]}
#
# acezero/playbook/seed.py
#   SEED_PATH = <this package>/seed_rules.json
#   load_seed(path=None) -> list[DeltaBullet]   (None: SEED_PATH, read at call time)
#     [] when the file does not exist. Each bullet becomes
#     DeltaBullet(section, content, tags=[REVIEWED_TAG, CURATED_TAG]):
#     a person reviewed it (the curator may not supersede it) and GREEN
#     serves it on every cycle (features/curated_rules.feature). Raises
#     ValueError naming the file when the schema is not
#     "ace.seed_playbook/1", or a bullet's section or content is not a
#     non-empty string.
#   open_playbook(manager, playbook_id, path=None) -> int
#     The playbook exists afterwards. When it already existed, nothing else
#     happens and it returns 0: a seed never touches a playbook that has a
#     history. When it is new, it is created and the seed applied through
#     manager.apply_delta(playbook_id, bullets, honour_tombstones=False);
#     returns how many bullets were added.
#
# Callers: acezero/cli/factory.py (ace tdd) and acezero/cli/project_builder.py
# (ace project), in place of manager.get_or_create_playbook(playbook_id).
#
# Tests: tests/conftest.py points SEED_PATH at a missing file for every
# test, so no test depends on the shipped seed; the seed's own tests pass
# explicit paths.
#
# Not here: seeding from more than one file; re-seeding an existing
# playbook; an audit event for the seed (it is shipped content, the same
# for every user, and the bullets carry their tags).
Feature: A new playbook starts from the seed playbook
  As a new ACEZero user
  I want my first build to use the curated rules ACEZero ships
  So that it starts with the lessons earlier builds learned the hard way

  Scenario: No seed file means an empty playbook
    Given no seed file
    When open_playbook is called for a new playbook "pb"
    Then playbook "pb" exists, holds no bullets, and the result is 0

  Scenario: A new playbook gets the seed's bullets
    Given a seed file with two bullets
    When open_playbook is called for a new playbook "pb"
    Then playbook "pb" holds both bullets, each tagged reviewed and curated, and the result is 2

  Scenario: An existing playbook is never seeded
    Given a seed file with two bullets and an existing playbook "pb" with one bullet
    When open_playbook is called for "pb"
    Then playbook "pb" still holds only its one bullet, and the result is 0

  Scenario: A malformed seed file is refused
    Given a seed file whose schema is "x/1"
    When load_seed is called
    Then ValueError is raised naming the file and the schema
