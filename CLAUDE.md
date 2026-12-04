# Working on ACEZero

Notes for coding agents, and for people, working in this repository.
[README.md](README.md) is the overview for users, and
[CONTRIBUTING.md](CONTRIBUTING.md) describes how to contribute.

## Layout

- `acezero/`: the package (the `ace` CLI, the pods and sandbox, the
  playbook and the learning loop, the MCP server).
- `tests/`: the pytest suite.
- `features/`: the Gherkin specs ACEZero builds its own modules from, one
  per module.
- `docs/`: [getting started](docs/GETTING_STARTED.md),
  [writing specs](docs/WRITING_SPECS.md) and
  [curation directives](docs/DIRECTIVES.md).

## Set up and test

```bash
pip install -e ".[dev]"
ace setup --all          # builds the sandbox images; needs rootless Podman
pytest -q
ruff check acezero/ tests/
```

Each test gets a throwaway ACE home and audit database, so a test run
never touches your playbooks.

## ACE's own data

Set `ACE_HOME` to a directory outside this checkout before you run `ace`
here. Without it, ACE run from a source checkout keeps its playbooks,
audit database and `.env` in the checkout (`data/`, `.local/`, `.env`,
all gitignored), where a `git clean` removes them.

## Changing code

- **Spec first.** A change in behaviour starts in
  `features/<module>.feature`. Mark each rule `[R<n>]` and give it a
  scenario; [docs/WRITING_SPECS.md](docs/WRITING_SPECS.md) says how to
  write a spec that builds well.
- **Build with ACEZero:** `ace tdd --feature features/<module>.feature
  --impl acezero/<path>.py`. This repository's build settings are in
  `.ace/config.yaml`.
- **Review every generated diff.** Passing scenarios don't prove the code
  is right. Fix a bad build by amending the spec and rebuilding; keep hand
  fixes small.
- **Record hand fixes** in the commit message, in a paragraph that starts
  `Hand fixes:`. `ace learn-from-commit` reads it.
- Code `ace tdd` can't build or test (wiring in the CLI, browser code) is
  written by hand, and the spec's header says so.

## Conventions

- Every `.py` file starts with the two SPDX lines (copyright and
  `Apache-2.0`); `tests/test_license_headers.py` checks it.
- Core imports no plugin. Optional features arrive through the entry-point
  groups in `acezero/plugins.py`.
- Specs, comments and commit messages are public. Link only to things a
  reader of this repository can open, and use this repository's issues.
- Commit and push only when asked, and show the staged diff first.
