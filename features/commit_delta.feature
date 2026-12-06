# Built via:
#   ace tdd --feature features/commit_delta.feature \
#           --impl acezero/utils/commit_delta.py \
#           --edit acezero/cli/main.py \
#           --model claude-cli/opus
#
# Prerequisite, written by hand before the build (ACE's import filter
# blocks subprocess): acezero/utils/git_reader.py, a thin wrapper over the git
# CLI. Every function takes the repo directory first and returns None
# instead of raising when git fails:
#   head_commit(repo) -> str | None                 # `git rev-parse HEAD`
#   commit_message(repo, sha) -> str | None         # full message
#   commit_parent(repo, sha) -> str | None          # first parent
#   changed_files(repo, sha) -> list[str] | None    # repo-relative, posix
#   show_file(repo, sha, path) -> str | None        # None when absent at sha
#   resolve_commit(repo, sha) -> str | None         # full SHA of a commit
# resolve_commit (`git rev-parse --verify --quiet <sha>^{commit}`) was added
# by hand for the full-SHA scenario, along with patching it in the
# ingest_project fixture of tests/test_commit_delta.py.
# main.py uses it as `from acezero.utils import git_reader` and calls
# `git_reader.<fn>(...)`, so tests patch the module's attributes.
#
# Real failure this addresses: every ACE build this session was hand-fixed
# before commit (unrelated refactors reverted, untested spec rows fixed,
# test fakes replaced), and ACE learned nothing from it. Worse, it learned
# the wrong thing: the scenario-filter build emitted 114 PATTERN_LEARNED
# events from cycles whose code was partly reverted, because ACE counts
# "tests pass" as success. Its raw output is lost the moment someone edits
# the working tree.
#
# This feature only captures and packages. It never calls the Reflector,
# the Curator or the playbook. An offline consumer (the external judge, or an
# ACE-side Dream engine) reads the package, judges the delta, and decides
# which of the build's learned bullets to mark harmful and what to add.
# That consumer is out of scope here.
#
# 1. Build snapshot (acezero/cli/main.py, _build_feature)
#    - Before handle.build_from_feature, read the "before" content of the
#      build's files: the test and implementation files from
#      handle.file_paths_for(feature_path), plus config.edit_files. After
#      it returns (success or not), read their "after" content. A missing
#      file's content is None.
#    - Write <project>/.ace/runs/<stem>.snapshot.json, replacing any
#      earlier one:
#        {"feature": "<feature path relative to the project>",
#         "base_commit": git_reader.head_commit(project) read before the build,
#         "started_at": ..., "finished_at": ...,
#         "success": result.success, "playbook_id": config.playbook_id,
#         "model": the --model ref or None,
#         "files": {"<path>": {"before": str | None, "after": str | None}}}
#      Paths are relative to the project, posix; a file outside the
#      project keeps its absolute path. Timestamps are UTC in the audit
#      log's format, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f"),
#      so they compare as strings against audit_events.timestamp.
#      json.dumps(..., indent=2, sort_keys=True) plus a trailing newline.
#    - Also write <project>/.ace/runs/<stem>.patch: generated_patch(files).
#    - A build that never ran (--skip-passed with nothing to run) writes
#      neither file.
#    - If build_from_feature raises, nothing is written; the exception
#      propagates as today.
#
# 2. Pure functions (new module acezero/utils/commit_delta.py, stdlib only)
#    generated_patch(files) -> str
#      One unified diff per file whose before != after, files in sorted
#      path order, via difflib.unified_diff over splitlines(keepends=True),
#      fromfile "a/<path>" (or "/dev/null" when before is None), tofile
#      "b/<path>" (or "/dev/null" when after is None), concatenated.
#    hand_fixes_section(message) -> str | None
#      The paragraph of a commit message that starts with a line beginning
#      "Hand fixes:", up to (not including) the next blank line or a line
#      starting "Co-Authored-By:", stripped. None when there is none.
#    learned_events(db_path, playbook_id, start, end) -> list[dict]
#      Opens the audit SQLite file with sqlite3 (read-only, uri
#      f"file:{db_path}?mode=ro") and returns the PATTERN_LEARNED and
#      CYCLE_COMPLETED events with that playbook_id and start <= timestamp
#      <= end, in id order, each as {"event_id", "event_type", "timestamp",
#      "actor_id", "payload": parsed JSON}. A missing file returns [].
#      actor_id is the model that made the attempt (see
#      features/per_cycle_model_routing.feature).
#    build_payload(snapshot, *, commit, commit_parent, commit_message,
#                  committed, changed_in_commit, feature_text, events) -> dict
#      committed maps each snapshot path to its content at the commit (None
#      when absent). Returns:
#        {"schema": "ace.commit_delta/1",
#         "commit": commit, "commit_parent": commit_parent,
#         "base_commit": snapshot["base_commit"],
#         "base_matches_parent": snapshot["base_commit"] == commit_parent,
#         "feature": snapshot["feature"], "feature_text": feature_text,
#         "build": {started_at, finished_at, success, playbook_id, model}
#                  copied from the snapshot,
#         "commit_message": commit_message,
#         "hand_fixes": hand_fixes_section(commit_message),
#         "files": [{"path", "before", "generated", "committed",
#                    "ace_patch", "human_delta"}, ...]  sorted by path,
#         "other_files_in_commit": sorted(changed_in_commit - snapshot paths),
#         "learned_events": events,
#         "models": summarize_models(events)}
#      summarize_models comes from acezero.utils.cycle_routing
#      (features/per_cycle_model_routing.feature): per model, its GREEN
#      attempts, passes and bullets learned in this build.
#      generated is the snapshot's after. ace_patch is the before ->
#      generated diff and human_delta the generated -> committed diff, both
#      in generated_patch's format for that one file ("" when equal). In
#      human_delta the labels are "ace/<path>" and "commit/<path>".
#
# 3. CLI (acezero/cli/main.py): `ace learn-from-commit SHA --feature PATH
#    [--project DIR] [--out DIR]`, handled by cmd_learn_from_commit(args) -> int,
#    registered in main()'s handlers dict beside cmd_tdd.
#    - Expands SHA first with git_reader.resolve_commit and uses the full
#      SHA from then on: in every git_reader call, the payload's "commit"
#      and the output file name. So a short SHA and a full one give the
#      same package.
#    - Reads <project>/.ace/runs/<stem>.snapshot.json, asks git_reader for
#      the commit's message, parent, changed files, each snapshot file's
#      content at SHA and the feature file at SHA, reads learned_events
#      from the local audit DB (the file of default_local_audit_url()) for
#      the snapshot's playbook_id and time window, and writes
#      build_payload(...) to <out>/<SHA[:12]>_<stem>.json, where out
#      defaults to <project>/.ace/ingest/ (created if missing; with
#      learning_record: home, ACE_HOME/learning/<playbook_id>/ingest/, see
#      features/learning_record.feature). Same JSON
#      formatting as the snapshot. Prints the path, returns 0.
#    - Returns 1 with a message on stderr, writing nothing, when: there is
#      no snapshot for the feature; git_reader.resolve_commit or
#      git_reader.commit_message returns None (unknown SHA; stderr names the
#      SHA as typed); or the commit changes none of the snapshot's files.
#
# 4. Renamed files (added 2026-10-31)
#    Real failure: a project's commit renamed ACE's
#    tests/test_api_idempotency.py to tests/test_idempotency.py, the name
#    its spec gives. The package recorded the test file as committed None
#    (deleted) and listed tests/test_idempotency.py only by path in
#    other_files_in_commit, so the judge saw ACE's tests and the Hand fixes
#    text but never the hand-written tests.
#    - Hand-written prerequisite: git_reader.renamed_files(repo, sha) ->
#      dict[str, str] | None, old path -> new path for each rename the
#      commit makes (`git diff-tree --root --no-commit-id -r -z -M
#      --name-status SHA`, entries whose status starts with "R"). {} when
#      there are none, None when git fails. changed_files keeps
#      --no-renames, so a renamed file's old and new paths are both
#      "changed".
#    - build_payload gains renamed={} (keyword, default {}): snapshot path
#      -> its path at the commit. Each file entry gains "committed_path":
#      renamed.get(path, path). committed (the dict passed in) is still
#      keyed by snapshot path, holding the content at committed_path.
#      human_delta's "+++" label is "commit/<committed_path>". A rename
#      target is not one of other_files_in_commit. Renames of files outside
#      the snapshot are ignored.
#    - cmd_learn_from_commit calls git_reader.renamed_files(project, SHA)
#      once (None counts as {}), passes it on, and reads each snapshot
#      file's committed content at its committed_path.
#
# 5. Renames git cannot see (added 2026-11-01)
#    Real failure: an earlier commit moved ACE's tests/test_state_tracer.py to
#    tests/test_state_checkpoints.py. ACE never committed the old file, so
#    the commit only adds the new one: git_reader.renamed_files finds no
#    rename, and the package recorded the test file as deleted
#    (committed None, human_delta deleting every line). The hand fix
#    in part 4's example was the same case; part 4's git rename detection
#    covers neither.
#    - `ace learn-from-commit ... --renamed OLD=NEW`, repeatable
#      (action="append"). OLD is a snapshot file, NEW its path at the
#      commit, both project-relative as written in the snapshot. Each
#      value is split at its first "="; both sides must be non-empty.
#    - The explicit pairs are merged over git_reader.renamed_files' result
#      ({} when None); for the same OLD the explicit NEW wins. The merged
#      dict is what the "touches none of the build's files" check,
#      show_file and build_payload's renamed= use: nothing else changes.
#    - Returns 1 with exactly one of these on stderr, writing nothing,
#      checked in this order for each value in the order given, before
#      the commit is read:
#        "error: --renamed needs OLD=NEW, got 'tests/x.py'"
#        "error: --renamed OLD 'tests/x.py' is not one of the build's files: <files>"
#      (<files> is the snapshot's files, sorted, joined with ", "), and,
#      after the commit resolves, when show_file returns None for NEW:
#        "error: --renamed NEW 'tests/y.py' is not in commit <full sha>"
#
# Known limits, deliberately not solved here:
# - A rerun (--scenario, --skip-passed) replaces the snapshot, so with two
#   builds before one commit only the last build's output is packaged.
# - Audit events carry no build id, so learned_events is matched by
#   playbook_id and time window; two builds on one playbook at once mix.
#
# Testing strategy:
# - commit_delta functions are pure string/dict tests; learned_events uses
#   a tmp_path SQLite file with an audit_events table holding the columns
#   id, event_id, event_type, timestamp, playbook_id, actor_id and payload
#   (the real table has actor_id; tests that build the table without it
#   must add it).
# - CLI scenarios: build args with _build_parser().parse_args([...]),
#   never a hand-made Namespace, and call cmd_tdd / cmd_learn_from_commit
#   with them. Patch acezero.cli.factory.build_agent with a
#   stub handle as tests/test_cli_main_tdd.py does, and patch the
#   acezero.utils.git_reader functions; never run real git or touch the real
#   repo. Use a tmp_path project.
# - Test isolation: tests/test_commit_delta.py (this feature's generated
#   test file) holds only the commit_delta pure-function tests and the
#   cmd_learn_from_commit tests, and must never import or patch
#   acezero.cli.factory. ACE's sandbox runs the whole file, and acezero.cli.factory
#   cannot be imported there (its import chain needs scipy, which the
#   harness image lacks), so one such test fails every GREEN. The cmd_tdd
#   snapshot scenarios (part 1) are tested in tests/test_cli_main_snapshot.py,
#   written by hand.
#
# Import as:
#   from acezero.utils.commit_delta import (
#       build_payload, generated_patch, hand_fixes_section, learned_events)
#   from acezero.cli.main import _build_parser, cmd_learn_from_commit, cmd_tdd

Feature: Package a build's output and its committed fix for offline learning
  As the offline learner behind ACE's playbook
  I want each build's raw output paired with what was finally committed and why
  So that hand fixes become evidence, and bullets learned from reverted code can be found

  Scenario: A build snapshots its files before and after
    Given a tmp_path project whose src/widget.py holds "x = 1\n" and whose tests/test_widget.py does not exist
    And a stub build that writes "x = 2\n" to src/widget.py and "def test_x(): pass\n" to tests/test_widget.py and succeeds
    And git_reader.head_commit returns "abc123"
    When `ace tdd --feature features/widget.feature` runs
    Then .ace/runs/widget.snapshot.json has files {"src/widget.py": {"before": "x = 1\n", "after": "x = 2\n"}, "tests/test_widget.py": {"before": null, "after": "def test_x(): pass\n"}}
    And its base_commit is "abc123", its success is true and its feature is "features/widget.feature"
    And its started_at and finished_at match "%Y-%m-%d %H:%M:%S.%f" with started_at <= finished_at

  Scenario: Edit files are snapshotted too
    Given the same project with src/cli.py holding "a = 1\n", built with --edit src/cli.py
    And a stub build that writes "a = 2\n" to src/cli.py
    When the build runs
    Then the snapshot's files include "src/cli.py" with before "a = 1\n" and after "a = 2\n"

  Scenario: A failed build is still snapshotted
    Given a stub build that changes src/widget.py and returns a result whose success is false
    When the build runs
    Then .ace/runs/widget.snapshot.json exists and its success is false

  Scenario: The build also writes a patch of what ACE changed
    Given the build from the first scenario
    When the build runs
    Then .ace/runs/widget.patch equals generated_patch of the snapshot's files
    And it contains "--- a/src/widget.py", "+++ b/src/widget.py" and "--- /dev/null"

  Scenario: A skip-passed run with nothing to build writes no snapshot
    Given a run record in which every scenario of the feature passed
    When `ace tdd --feature features/widget.feature --skip-passed` runs
    Then neither .ace/runs/widget.snapshot.json nor .ace/runs/widget.patch exists

  Scenario: generated_patch skips unchanged files and orders by path
    When generated_patch({"b.py": {"before": "1\n", "after": "2\n"}, "a.py": {"before": "s\n", "after": "s\n"}, "0.py": {"before": "x\n", "after": null}}) is called
    Then the result contains a diff for "0.py" to "/dev/null" followed by a diff for "b.py"
    And it contains nothing about "a.py"

  Scenario: The Hand fixes paragraph is extracted from a commit message
    Given the commit message "feat: x\n\nBody.\n\nHand fixes: reverted a refactor;\nrun record sorted.\n\nCo-Authored-By: Someone <s@example.com>\n"
    When hand_fixes_section is called on it
    Then the result is "Hand fixes: reverted a refactor;\nrun record sorted."

  Scenario: The paragraph stops at a Co-Authored-By line with no blank line before it
    When hand_fixes_section("feat: x\n\nHand fixes: one.\nCo-Authored-By: S <s@example.com>\n") is called
    Then the result is "Hand fixes: one."

  Scenario: A message without hand fixes has none
    When hand_fixes_section("feat: x\n\nBody only.\n") is called
    Then the result is None

  Scenario: The payload pairs ACE's output with the committed version
    Given a snapshot whose file "src/w.py" has before "x = 1\n" and after "x = 2\n", and whose base_commit is "p1"
    And the commit "c1" has parent "p1", message "feat\n\nHand fixes: kept x.\n", and holds "x = 3\n" in src/w.py
    When build_payload is called
    Then its schema is "ace.commit_delta/1", its base_matches_parent is true and its hand_fixes is "Hand fixes: kept x."
    And its one file entry has generated "x = 2\n" and committed "x = 3\n"
    And that entry's human_delta contains "--- ace/src/w.py", "+++ commit/src/w.py", "-x = 2" and "+x = 3"

  Scenario: A file committed as ACE wrote it has an empty human_delta
    Given a snapshot file whose after equals its content at the commit
    When build_payload is called
    Then that file's human_delta is ""

  Scenario: A file the commit deletes is committed None
    Given a snapshot file "src/tmp.py" that is absent at the commit
    When build_payload is called
    Then that file's committed is None and its human_delta contains "+++ /dev/null"

  Scenario: Other files in the commit are listed by path
    Given a snapshot with files "src/w.py" and "tests/test_w.py"
    And the commit changed "src/w.py", "tests/test_cli.py" and "docs/a.md"
    When build_payload is called
    Then its other_files_in_commit is ["docs/a.md", "tests/test_cli.py"]

  Scenario: A commit not directly on the build's base is flagged
    Given a snapshot whose base_commit is "p1" and a commit whose parent is "p2"
    When build_payload is called
    Then its base_matches_parent is false

  Scenario: Learned events are those of the build's playbook and time window
    Given an audit database with PATTERN_LEARNED events for playbook "acezero" at "2026-10-29 07:00:00.000000" and "2026-10-29 09:00:00.000000", one for playbook "other" at "2026-10-29 07:30:00.000000", and a CYCLE_COMPLETED for "acezero" at "2026-10-29 07:45:00.000000" and a TEST_GENERATED at "2026-10-29 07:10:00.000000"
    When learned_events(db_path, "acezero", "2026-10-29 06:00:00.000000", "2026-10-29 08:00:00.000000") is called
    Then it returns the 07:00 PATTERN_LEARNED and the 07:45 CYCLE_COMPLETED, in that order, each with its payload parsed from JSON

  Scenario: A missing audit database has no learned events
    When learned_events(tmp_path / "absent.db", "p", "a", "z") is called
    Then the result is []

  Scenario: learn-from-commit writes the package to the ingest directory
    Given a tmp_path project with .ace/runs/widget.snapshot.json
    And git_reader reports commit "0123456789abcdef" with parent, message, changed files including src/widget.py, and file contents
    When `ace learn-from-commit 0123456789abcdef --feature features/widget.feature --project <project>` runs
    Then it returns 0
    And <project>/.ace/ingest/0123456789ab_widget.json holds build_payload of those inputs
    And its path is printed

  Scenario: --out chooses the output directory
    When `ace learn-from-commit 0123456789abcdef --feature features/widget.feature --project <project> --out <dir>` runs
    Then <dir>/0123456789ab_widget.json exists and <project>/.ace/ingest/ does not

  Scenario: No snapshot for the feature is an error
    Given a tmp_path project with no .ace/runs/widget.snapshot.json
    When `ace learn-from-commit 0123456789abcdef --feature features/widget.feature --project <project>` runs
    Then it returns 1, stderr mentions "snapshot", and nothing is written under .ace/ingest/

  Scenario: An unknown commit is an error
    Given git_reader.commit_message returns None
    When learn-from-commit runs
    Then it returns 1, stderr mentions the SHA, and nothing is written

  Scenario: A commit that touches none of the build's files is an error
    Given the snapshot has files "src/widget.py" and "tests/test_widget.py" and the commit changed only "README.md"
    When learn-from-commit runs
    Then it returns 1, stderr mentions "none of", and nothing is written

  Scenario: A short SHA is expanded to the full commit id
    Given a tmp_path project with .ace/runs/widget.snapshot.json
    And git_reader.resolve_commit returns "0123456789abcdef0123456789abcdef01234567" for "0123456" and git_reader reports that commit as in the first learn-from-commit scenario
    When `ace learn-from-commit 0123456 --feature features/widget.feature --project <project>` runs
    Then it returns 0
    And <project>/.ace/ingest/0123456789ab_widget.json exists and its commit is "0123456789abcdef0123456789abcdef01234567"
    And every git_reader call after resolve_commit received the full SHA, not "0123456"

  Scenario: Learned events carry the model that made them
    Given an audit database with a PATTERN_LEARNED for playbook "acezero" at "2026-10-29 07:00:00.000000" with actor_id "openrouter/qwen/qwen3-coder"
    When learned_events(db_path, "acezero", "2026-10-29 06:00:00.000000", "2026-10-29 08:00:00.000000") is called
    Then its one event's actor_id is "openrouter/qwen/qwen3-coder"

  Scenario: The payload summarizes the build per model
    Given events holding a CYCLE_COMPLETED with attempt_models ["a/1", "b/2"] and green_passed true, and a PATTERN_LEARNED whose payload model is "b/2"
    When build_payload is called with those events
    Then its models is summarize_models of those events, with "b/2" credited 1 pass and 1 bullet learned

  Scenario: A renamed file is paired with its content under the new name
    Given a snapshot whose file "tests/test_api_x.py" has after "def test_a(): pass\n"
    And the commit renamed it to "tests/test_x.py", which holds "def test_b(): pass\n" at the commit
    When build_payload is called with renamed {"tests/test_api_x.py": "tests/test_x.py"} and committed {"tests/test_api_x.py": "def test_b(): pass\n"}
    Then that file's path is "tests/test_api_x.py", its committed_path is "tests/test_x.py" and its committed is "def test_b(): pass\n"
    And its human_delta contains "--- ace/tests/test_api_x.py", "+++ commit/tests/test_x.py", "-def test_a(): pass" and "+def test_b(): pass"

  Scenario: A rename target is not another file in the commit
    Given a snapshot with files "src/x.py" and "tests/test_api_x.py"
    And the commit changed "src/x.py", "tests/test_api_x.py", "tests/test_x.py" and "README.md"
    When build_payload is called with renamed {"tests/test_api_x.py": "tests/test_x.py", "docs/a.md": "docs/b.md"}
    Then its other_files_in_commit is ["README.md"]
    And every file entry's committed_path is in the snapshot or is "tests/test_x.py"

  Scenario: A file kept under its own name has committed_path equal to its path
    Given the snapshot and commit of "The payload pairs ACE's output with the committed version"
    When build_payload is called without renamed
    Then its one file entry's committed_path is "src/w.py"

  Scenario: learn-from-commit reads a renamed file at its new path
    Given a tmp_path project whose snapshot has files "src/widget.py" and "tests/test_api_widget.py"
    And git_reader reports the commit as in the first learn-from-commit scenario, with renamed_files {"tests/test_api_widget.py": "tests/test_widget.py"} and changed files "src/widget.py", "tests/test_api_widget.py" and "tests/test_widget.py"
    When learn-from-commit runs
    Then it returns 0
    And git_reader.show_file was asked for "tests/test_widget.py", never "tests/test_api_widget.py"
    And the package's test file entry has committed_path "tests/test_widget.py" and the content show_file returned

  Scenario: learn-from-commit treats a failed rename lookup as no renames
    Given git_reader.renamed_files returns None and the commit is otherwise as in the first learn-from-commit scenario
    When learn-from-commit runs
    Then it returns 0 and every file entry's committed_path equals its path

  Scenario: --renamed pairs a file git does not see as renamed
    Given a tmp_path project whose snapshot has files "src/widget.py" and "tests/test_api_widget.py"
    And git_reader reports the commit as in the first learn-from-commit scenario, with renamed_files {} and changed files "src/widget.py" and "tests/test_widget.py"
    When `ace learn-from-commit 0123456789abcdef --feature features/widget.feature --project <project> --renamed tests/test_api_widget.py=tests/test_widget.py` runs
    Then it returns 0
    And git_reader.show_file was asked for "tests/test_widget.py", never "tests/test_api_widget.py"
    And the package's test file entry has committed_path "tests/test_widget.py" and the content show_file returned
    And "tests/test_widget.py" is not in the package's other_files_in_commit

  Scenario: An explicit --renamed wins over git's rename for the same file
    Given the commit is as in "--renamed pairs a file git does not see as renamed", with renamed_files {"tests/test_api_widget.py": "tests/test_other.py"}
    When learn-from-commit runs with --renamed tests/test_api_widget.py=tests/test_widget.py
    Then it returns 0 and the test file entry has committed_path "tests/test_widget.py"

  Scenario: --renamed alone makes a commit touch the build's files
    Given the snapshot has files "src/widget.py" and "tests/test_api_widget.py", renamed_files is {} and the commit changed only "tests/test_widget.py"
    When learn-from-commit runs with --renamed tests/test_api_widget.py=tests/test_widget.py
    Then it returns 0

  Scenario Outline: A bad --renamed value is an error
    Given a tmp_path project whose snapshot has files "src/widget.py" and "tests/test_api_widget.py"
    When learn-from-commit runs with --renamed <value>
    Then it returns 1, stderr is exactly <stderr> followed by a newline, and nothing is written under .ace/ingest/

    Examples:
      | value                                   | stderr |
      | tests/test_widget.py                    | "error: --renamed needs OLD=NEW, got 'tests/test_widget.py'" |
      | =tests/test_widget.py                   | "error: --renamed needs OLD=NEW, got '=tests/test_widget.py'" |
      | tests/test_api_widget.py=               | "error: --renamed needs OLD=NEW, got 'tests/test_api_widget.py='" |
      | tests/nope.py=tests/test_widget.py      | "error: --renamed OLD 'tests/nope.py' is not one of the build's files: src/widget.py, tests/test_api_widget.py" |

  Scenario: A --renamed NEW absent from the commit is an error
    Given the commit is as in "--renamed pairs a file git does not see as renamed" and git_reader.show_file returns None for "tests/missing.py"
    When learn-from-commit runs with --renamed tests/test_api_widget.py=tests/missing.py
    Then it returns 1, stderr is exactly "error: --renamed NEW 'tests/missing.py' is not in commit 0123456789abcdef" followed by a newline, and nothing is written
