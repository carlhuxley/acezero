# Contributing to ACEZero

Thank you for considering a contribution. ACEZero turns Gherkin specs into
tested code inside a sandbox, and learns from its builds and your fixes;
bug reports, feature ideas, docs and code are all welcome.

## Code of Conduct

### Our Standards

- Be respectful and inclusive
- Welcome newcomers and help them learn
- Focus on what's best for the project and community
- Accept constructive criticism gracefully
- Show empathy towards other community members

### Unacceptable Behavior

- Harassment, trolling, or discriminatory language
- Publishing others' private information
- Unprofessional conduct or personal attacks

## How to Contribute

### Reporting Bugs

**Before submitting a bug report:**
- Check existing issues to avoid duplicates
- Collect information about your environment (OS, Python version, dependencies)
- Try to reproduce the bug with minimal steps

**Bug Report Template:**
```markdown
**Description**: Clear description of the bug

**Steps to Reproduce**:
1. Step one
2. Step two
3. ...

**Expected Behavior**: What should happen

**Actual Behavior**: What actually happened

**Environment**:
- OS: [e.g., Ubuntu 22.04]
- Python: [e.g., 3.11.4]
- ACE Version: [e.g., 0.1.0]
```

### Suggesting Enhancements

We love feature ideas! Please:
- Use a clear, descriptive title
- Explain the problem this enhancement would solve
- Describe the proposed solution
- Consider alternative solutions
- Explain why this would be useful to most users

### Pull Requests

1. **Fork the repository** and create your branch from `main`
2. **Make your changes** following our code standards
3. **Add tests** for new functionality
4. **Update documentation** if needed
5. **Ensure tests pass**: `pytest`
6. **Submit your PR** with a clear description

**PR Template:**
```markdown
**What does this PR do?**
Brief description of changes

**Why is this needed?**
Problem this solves or feature this adds

**How was it tested?**
- [ ] Added unit tests
- [ ] Tested manually
- [ ] Updated documentation

**Related Issues**: #123
```


## Development Setup

### Prerequisites

- Python 3.11+
- Git
- [Podman](https://podman.io/docs/installation), rootless, for the tests
  that run the sandbox (they skip without it)
- Optional: [uv](https://github.com/astral-sh/uv) for faster installs

### Setup

```bash
git clone https://github.com/carlhuxley/acezero.git
cd acezero
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"          # add dashboard, simulation, embeddings or postgres as needed
pytest
```

With uv: `uv pip install -e ".[dev]"`.

Running from a source checkout, ACEZero keeps its own data (playbooks, the
local audit database, `.env`) in the checkout; the tests give every test a
throwaway `ACE_HOME` instead, so a test run never touches it.

### Sandbox images

Tests that exercise the sandbox need the harness images: `ace setup --all`
builds them (see [Build the sandbox images](README.md#build-the-sandbox-images)).

### Running Tests

```bash
pytest                                   # everything
pytest tests/test_seed_playbook.py       # one file
pytest -k slugify -v                     # by name, verbose
```

Tests marked `live` call a real model through the claude CLI, so their result
depends on the model's reply. They are skipped unless you ask for them:

```bash
ACE_LIVE_TESTS=1 pytest -m live          # only the live tests
```

### Code Quality

```bash
ruff check acezero/ tests/
```

## Code Standards

### Python Style

- Follow **PEP 8** style guide
- Use **type hints** for function signatures
- Write **docstrings** for public functions and classes
- Maximum line length: **100 characters**
- Start every Python file with the licence header (after any shebang line);
  `tests/test_license_headers.py` checks it:

  ```python
  # SPDX-FileCopyrightText: 2025 Carl Huxley
  # SPDX-License-Identifier: Apache-2.0
  ```

**Example:**
```python
def build_feature(
    gherkin_dir: Path,
    project_root: Path,
    source_dir: Path,
    test_dir: Path
) -> TDDResult:
    """Build feature using Gherkin-driven TDD.

    Args:
        gherkin_dir: Directory containing .feature files
        project_root: Root directory of target project
        source_dir: Directory for generated source code
        test_dir: Directory for generated tests

    Returns:
        TDDResult with build outcomes

    Raises:
        ValueError: If gherkin_dir does not exist
    """
    # Implementation here
```

### Testing Standards

- Write tests for all new functionality
- Use **pytest** framework
- Aim for **80%+ code coverage**
- Test both success and failure cases
- Use descriptive test names

**Example:**
```python
def test_a_missing_seed_file_gives_no_rules(tmp_path):
    """load_seed treats an absent seed file as an empty seed, not an error."""
    assert load_seed(tmp_path / "absent.json") == []
```

### Commit Messages

Follow conventional commits format:

```
<type>(<scope>): <subject>

<body>

<footer>
```

**Types:**
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation changes
- `test`: Adding or updating tests
- `refactor`: Code refactoring
- `chore`: Maintenance tasks

**Examples:**
```
feat(cli): add --scenario to build a single scenario

Lets `ace tdd` rebuild one scenario of a feature without rerunning
the others.

Closes #42
```


## AI-Assisted Development

### Policy

ACEZero welcomes contributions developed with AI assistance (ChatGPT, Claude, Copilot, etc.). However:

**Requirements:**
1. **Human Review**: All code must be reviewed and understood by a human
2. **Disclosure**: Mention AI assistance in PR description (optional but appreciated)
3. **Responsibility**: You take full responsibility for contributed code
4. **Testing**: AI-generated code must have tests like any other code

**Example PR Note:**
```markdown
**Development Notes:**
This feature was developed with AI assistance (Claude Code) for initial
implementation. All code has been reviewed, tested, and modified by human
contributors.
```

### Philosophy

We believe:
- AI is a tool that augments human capability
- Humans remain responsible for architecture, design, and quality
- Transparency builds trust
- The outcome matters more than the process
- AI-assisted development can be high quality when properly reviewed


## Project Structure

```
acezero/
├── acezero/                # The package
│   ├── agents/             # Language pods (Python, TypeScript, Go, simulation), TDD cycle runner, sandbox
│   ├── analytics/          # Token efficiency and cost/quality analysis
│   ├── audit/              # Hash-chained local audit trail (SQLite)
│   ├── cli/                # The `ace` command
│   ├── mcp/                # MCP server (`ace-mcp`) for Claude Code and other clients
│   ├── config/             # Settings and ACE's home directory
│   ├── harness/            # Sandbox image definitions (`ace setup` builds them)
│   ├── contracts/          # `ace project`: spec decomposition and module contracts
│   ├── core/               # Reflector and Curator (the LEARN phase)
│   ├── playbook/           # Playbooks, retrieval, seed rules, directives
│   ├── reliability/        # Playbook and cycle reliability analysis
│   ├── retrieval/          # Bullet retrieval
│   ├── storage/            # Schemas and optional Postgres storage
│   ├── ui/                 # Event stream and the `ace dashboard` TUI
│   └── utils/              # LLM clients, dependency graph, cognitive trace, helpers
├── tests/                  # pytest suite
├── features/               # Gherkin specs ACEZero's own modules were built from
└── docs/                   # User guides
```

## Documentation

Update the docs when you add a command or option, change configuration, or
change what a user sees:

- **README.md**: overview, install, quick start
- **docs/GETTING_STARTED.md**: the full user guide
- **docs/DIRECTIVES.md**: the curation directive format
- **Docstrings**: API documentation in code

## Getting Help

- **Issues**: https://github.com/carlhuxley/acezero/issues
- **Security issues**: see [SECURITY.md](SECURITY.md); do not file them as public issues

## License

By contributing to ACEZero, you agree that your contributions will be
licensed under the Apache License 2.0. See [LICENSE](LICENSE).
