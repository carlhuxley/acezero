# Getting Started with the `ace` CLI

This guide gets you from installing ACEZero to it building working, tested
code in your own project, then covers the everyday options. For *what
ACEZero is*, see the [README](../README.md).

**The one-sentence model:** you describe behaviour in a Gherkin `.feature`
file; `ace tdd` writes a failing test for one scenario (RED), writes code
until it passes (GREEN), tidies it (REFACTOR), and repeats for every
scenario — all inside a locked-down Podman container. Only code that passes
in the sandbox is written to your project. After each cycle, a
Reflector/Curator pass (LEARN) records what made it pass, or why it kept
failing, as rules in a *playbook*, so the next run starts with those
lessons.

---

## 1. One-time setup

### Prerequisites

| You need | Why |
|---|---|
| Python 3.11+ | ACEZero itself |
| [Podman](https://podman.io/docs/installation) (rootless) | Every generated test and implementation runs inside a container, never on your host |
| An LLM | Either the [Claude Code](https://claude.com/claude-code) CLI (`claude`, logged in — no API key needed) **or** an API key / local Ollama (see [§5](#5-choosing-a-model)) |

### Install

ACEZero isn't on PyPI yet, so install it from a clone:

```bash
git clone https://github.com/carlhuxley/acezero.git
python -m venv .venv
source .venv/bin/activate
pip install -e ./acezero              # add [dashboard] for the live TUI, see §6
```

The `ace` command is installed into the virtualenv; the examples below
assume it's activated.

LLM settings go in a `.env` file in ACEZero's home directory: `~/.acezero/`
for an installed package, the repository root when running from a clone,
or wherever `ACE_HOME` points. `.env.example` in the repository lists the
settings. You don't need one if you pass `--model claude-cli`.

### Build the sandbox image

`ace tdd` runs everything in `localhost/ace-harness:latest`. Build it once
(the definition ships with ACEZero; `ace setup --all` also builds the
TypeScript, Go, Rust and simulation images):

```bash
ace setup
```

It's a small `python:3.12-slim` image with pytest, bandit, and pydantic.
Without it, the first RED phase fails with a Podman error about the
missing image.

### Check it works

```bash
ace --help          # lists: tdd, project, report, view, dashboard, watch, learn-from-commit, apply-directive, setup
podman images | grep ace-harness
```

> Playbooks (what ACEZero has learned) live in `data/playbooks/` and the audit
> trail in `.local/audit.db`, both under ACEZero's home directory (see above),
> wherever you run `ace` from. Point it at a project with `--project`, or
> `cd` into the project and omit the flag.

---

## 2. Your first build (about a minute)

**1. Make a project with a feature file.** ACEZero expects a `features/`
directory; `src/` and `tests/` are created if missing.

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
```

**2. Build it:**

```bash
ace tdd --project ~/hello-ace --model claude-cli/haiku --no-learn
```

- `--model claude-cli/haiku` uses your logged-in Claude Code session: no key
  needed, and Haiku is cheap (drop `/haiku` for the default model). Each call
  starts a new `claude` process, so it is slower than an API provider.
- `--no-learn` skips the Reflector/Curator pass, which is quicker for a first
  try. Drop it for real work: LEARN is how ACEZero improves.

**3. Read the result.** The `INFO` logging all goes to stderr. Add
`2>ace.log` to hide it and the summary on stdout looks like this:

```
Project:    /home/you/hello-ace
Playbook:   hello-ace (both)
Tests →     tests
Source →    src
Model:      claude-cli/haiku (--model override)
Feature:    features/slugify.feature

  [1/2] Lowercases and joins words with hyphens
        passed in 20s · 1 GREEN attempt · $0.0016
  [2/2] Strips punctuation
        passed in 19s · 1 GREEN attempt · $0.0019

  Done — 2 cycle(s)
    test:            /home/you/hello-ace/tests/test_slugify.py
    implementation:  /home/you/hello-ace/src/slugify.py
    cost:            2 cycles (2 passed, 0 already satisfied, 0 failed), 2 GREEN attempts, 13728 tokens, $0.0034
```

There's one cycle per scenario, shown as it starts and again when it ends,
with its time, GREEN attempts and cost; a failed one ends with why. `Done` means every scenario passed in the
sandbox. `Incomplete` means at least one didn't. The files on disk still
hold only the cycles that passed.

**Exit codes:** `0` all built · `1` something failed · `3` the LLM provider
hit a quota/session limit mid-run (results are partial; re-run after the
limit resets).

---

## 3. Writing feature files that build well

ACEZero turns the file name into its output paths:
`features/<stem>.feature` → `src/<stem>.py` + `tests/test_<stem>.py`.

**One scenario = one TDD cycle.** Keep each scenario to one observable
behaviour with exact values: `Then the result is "hi-there"` builds far
more reliably than `Then the output is correct`. When a feature uses
existing code, name its import paths and required fields in a comment at
the top of the file, since RED can't browse your code.

[Writing specs that build well](WRITING_SPECS.md) covers the rest: test
doubles, pinning what must not change, rules (`[R1]` / `@rule-R1`) that
make sure every requirement gets a test, and the mistakes that most often
make a build fail.

**Several features in one project.** With no `--feature`, `ace tdd` builds
every `features/*.feature`, alphabetically or in dependency order if you
tag them:

```gherkin
@depends_on(task)
Feature: Todo list
```

It stops at the first failing feature; add `--keep-going` to build the rest
anyway. Each feature then gets its own playbook (`<project>_<stem>`).

---

## 4. The commands

### `ace tdd`: build one feature (or all of them)

| Goal | Command |
|---|---|
| Build every feature in a project | `ace tdd --project ~/proj` |
| Build one feature | `ace tdd --project ~/proj --feature features/cart.feature` |
| Change an **existing** module instead of creating `src/<stem>.py` | `ace tdd --project ~/proj --feature features/cart_discount.feature --impl src/cart.py` |
| Let GREEN also patch other existing files in the same edit | `... --impl src/cart.py --edit src/pricing.py --edit src/models.py` |
| Patch instead of rewriting the whole file each GREEN | `--diff-editing` (implied by `--edit`) |
| Cap the number of cycles | `--max-iterations 10` (default 20) |
| Use a specific playbook | `--playbook-id my_team_rules` (default: project dir name) |
| Override the requirement text | `--requirement "..."` (single feature only) |
| Watch it live | `--watch` (needs `[dashboard]`, see §6) |
| Debug logging | `-v` |

`--feature` may point outside `--project`, which is handy for building a
spec into a scratch directory.

### `ace project`: plan and build a multi-module project from a spec

Write a plain-text spec and ACEZero's architect LLM splits it into modules with
dependencies.

```bash
cat > todo-spec.md <<'EOF'
A tiny in-memory to-do list library.
- A Task has a title and a done flag.
- A TodoList can add a task, mark a task done by title, and list pending tasks.
- A formatter renders the list as plain text lines like "[ ] buy milk" / "[x] call mum".
EOF

# 1. See the plan first (one LLM call, builds nothing)
ace project todo-spec.md --project ~/todo-app --model claude-cli/haiku --plan-only
```

```
Project plan — 3 module(s), build order:
  • task — Defines a ... dataclass Task with fields title (str) and done (bool, ...)
  • todo_list — Defines class TodoList with add_task(title) ...   ← task
  • formatter — Provides format_list(todo_list) ...   ← task, todo_list
```

```bash
# 2. Build it (asks "Build these 3 module(s)? [y/N]" unless you pass -y)
ace project todo-spec.md --project ~/todo-app --model claude-cli/haiku

# 3. If a module failed, fix the spec or config and pick up where it stopped
ace project todo-spec.md --project ~/todo-app --model claude-cli/haiku --resume
```

At the end ACEZero runs the whole test suite as an assembly check and writes
the dependency graph it actually built to `<project>/.ace/architecture_graph.json`
and `<project>/docs/ARCHITECTURE_GRAPH.md`.

**Skip the LLM planner:** if you already know the modules, give one
`contracts/<module>.contract.yml` per module (each with `module:`,
`description:`, `depends_on: [...]`, plus the exact interface) and use
`ace project --from-spec-dir path/to/spec`. The contract format is defined
and validated in `acezero/contracts/module_contract_schema.py`.

### `ace dashboard`: live mission control

```bash
ace dashboard --project ~/proj     # in a second terminal
```

It shows the sandbox state, the live RED/GREEN/REFACTOR output, playbook
changes, and the audit chain for any `ace tdd`/`ace project` run against
the same `--project`. Use `ace tdd --watch` instead to get the same view in
one terminal.

### `ace view`: inspect a simulation attempt

This one is for SimulationPod (physics-verified) builds only. It prints an
archived attempt's telemetry and the Reflector's diagnosis, and can render
a video:

```bash
ace view src/attempts/<attempt>.json [--video --trust-attempt] [--speed 4]
```

Viewing never runs the attempt's code. The video does: it replays the
model-written controller on your machine, outside the sandbox, so it needs
`--trust-attempt`.

---

## 5. Choosing a model

The model is picked in this order, first match wins:

1. **`--model`** on the command line
2. **`candidate_models:`** in `<project>/.ace/config.yaml`: the project's
   model, as a one-entry list. List exactly one; with more, `ace` stops
   with an error.
3. **`.env`** `DEFAULT_LLM_PROVIDER` + that provider's `*_DEFAULT_MODEL`

`--model` values take the form `<provider>/<model>`:

| Example | Needs |
|---|---|
| `claude-cli`, `claude-cli/haiku`, `claude-cli/sonnet` | `claude` CLI logged in; no key. Each call spawns a subprocess (~2.5 s overhead) |
| `openrouter/qwen/qwen3-coder` | `OPENROUTER_API_KEY` in `.env` |
| `ollama/qwen3-coder:30b` | Ollama running at `OLLAMA_BASE_URL` |
| `anthropic/<model>`, `openai/<model>`, `deepseek/<model>`, `togetherai/<model>`, `vllm/<model>` | the matching `*_API_KEY` |

> The shipped `.env.example` defaults to `DEFAULT_LLM_PROVIDER=ollama`. If
> you don't run Ollama, either pass `--model` every time or change that line.

---

## 6. Per-project configuration: `.ace/config.yaml`

This file is optional and lives in the *target* project. Every key has a
default. The example shows the keys most projects use, not every one:
per-cycle model routing (`model_ladder` and related keys) and
`repair_model` are left out.

```yaml
# Where learned lessons go (default: the project directory's name)
playbook_id: my_project
max_iterations: 20

# The project's model (see §5): exactly one entry.
candidate_models: [openrouter/qwen/qwen3-coder]

# ace project only: a different model per role (each falls back sensibly)
architect_model: claude-cli/sonnet
worker_model: claude-cli/haiku
escalation_model: claude-cli/sonnet   # one last try after repairs run out

diff_editing: false      # true = SEARCH/REPLACE patching instead of whole-file GREEN
cgr3_retrieval: false    # true = retrieve only relevant playbook bullets, and score each one
                         #   helpful or harmful by whether the tests then pass

# Sandbox: "flat" mounts files by basename (simple projects);
# "package" mounts the real tree so `from src.x import y` works.
sandbox_layout: flat
src_dir: src             # the package root, if it isn't src/ or lib/ (e.g. mypkg)
sandbox_packages: []     # extra pip packages your code imports, e.g. [sqlalchemy, httpx]

# Comment lines put at the top of every .py file a build creates, or takes
# them from; existing files without them are left alone. Default: none.
license_header:
  - "# SPDX-FileCopyrightText: 2026 Your Name"
  - "# SPDX-License-Identifier: MIT"
```

For a package-structured project whose code lives in `mypkg/` and imports
itself as `mypkg.*`, set `sandbox_layout: package` and `src_dir: mypkg`, and
list its third-party imports in `sandbox_packages`. That is how ACEZero builds
its own modules.

**Optional extras:**

```bash
pip install -e './acezero[dashboard]'     # ace dashboard / ace tdd --watch
pip install -e './acezero[simulation]'    # SimulationPod + ace view --video
```

---

## 7. Where things end up

| What | Where |
|---|---|
| Generated tests / code | `<project>/tests/test_<stem>.py`, `<project>/src/<stem>.py` (or `test/`, `lib/` if those exist) |
| Reflector diagnosis + Curator lessons per cycle | `<project>/src/attempts/<stem>_cycle<N>.reflection.json` |
| Playbooks (learned lessons) | `<ACE home>/data/playbooks/<playbook_id>.json` |
| Audit trail | `<ACE home>/.local/audit.db` (SQLite) |
| Live-dashboard socket | `<project>/.ace/events.sock` (only while a dashboard is open) |

The `attempts/*.reflection.json` files are the first place to look when a
build comes back `Incomplete`. Each one has the Reflector's
`error_identification`, `root_cause`, and `correct_approach` for that cycle.

---

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `error: no .feature files found` | Put them in `<project>/features/` or pass `--feature` |
| RED fails instantly with a Podman image error | Build the harness image: `ace setup` (§1) |
| Connection refused to `localhost:11434` | `.env` defaults to Ollama; pass `--model` or change `DEFAULT_LLM_PROVIDER` |
| `HALTED: LLM provider quota/session limit` (exit 3) | Wait for the limit to reset and re-run; nothing after the failing call ran |
| GREEN keeps failing on `ImportError` for a third-party package | Add it to `sandbox_packages:` in `.ace/config.yaml`. The sandbox has no network, so packages are baked into a cached image |
| `from src.foo import ...` fails inside the sandbox | Set `sandbox_layout: package` |
| `ForbiddenImport: os` (or similar) | The import filter rejects generated code that imports some host-access modules. It steers the model away from them; it isn't the security boundary (the container is). Keep code that needs them in hand-written glue |
| Output is overwhelming | The logging is on stderr: `ace tdd ... 2>ace.log` leaves just the summary. `ace dashboard` gives a readable live view |

---

## Next steps

- **Use ACEZero from Claude Code:** the MCP server exposes `build_feature`,
  `build_project`, `get_guidance`, etc. See the README's
  [MCP Server](../README.md#mcp-server-claude-code-integration) section.
- **How specs become tests:** [`gherkin_driven_unit_tests.md`](gherkin_driven_unit_tests.md)
  and [`gherkin_extraction.md`](gherkin_extraction.md).
- **Learning from your fixes:** [`DIRECTIVES.md`](DIRECTIVES.md).
