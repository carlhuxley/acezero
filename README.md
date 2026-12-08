# ACEZero

ACEZero wraps an LLM in deterministic checks. Every change must turn a
failing test into a passing one inside a zero-trust Podman sandbox, and the
model's reasoning is recorded in a checked trace. The same loop works beyond
code: the optional simulation pod replaces the test runner with a headless
PyBullet physics simulation, judging controllers against bounds taken
directly from the spec.

You describe behaviour in a Gherkin `.feature` file. For each scenario,
`ace` writes a failing test (RED), writes code until the test passes
(GREEN), tidies it (REFACTOR), and records what went wrong along the way in
a playbook (LEARN), so the next build starts with that lesson. Only code
that passes in the sandbox is written to your project.

**Status:** alpha (0.1.0). Python projects are the main target; TypeScript,
Go and Rust pods exist and are less mature.

## What it guarantees, and what it doesn't

- **Guaranteed:** what ACEZero hands you passed the tests in the sandbox,
  and the build is recorded in a hash-chained local audit trail.
- **Not guaranteed:** that the tests check everything you meant. In the
  Python pod the model writes the tests too, from your scenarios. A check is
  only as good as what it asserts, so review the generated tests as you
  would a colleague's. Concrete scenarios (`Then the result is "hi-there"`)
  produce far better tests than vague ones (`Then the output is correct`).
- **The trace** (`cognitive_trace: true`) makes the model list the spec's
  requirements, what the test actually asserts, and the gaps between them
  before it writes code. It is checked for structure, not truth: it makes
  the model's reasoning reviewable, not correct.

## RED, GREEN, REFACTOR, then LEARN

TDD stops at REFACTOR. With a person at the keyboard that's enough: they
remember the mistake. A model doesn't, so a plain RED/GREEN/REFACTOR loop
makes the same mistake in every build. ACEZero adds a fourth step, LEARN,
which turns each cycle into lessons for the next one.

**When it runs:** after every cycle that passes, after GREEN has spent all
its retries without passing, and after RED's test has been rejected on
every attempt. It doesn't run on security or policy aborts, which say
nothing about the code.

**What it does:**

1. The **Reflector** reads the cycle's test, code and sandbox output and
   works out the root cause: what made it pass, or why it kept failing.
2. The **Curator** turns that into short rules and adds them to the
   project's playbook, leaving out any that repeat a rule already there.
   Each lesson is recorded in the audit trail (`PATTERN_LEARNED`).
3. The next GREEN is given the playbook's rules in its prompt. With
   `cognitive_trace: true`, its trace must acknowledge each reviewed
   (curated) rule by id before it writes code.

**What keeps the playbook from filling with bad lessons:**

- Each section of the playbook has a size limit. When it's full, a new
  lesson replaces the weakest unproven rule, never a curated rule or one
  with a record of helping.
- With `cgr3_retrieval: true`, GREEN gets only the rules relevant to the
  scenario, and each rule it was given is marked helpful when the tests
  pass and harmful when they fail. A rule with more harmful marks than
  helpful ones is among the first replaced.
- New playbooks start from the curated rules shipped with the package,
  not from nothing.
- Your own fixes feed the same playbook (see
  [Learning from your fixes](#learning-from-your-fixes)).

**Limits:** lessons are written by a model, so a lesson can be wrong. The
scoring is off by default; turn it on in `.ace/config.yaml` for real work. Read the playbook as you would the
generated tests: it lives in `~/.acezero/data/playbooks/<playbook_id>.json`.
`--no-learn` skips LEARN for a quick build.

## Requirements

| You need | Why |
|---|---|
| Python 3.11+ | ACEZero itself |
| [Podman](https://podman.io/docs/installation), rootless | Every generated test and implementation runs in a container with no network, never on your host |
| An LLM | The [Claude Code](https://claude.com/claude-code) CLI (logged in, no API key needed), an API key for OpenRouter, Anthropic, OpenAI, DeepSeek or Together AI, or a local Ollama |

## Install

ACEZero isn't on PyPI yet. Until its first release, install it from a
clone:

```bash
git clone https://github.com/carlhuxley/acezero.git
pipx install ./acezero              # or: uv tool install ./acezero
```

That puts `ace` (the CLI) and `ace-mcp` (the MCP server) on your PATH in
their own environment. `pip install ./acezero` into a virtualenv works
too. Add extras with `pipx install './acezero[dashboard]'`:

| Extra | Adds |
|---|---|
| `dashboard` | `ace dashboard` and `ace tdd --watch`, a live terminal view of a build |
| `simulation` | The PyBullet simulation pod and `ace view --video` |
| `embeddings` | Semantic playbook retrieval with a local sentence-transformers model |
| `postgres` | Postgres playbook storage instead of JSON files |
| `dev` | pytest, pytest-asyncio, pytest-mock, Bandit and ruff, for working on ACEZero |

### Build the sandbox images

Generated code runs only inside Podman images that ACEZero builds locally
from definitions shipped in the package. Build them once:

```bash
ace setup                  # the Python image
ace setup --all            # also TypeScript, Go, Rust and the simulation image
```

`--typescript`, `--go`, `--rust` and `--simulation` pick individual images;
`--dry-run` shows the `podman build` commands without running them.
Without the Python image, the first RED phase fails with a Podman error
about the missing image.

### Choose a model

The quickest start is the Claude Code CLI: pass `--model claude-cli` (or
`claude-cli/haiku`) and no key is needed. It is also the slowest: every
model call starts a new `claude` process, a few seconds before the model
begins, and a cycle makes several calls. An API provider skips that.

For an API provider, put its settings in a `.env` file in ACEZero's home
directory, `~/.acezero/` ([`.env.example`](.env.example) lists them):

```bash
mkdir -p ~/.acezero
cat > ~/.acezero/.env <<'EOF'
DEFAULT_LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=sk-or-...
EOF
```

`--model <provider>/<model>` on the command line overrides it for one run,
for example `--model openrouter/qwen/qwen3-coder` or
`--model ollama/qwen3-coder:30b`.

## Your first build

```bash
mkdir -p ~/hello-ace/features
cat > ~/hello-ace/features/slugify.feature <<'EOF'
Feature: Slugify
  Turn a title into a URL-safe slug.

  Scenario: Lowercases and joins words with hyphens
    Given the title "Hello World"
    When slugify is called
    Then the result is "hello-world"

  Scenario: Strips punctuation
    Given the title "Hi, there!"
    When slugify is called
    Then the result is "hi-there"
EOF

ace tdd --project ~/hello-ace --model claude-cli/haiku --no-learn 2>ace.log
```

`2>ace.log` keeps the detailed log out of the way. It takes about a
minute; each scenario is shown as it starts and how it ended. If the run
ends without the summary below, the reason is at the end of `ace.log`.

```
  [1/2] Lowercases and joins words with hyphens
        passed in 20s · 1 GREEN attempt · $0.0016
  [2/2] Strips punctuation
        passed in 19s · 1 GREEN attempt · $0.0019

  Done — 2 cycle(s)
    test:            /home/you/hello-ace/tests/test_slugify.py
    implementation:  /home/you/hello-ace/src/slugify.py
    cost:            2 cycles (2 passed, 0 already satisfied, 0 failed), 2 GREEN attempts, 13728 tokens, $0.0034
```

There is one cycle per scenario. A failed one shows why, for example
`failed in 1m 12s · 3 GREEN attempts · $0.0110 — GREEN phase failed (TEST_FAILED)`. `Done` means every scenario passed in the
sandbox; `Incomplete` means at least one did not, and the files hold only
the cycles that passed. `--no-learn` skips the LEARN phase for a quicker
first try; drop the flag for real work, so ACEZero learns from the build.
The `cost` line is the build's
tokens and the cost the model provider reported (see
[Cost and survival of each build](#cost-and-survival-of-each-build)).

The [getting-started guide](docs/GETTING_STARTED.md) covers writing feature
files that build well, every option, per-project configuration and
troubleshooting.

## Commands

| Command | What it does |
|---|---|
| `ace tdd` | Build one feature, or every feature in `features/`, scenario by scenario |
| `ace project <spec>` | Split a plain-text spec into modules and build them in dependency order (`--plan-only` to see the plan first) |
| `ace report [--feature <file>] [--json]` | Each build's cost, attempts and outcome, and how much of the code it wrote is still there |
| `ace learn-from-commit <sha> --feature <file>` | Package what ACEZero generated next to what you finally committed, for a judge to review |
| `ace apply-directive <file>` | Apply a reviewed curation directive to the playbook |
| `ace dashboard` | Live view of a build running against the same project |
| `ace watch` | Watch builds in a browser: serves the project's build event logs to a page on 127.0.0.1, live or replayed |
| `ace view <attempt>` | Inspect an archived simulation attempt, optionally as a video |
| `ace setup` | Build the Podman sandbox images |
| `ace-mcp` | Run the MCP server over stdio, for Claude Code and other MCP clients |

## Learning from your fixes

When you fix generated code by hand, ACEZero can learn from the difference:

1. `ace learn-from-commit` packages what it generated next to what you
   committed.
2. A judge (you, by hand, or any program you plug in) writes a curation
   directive: which learned rules to retire and which lessons to add.
   ACEZero does not ship a judge.
3. `ace apply-directive`, run after a person has reviewed the directive,
   applies it through ACEZero's own playbook write path and records each
   change in the audit trail.

The directive format is documented in [docs/DIRECTIVES.md](docs/DIRECTIVES.md).
New playbooks start from a small set of reviewed rules shipped with the
package.

## Cost and survival of each build

Whether generated code is worth what it cost depends on two numbers most
tools do not give you: what a build actually cost, and how much of what it
wrote you kept. ACEZero records both.

Every TDD cycle records its tokens, LLM calls and the cost the provider
reported in the audit log. `ace tdd` totals them for the build, prints a
`cost` line and keeps the totals with the build's snapshot in
`.ace/runs/`. `ace report` reads them back later:

```
$ ace report --feature features/slugify.feature
features/slugify.feature  claude-cli/haiku  built 2026-11-07 (12 days ago)  passed
  2 cycles (2 passed, 0 already satisfied, 0 failed), 2 GREEN attempts, 41250 tokens, $0.0213
  src/slugify.py: 9/11 lines survive (82%)
  tests/test_slugify.py: 14/14 lines survive (100%)
  overall: 23/25 lines survive (92%), $0.000926 per surviving line
```

Without `--feature` it reports every recorded build; `--json` gives the
same as data.

What the numbers mean, and what they do not:

- **Costs are only what the provider reported.** ACEZero has no price list
  and never estimates. A call that reported no cost is counted as
  unpriced, shown as "(N of M calls unpriced)", never as free, and a build
  with no priced call reads "cost unknown". The Claude CLI reports what the
  same calls would cost through the API; on a subscription that is not
  money spent.
- **Survival counts only the lines a build added or changed,** compared
  with the files as they are now. Lines that were there before the build
  are never counted, so editing a large existing module does not make a
  build look better than it was.
- **Survival matches lines, not intent.** A generated line counts as kept
  when the same text is still in the file, so a line rewritten word for
  word by later work, or a common line such as `return None`, can count
  as kept. A renamed file counts as deleted. Read survival as how much of
  the build's text is still there, not as a verdict on its quality.
- A snapshot covers the latest `ace tdd` run of a feature, so a feature
  built in several runs (`--skip-passed`) reports the last one.

## ACEZero builds itself

ACEZero is used to build its own codebase. About 30 of its modules,
including the cognitive trace, the RED guard, the refactor scope and the
learning-loop tools, were built or changed by `ace tdd` directly from the
Gherkin specs in `features/`.

This isn't zero-touch. Generated code is kept only after review, and
often after fixes by hand: requirements the generated tests didn't check,
tests fitted too closely to the code, and code that didn't meet the
project's standards.

Those fixes feed the learning loop. `ace learn-from-commit` packages what
ACEZero generated next to what was finally committed. A judge (a person, or
any program you plug in) turns the difference into a curation directive,
and after a person reviews it, `ace apply-directive` adds the new lessons to
the playbook and retires the rules that misled the build. ACEZero's own
development uses the same loop, so the rules new playbooks start from are
the ones that survived that review.

## Beyond code: the simulation pod

The `simulation` extra adds a pod whose check is a headless PyBullet
simulation rather than a test runner. A Gherkin spec states physical bounds
(for example a peak force, or a final position error within so many steps);
code extracts them from the spec, so the model never writes its own checks;
and a generated controller passes only if the simulation stays within them.
Scenarios include peg-in-hole insertion, a tactile variant with a wrist
force/torque sensor, and trajectory following.

A pass means the controller satisfies those bounds in PyBullet's rigid-body
model, not that it will on real hardware.

## MCP Server (Claude Code integration)

`ace-mcp` is an MCP server over stdio, so Claude Code or any other MCP
client or agent harness can ask ACEZero for guidance from its playbook, or
have it build features in the sandbox and get back the tested result.

With ACEZero installed (see [Install](#install)), one command adds it to
Claude Code:

```bash
claude mcp add acezero -- ace-mcp
```

For other clients, the same thing as configuration:

```json
{
  "mcpServers": {
    "acezero": {
      "command": "ace-mcp",
      "args": []
    }
  }
}
```

If ACEZero is already installed, use `"command": "ace-mcp"` with no
arguments. The building tools need the sandbox images (`ace setup`) and a
model (see [Choose a model](#choose-a-model)).

| Tool | What it does |
|---|---|
| `build_feature` | Build a Gherkin feature through RED, GREEN and REFACTOR in the sandbox |
| `build_project` | Plan a spec into modules and build them in dependency order |
| `evaluate_candidate` | Run given code against a given test file in the sandbox and return a scored verdict |
| `get_guidance` | Retrieve playbook rules relevant to a task, each with a verdict: apply, ask first, or skip |
| `query`, `get_playbook_info` | Search and describe the playbook |
| `learn`, `feedback` | Add a lesson, or mark a rule helpful or harmful |
| `list_providers` | List the configured model providers |

`ace-mcp --playbook <id>` picks the playbook; `--no-tdd` exposes only the
knowledge tools. See [acezero/mcp/README.md](acezero/mcp/README.md).

## Where things live

| What | Where |
|---|---|
| Generated tests and code | `<project>/tests/`, `<project>/src/` (or `test/`, `lib/` if they exist) |
| Per-cycle diagnosis after a failure | `<project>/src/attempts/*.reflection.json` |
| Project settings (optional) | `<project>/.ace/config.yaml` |
| Playbooks (learned rules) | `~/.acezero/data/playbooks/` |
| Audit trail | `~/.acezero/.local/audit.db` (SQLite, hash-chained) |
| API keys and model defaults | `~/.acezero/.env` |

Set `ACE_HOME` to keep ACEZero's own data somewhere else. When you run
ACEZero from a source checkout, its home is the checkout.

## Contributing, security and licence

- [CONTRIBUTING.md](CONTRIBUTING.md): development setup, tests and the
  pull-request process.
- [SECURITY.md](SECURITY.md): how to report a vulnerability. Please do not
  file security issues publicly.
- [ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md): the research ACEZero builds on.
- Licensed under the [Apache License 2.0](LICENSE); see also [NOTICE](NOTICE).
