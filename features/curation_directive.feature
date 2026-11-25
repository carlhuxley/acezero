# Built via:
#   ace tdd --feature features/curation_directive.feature \
#           --impl acezero/utils/curation_directive.py \
#           --edit acezero/cli/main.py \
#           --model claude-cli/opus
#
# ACE's half of "learn from commit": applying a reviewed curation directive.
# An external judge reads an ace.commit_delta/1 package and writes an
# ace.curation_directive/1
# file proposing which learned bullets to deprecate and which lessons to
# add. The judge never touches the playbook (ownership decided 2026-10-29):
# a person reviews the directive, then `ace apply-directive` carries it out
# through ACE's own write path, with an audit event for every change.
#
# Directive shape (documented for judge authors in docs/DIRECTIVES.md):
#   {"schema": "ace.curation_directive/1",
#    "source": {"commit", "feature", "playbook_id"},
#    "status": "proposed" | "skipped", "reason": str | None,
#    "actions": [
#      {"op": "deprecate", "playbook_id", "bullet_id", "content_hash", "reason"},
#      {"op": "add", "playbook_id", "section", "content", "reason",
#       "curated": bool, optional, default true}],
#    "unresolved": [...], "unjudged": [...], "rejected": [...]}
# Only schema, source, status, reason and actions are read here.
# "curated" (added by hand 2026-10-31, after the build): false adds the
# lesson untagged, served only when retrieved, not on every GREEN step. A
# person un-curates a rule with a deprecate plus an uncurated add of the
# same content. validate_directive reports "curated must be true or
# false" for any other value; apply_plan passes it to writer.add as
# curated=..., and DirectiveWriter tags the bullet CURATED_TAG only when
# true (tests/test_directive_writer.py).
#
# Prerequisites, written by hand before the build. PlaybookManager imports
# sentence_transformers/torch and LocalAuditClient needs the audit store;
# neither can be imported in ACE's sandbox, as acezero.cli.factory cannot.
#   acezero/playbook/directive_writer.py: DirectiveWriter(project_root), an
#   adapter over PlaybookManager(<project>/data/playbooks) and
#   LocalAuditClient(default_local_audit_url()):
#     has_playbook(playbook_id) -> bool
#     bullet_content(playbook_id, bullet_id) -> str | None
#     deprecate(playbook_id, bullet_id, reason) -> bool
#       PlaybookManager.deprecate_bullet with actor_id "curation-directive",
#       which emits PLAYBOOK_BULLET_DEPRECATED {bullet_id, reason}. False
#       when the bullet was already gone.
#     add(playbook_id, section, content, reason) -> str | None
#       PlaybookManager.apply_delta([DeltaBullet(section, content)]): the new
#       bullet id, or None when the manager drops it as redundant. When
#       added, it emits PATTERN_LEARNED {section, content_hash, "source":
#       "curation_directive", reason} with actor_id "curation-directive".
#     Tested against a real PlaybookManager in tmp_path in
#     tests/test_directive_writer.py (hand-written).
#   acezero/cli/main.py: _directive_writer(project_root) returns
#   DirectiveWriter(project_root), importing it lazily. cmd_apply_directive
#   gets its writer only through this function, and tests monkeypatch
#   acezero.cli.main._directive_writer.
#
# 1. Pure functions (acezero/utils/curation_directive.py, stdlib only)
#    content_hash(content) -> str
#      hashlib.sha256(content.strip().encode()).hexdigest()[:16], equal to
#      acezero/storage/schemas.py DeltaBullet.content_hash (the hash ACE logs in
#      PATTERN_LEARNED).
#    validate_directive(directive) -> list[str]
#      One message per problem, [] when valid:
#      - schema is not "ace.curation_directive/1";
#      - status is not "proposed" or "skipped";
#      - source.playbook_id is missing or blank;
#      - per action i, "action i: <problem>": op not "deprecate"/"add"; a
#        required field (above) missing or blank; or a playbook_id other than
#        source.playbook_id.
#    plan_directive(directive, *, bullet_content) -> list[dict]
#      bullet_content(playbook_id, bullet_id) -> str | None. One entry per
#      action, in order: the action's fields plus "index" (its position),
#      "outcome" and "why". An add is outcome "add", why None. A deprecate
#      is "deprecate" when the bullet exists and content_hash(its content)
#      equals the action's content_hash. Otherwise it is "stale", why
#      "bullet not found" or "content changed": the directive judged other
#      text, so the bullet id must not be trusted.
#    apply_plan(plan, *, writer) -> list[dict]
#      Runs the plan in order and returns one result per entry: the entry
#      plus "outcome" updated, and "bullet_id" for an add. A "deprecate"
#      entry becomes "deprecated", or "gone" if writer.deprecate returns
#      False. An "add" entry becomes "added" with the new bullet_id, or
#      "redundant" when writer.add returns None. A "stale" entry stays
#      "stale" and the writer is not called. If the writer raises,
#      ApplyError(results_so_far, exc) is raised.
#
# 2. CLI (acezero/cli/main.py): `ace apply-directive PATH [--project DIR]
#    [--dry-run]`, handled by cmd_apply_directive(args) -> int and
#    registered in main()'s handlers dict.
#    - PATH is relative to the project unless absolute. The receipt is
#      PATH with its final ".json" replaced by ".applied.json".
#    - Returns 1, with each problem on stderr and nothing changed, when: the
#      file is missing or not JSON; validate_directive reports problems; the
#      receipt already exists ("already applied", naming the receipt); or
#      writer.has_playbook(source.playbook_id) is false.
#    - A "skipped" directive prints "Nothing to apply: <reason>" and
#      returns 0, writing no receipt.
#    - --dry-run prints the plan and returns 0. The writer only answers
#      has_playbook and bullet_content, and no receipt is written.
#    - Otherwise it applies the plan and writes the receipt:
#        {"directive": PATH as given, "directive_sha256": sha256 of the
#         file's bytes, "applied_at": UTC "%Y-%m-%d %H:%M:%S.%f",
#         "results": apply_plan's results, "error": None}
#      It uses json.dumps(..., indent=2, sort_keys=True) plus a trailing
#      newline, prints one line per result and a summary
#      "N deprecated, N added, N stale, N gone, N redundant", and returns 0.
#    - On ApplyError it writes the receipt with the results so far and
#      "error": str(exc), prints the error to stderr and returns 1, so a
#      half-applied directive cannot be re-applied blindly.
#
# 3. One ACE, several projects (added 2026-10-31)
#    ACE builds several projects (acezero, sample-backend,
#    sample-judge). Every project's playbook lives in ACE's own
#    data/playbooks, the store `ace tdd` uses, but each project keeps its
#    own learning record: `ace learn-from-commit` already writes packages to
#    <project>/.ace/ingest/, and its directives and receipts belong in
#    <project>/.ace/directives/, committed in that project's history.
#    Today (checked 2026-10-31) that fails: DirectiveWriter opens
#    <project>/data/playbooks, so `ace apply-directive` run in
#    sample-backend says "playbook not found: sample-backend", and
#    sample-backend's directives had to be applied from the acezero
#    checkout (an earlier commit's directive is still stored there). Nothing stops a
#    directive being applied from the wrong project either.
#    - Hand-written (glue): DirectiveWriter(project_root) opens
#      PlaybookManager() with its default storage path, ACE's
#      data/playbooks, the same store as `ace tdd`. project_root no longer
#      chooses the store. Tested in tests/test_directive_writer.py.
#    - cmd_apply_directive, after validate_directive and before anything
#      else (the skipped check, has_playbook, --dry-run), compares the
#      directive's source.playbook_id with the playbook the project builds:
#      ProjectConfig.load(project_root).playbook_id (.ace/config.yaml's
#      playbook_id, else the project directory's name), importing
#      acezero.cli.config lazily (it needs only stdlib and yaml). When they
#      differ it returns 1, calls nothing on the writer and writes no
#      receipt, with this one line on stderr:
#        "error: directive is for playbook <directive's>, but <project
#         directory name> builds playbook <project's>; run it with --project
#         set to the project that builds <directive's>"
#    - The judge writes each directive to the project its package
#      came from (the judge's --project option).
#
# Not here: gating adds through a regression check; a "harmful_count += 1" op instead of
# deprecation; applying several directives in one call.
#
# Testing strategy:
# - tests/test_curation_directive.py holds both the pure-function and the
#   CLI scenarios. It must never import or patch acezero.playbook.manager,
#   acezero.playbook.directive_writer, acezero.audit.local_client or
#   acezero.cli.factory, nor call the real acezero.cli.main._directive_writer:
#   ACE's sandbox runs the whole file and cannot import those (torch,
#   scipy, the audit store), so one such test fails every GREEN (as
#   happened in commit_delta's cycle 22). Importing acezero.cli.main is safe.
#   Its top-level imports are stdlib, acezero.utils.git_reader and
#   acezero.utils.llm_errors only (checked 2026-10-30 with scipy, torch,
#   sentence_transformers, sqlalchemy and httpx blocked), and every heavy
#   import sits inside the command that needs it. cmd_apply_directive must
#   keep it that way: import acezero.utils.curation_directive at module level
#   or lazily, and nothing heavier.
# - Use a fake writer: an in-memory {playbook_id: {bullet_id: content}}
#   that records calls, returns "ctx-new-<n>" (n counting from 1) from add,
#   and returns None from add for content it already holds.
#   Its add takes (playbook_id, section, content, reason, *, curated=True):
#   apply_plan passes curated= on every add.
# - CLI scenarios: build args with _build_parser().parse_args([...]),
#   never a hand-made Namespace. Monkeypatch acezero.cli.main._directive_writer
#   to return the fake. Write directive files into a tmp_path project.
# - Every CLI scenario's tmp_path project gets an .ace/config.yaml whose
#   playbook_id is its directive's playbook ("pb"), unless the scenario
#   names the project's directory or config itself; tmp_path's own name
#   would otherwise fail the part 3 check. Existing CLI tests gain it by
#   hand.
#
# Import as:
#   from acezero.utils.curation_directive import (
#       ApplyError, apply_plan, content_hash, plan_directive, validate_directive)
#   from acezero.cli.main import _build_parser, cmd_apply_directive

Feature: Apply a reviewed curation directive to the playbook
  As ACE, the only owner of its playbook
  I want to apply an external judge's reviewed directives through my own write path
  So that bullets learned from discarded code are retired and hand fixes become rules, with an audit trail

  Scenario: content_hash matches the playbook's bullet hash
    When content_hash("  Prefer explicit edits.\n") is called
    Then the result is the first 16 hex characters of sha256 of "Prefer explicit edits."

  Scenario: A well-formed directive validates cleanly
    Given a directive with schema "ace.curation_directive/1", status "proposed", source playbook_id "pb", one deprecate and one add for "pb"
    When validate_directive is called
    Then the result is []

  Scenario: Every problem in a directive is reported
    Given a directive with schema "x/1", a deprecate with no content_hash, an add with blank content, an action with op "rewrite", and an add for playbook "other" while source playbook_id is "pb"
    When validate_directive is called
    Then the result has a message about the schema and one each for actions 0, 1, 2 and 3, each starting "action <i>:"

  Scenario: A deprecate of an unchanged bullet is planned
    Given bullet "ctx-1" in "pb" holds "Use hooks." and a deprecate of "ctx-1" with content_hash content_hash("Use hooks.")
    When plan_directive is called
    Then that entry's outcome is "deprecate", its why is None and its index is 0

  Scenario: A deprecate of a missing or edited bullet is stale
    Given a deprecate of "ctx-9", which does not exist, and a deprecate of "ctx-1", whose content no longer matches its content_hash
    When plan_directive is called
    Then both outcomes are "stale", with why "bullet not found" and "content changed"

  Scenario: Applying a plan deprecates, adds and skips stale entries
    Given a plan with a "deprecate" of "ctx-1", a "stale" deprecate of "ctx-9" and an "add" of "Edit the named file." to "strategies_and_hard_rules"
    When apply_plan is called with the fake writer
    Then the outcomes are "deprecated", "stale" and "added", and the add's bullet_id is "ctx-new-1"
    And the writer was never asked to deprecate "ctx-9"

  Scenario: A bullet already gone and a redundant add are reported, not errors
    Given the fake writer returns False from deprecate for "ctx-1" and already holds "Edit the named file."
    When apply_plan is called with a deprecate of "ctx-1" and an add of "Edit the named file."
    Then the outcomes are "gone" and "redundant"

  Scenario: A writer failure stops the apply and carries the results so far
    Given the fake writer raises RuntimeError("disk full") on the second call
    When apply_plan is called with three entries
    Then ApplyError is raised holding exactly the first entry's result and the RuntimeError

  Scenario: apply-directive applies the plan and writes a receipt
    Given a tmp_path project with directives/d1.directive.json holding a valid proposed directive for "pb" with one deprecate and one add, and the fake writer holding that bullet
    When `ace apply-directive directives/d1.directive.json --project <project>` runs
    Then it returns 0, the fake writer deprecated the bullet and added the lesson
    And directives/d1.directive.applied.json holds the results, the sha256 of the directive file, an applied_at in "%Y-%m-%d %H:%M:%S.%f" format and error null
    And stdout ends with "1 deprecated, 1 added, 0 stale, 0 gone, 0 redundant"

  Scenario: --dry-run changes nothing
    When `ace apply-directive directives/d1.directive.json --project <project> --dry-run` runs
    Then it returns 0, stdout names both planned actions, the writer's deprecate and add were never called, and no receipt exists

  Scenario: A directive already applied is refused
    Given directives/d1.directive.applied.json already exists
    When apply-directive runs on directives/d1.directive.json
    Then it returns 1, stderr mentions "already applied", and the writer's deprecate and add were never called

  Scenario: An invalid directive is refused with every problem listed
    Given a directive file whose schema is wrong and whose second action has op "rewrite"
    When apply-directive runs on it
    Then it returns 1, stderr names the schema problem and "action 1:", nothing is changed and no receipt is written

  Scenario: A directive for an unknown playbook is refused
    Given the fake writer has no playbook "pb"
    When apply-directive runs on a directive for "pb"
    Then it returns 1, stderr names "pb", and no receipt is written

  Scenario: A skipped directive has nothing to apply
    Given a directive with status "skipped" and reason "committed as generated"
    When apply-directive runs on it
    Then it returns 0, stdout says "Nothing to apply: committed as generated", and no receipt is written

  Scenario: A missing or unreadable directive file is an error
    When apply-directive runs on "directives/absent.json" and on a file holding "not json"
    Then each returns 1 with a message on stderr and writes nothing

  Scenario: A writer failure mid-apply leaves a receipt with the error
    Given the fake writer raises RuntimeError("disk full") on the add
    When apply-directive runs on the d1 directive
    Then it returns 1, stderr mentions "disk full", and the receipt holds the deprecate's result and error "disk full"

  Scenario: A directive is applied in the project whose playbook it is for
    Given a tmp_path project directory named "sample-backend" with no .ace/config.yaml, holding .ace/directives/d1.directive.json for playbook "sample-backend", and the fake writer holding that playbook and bullet
    When `ace apply-directive .ace/directives/d1.directive.json --project <project>` runs
    Then it returns 0 and .ace/directives/d1.directive.applied.json exists
    And the receipt's directive is ".ace/directives/d1.directive.json"

  Scenario: The project's configured playbook_id is the one matched
    Given a tmp_path project directory named "checkout" whose .ace/config.yaml sets playbook_id "sample-backend", holding a directive for playbook "sample-backend"
    When apply-directive runs on it
    Then it returns 0 and the fake writer applied it

  Scenario Outline: A directive for another project's playbook is refused
    Given a tmp_path project directory named "<directory>" <config>, holding a directive for playbook "sample-backend"
    When apply-directive runs on it <flags>
    Then it returns 1 and stderr is "error: directive is for playbook sample-backend, but <directory> builds playbook <builds>; run it with --project set to the project that builds sample-backend"
    And the fake writer was never called and no receipt exists

    Examples:
      | directory       | config                                             | flags          | builds         |
      | acezero  | with no .ace/config.yaml                           |                | acezero |
      | acezero  | with no .ace/config.yaml                           | with --dry-run | acezero |
      | sample-backend | whose .ace/config.yaml sets playbook_id "acezero-api" |             | acezero-api    |

  Scenario: A skipped directive for another project is refused too
    Given a tmp_path project directory named "acezero" with no .ace/config.yaml, holding a directive for playbook "sample-backend" with status "skipped"
    When apply-directive runs on it
    Then it returns 1, stderr starts "error: directive is for playbook sample-backend", and stdout is empty
