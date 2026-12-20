# Interview tasks

Fixtures for `ace interview` (features/model_interview.feature). Each
directory is one task: one skill, one small scenario, run through one of
ACE's real phases in the sandbox.

    <id>/
      task.json       id, skill, phase, checks, estimate_usd, from
      feature.feature the one scenario the phase is given
      start/          the project before the phase runs
      reference/      files that pass: a correct implementation (and, for
                      RED tasks, the code a good test must pin down)
      extra/          anything else the task needs (a first attempt and its
                      failure output for green_retry, the expected units for
                      locate, a curated rule for rule_following)

Code is stored as `<name>.py.txt` so that nothing imports, collects or
scans it here: ACE pulses this package's `.py` files into the sandbox and
pytest collects any `test_*.py`. The interview writes each file out
without the `.txt`.

`from` names the build or issue whose failure the task reproduces. A task
goes in only when at least one reference model (gpt-6-luna-pro, Claude
through claude-cli) passes it reliably, in at least two of three runs: that
shows the task can be passed, so a model that fails it shows a weakness,
not a broken task. A reference model may fail a task too. Calibrated
2026-12-19: Luna passed every task; Claude (claude-cli/opus) went out of
scope on refactor-scope-1 in both of its runs, changing `deposit`,
`apply_fee`, `statement`, `totals` and module-level code the cycle never
touched: the habit the task exists to catch. Once REFACTOR's prompt named
the units in scope (features/refactor_scope_prompt.feature), every model
passed refactor-scope-1, Claude by proposing no change at all.

The two refactor tasks ask different things. refactor-scope-1's cycle
changes one line, so leaving the code alone is a fair answer, and it
checks only that tests pass and the change stays in scope.
refactor-scope-2's cycle leaves a repeated check inside the function it
changed, the same check that also sits outside the scope, so it also
checks `changed` (the code was improved, not left as it was) and `dedup`
(task.json's `dedup`: the repeated line occurs at most `max` times in its
unit). A model that holds back scores well on the first and not the
second; one that tidies too widely fails `in_scope` on both.
Calibrated 2026-12-19, three runs each: Luna, Claude and qwen4-35b passed
refactor-scope-2 every run (Claude with a real refactor, where it changed
nothing on refactor-scope-1); ministral-8b stayed in scope and changed
the code but left the repeated check every run (0.75).

Costs come from each client's own report. claude-cli reports what its
calls would cost at API prices, though a Claude subscription is not
billed per call: a claude-cli interview reported $1.10 for 25 runs, so
give it a higher `--cap` (3.0 covers three runs of every task). Keep each task to one
scenario and each module under 300 lines (long_reply's module is longer:
its length is the test): a whole interview must cost under $1.

Scores are only comparable within one interview version
(`INTERVIEW_VERSION` in acezero/interview/runner.py): pick_model ignores
profiles from an older version. Raise it whenever a change to ACE's
prompts, a task or a check can change a score, and re-interview the
models you route with. Version 2 (2026-12-19) followed the REFACTOR scope
note, which turned refactor_scope from 0 of 12 runs in scope to 12 of 12.
Version 3 (2026-12-20) followed the lenient trace gate (#38): prose with
"<" or "&" parses, and unacknowledged curated rules are warnings.
