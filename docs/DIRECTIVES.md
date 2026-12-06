# Curation directives

ACEZero learns from its own builds, and from the fixes you commit afterwards.
The learning loop has three steps:

1. **`ace learn-from-commit <sha> --feature <file>`** packages what ACEZero
   generated for a feature next to what you finally committed, together with
   the commit's `Hand fixes:` paragraph and the audit events the build
   learned from. The package (`ace.commit_delta/1`) is written to
   `<project>/.ace/ingest/<sha12>_<feature stem>.json`. This step never
   touches a playbook.
2. **A judge** reads the package and writes a *curation directive*: which
   learned rules (bullets) to retire and which new lessons to add. The judge
   can be you, writing the file by hand, or any program you plug in. ACEZero
   does not ship a judge, and the judge never writes to the playbook itself.
3. **`ace apply-directive <file>`**, run after a person has reviewed the
   directive, carries it out through ACEZero's own playbook write path. It
   records an audit event for every change and writes a receipt next to the
   directive.

This page documents the directive format so that you can write directives
by hand or build your own judge.

## Where directives live

Keep directives in the target project's `.ace/directives/`, named
`<name>.directive.json`, and commit them to that project's history. The
convention is `<sha12>_<feature stem>.directive.json`, matching the package
they judge. `ace apply-directive` writes its receipt next to the directive
as `<name>.directive.applied.json`.

A project whose learning record should stay out of its own history can set
`learning_record: home` in `.ace/config.yaml`. `ace learn-from-commit` then
writes its packages to `ACE_HOME/learning/<playbook_id>/ingest/`, and the
project's directives live in `ACE_HOME/learning/<playbook_id>/directives/`,
beside the playbooks. `ace apply-directive <name>.directive.json` with a bare
file name reads the directive from that folder; any other relative path
still resolves against `--project`.

## Format

A directive is a JSON object. The schema id is `ace.curation_directive/1`:

```json
{
  "schema": "ace.curation_directive/1",
  "source": {
    "commit": "2099467603e4c1d8a5b7f0e2d3c4b5a69788f1e0",
    "feature": "features/payments.feature",
    "playbook_id": "my_project"
  },
  "status": "proposed",
  "reason": null,
  "actions": [
    {
      "op": "deprecate",
      "playbook_id": "my_project",
      "bullet_id": "ctx-00042",
      "content_hash": "3f1c9a0b7d2e4f61",
      "reason": "Learned from code the commit discarded"
    },
    {
      "op": "add",
      "playbook_id": "my_project",
      "section": "strategies_and_hard_rules",
      "content": "Validate currency codes against ISO 4217 before charging.",
      "reason": "The hand fix added this check",
      "curated": true
    }
  ]
}
```

### Top-level fields

| Field | Required | Meaning |
|---|---|---|
| `schema` | yes | `"ace.curation_directive/1"`. |
| `source.commit` | yes | The commit the judged package came from. |
| `source.feature` | yes | The `.feature` file the build ran. |
| `source.playbook_id` | yes | The playbook to change. It must be the playbook the project builds: `playbook_id` in `.ace/config.yaml`, otherwise the project directory's name. |
| `status` | yes | `"proposed"` (apply the actions) or `"skipped"` (nothing to learn; `ace apply-directive` prints the reason and changes nothing). |
| `reason` | yes | A string, or `null` when there is none. It must be present. |
| `actions` | yes | A list, which may be empty. |

ACEZero ignores any other fields, so a judge can record its own working (for
example rejected or unjudged candidates) in the same file.

### Actions

Every action's `playbook_id` must equal `source.playbook_id`.

**`deprecate`** retires a bullet.

| Field | Meaning |
|---|---|
| `bullet_id` | The bullet's id in the playbook (e.g. `ctx-02766`). |
| `content_hash` | The first 16 lowercase hex characters of the SHA-256 of the bullet's content with surrounding whitespace stripped (`acezero.utils.curation_directive.content_hash`). It guards against retiring a bullet that has changed since it was judged. |
| `reason` | Why the bullet is being retired. |

**`add`** adds a lesson.

| Field | Meaning |
|---|---|
| `section` | The playbook section, e.g. `strategies_and_hard_rules`, `code_snippets`, `troubleshooting`, `domain_knowledge`. |
| `content` | The lesson text. |
| `reason` | Why it is being added. |
| `curated` | Optional, default `false`. With `true`, the lesson is a curated rule: served on every GREEN step and never evicted. Set it by hand while reviewing; a judge should leave it out. With `false`, the lesson is added untagged and served only when retrieval selects it. |

To un-curate a rule, write a `deprecate` of the rule followed by an `add` of
the same content with `"curated": false`.

## Applying a directive

```bash
ace apply-directive .ace/directives/2099467603e4_payments.directive.json --dry-run
ace apply-directive .ace/directives/2099467603e4_payments.directive.json
```

`--dry-run` prints the directive's SHA-256, then each planned action, with
every lesson's full text and `(curated)` on the ones that would be curated.
Without `--dry-run`, it prints the same and asks before applying; only `y`
or `yes` applies it. `--yes` applies without asking, for scripts. Pass
`--expect-sha256 <hex>` with the hash `--dry-run` printed to refuse a
directive that has changed since you reviewed it.

Relative paths resolve against `--project`, which defaults to the current
directory. `ace apply-directive` refuses a directive, changing nothing, if:

- it already has a receipt;
- it is not valid JSON, or it fails validation (every problem is listed);
- its `source.playbook_id` is not the playbook the project builds;
- the playbook does not exist;
- `--expect-sha256` was given and the file's hash differs.

`--dry-run` prints the plan and applies nothing. Otherwise each action ends
with one of these outcomes:

| Outcome | Meaning |
|---|---|
| `deprecated` | The bullet was retired. |
| `added` | The lesson was added; the result carries its new `bullet_id`. |
| `stale` | Not applied: the bullet was not found, or its content no longer matches `content_hash`. |
| `gone` | Not applied: the bullet disappeared between planning and applying. |
| `redundant` | Not applied: the playbook already holds that content. |

The receipt records the directive's path and SHA-256, the time it was
applied, every action's result and any error. If a write fails partway,
the receipt is still written with the results so far and the error, and
the command exits 1. Because a receipt now exists, the half-applied
directive cannot be re-applied blindly.

## Writing a judge

A judge is any program that reads an `ace.commit_delta/1` package and writes
a directive. The fields most useful for judging are:

- `files[]`: for each file ACEZero generated, its `generated` and `committed`
  text, `ace_patch` (what ACEZero changed) and `human_delta` (what you changed
  afterwards);
- `hand_fixes`: the commit message's `Hand fixes:` paragraph, if any;
- `learned_events`: the `PATTERN_LEARNED` and `CYCLE_COMPLETED` audit events
  from the build. A `PATTERN_LEARNED` event carries the learned bullet's
  `section` and `content_hash`; look the bullet up in the playbook by that
  hash to find its `bullet_id`;
- `build`: whether the build succeeded, and its playbook and model.

Write directives with `status: "proposed"` for review. Leave the playbook
alone: only `ace apply-directive` should write to it.
