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
touched: the habit the task exists to catch.

Costs come from each client's own report. claude-cli reports what its
calls would cost at API prices, though a Claude subscription is not
billed per call: a claude-cli interview reported $1.10 for 25 runs, so
give it a higher `--cap` (3.0 covers three runs of every task). Keep each task to one
scenario and each module under 300 lines (long_reply's module is longer:
its length is the test): a whole interview must cost under $1.
