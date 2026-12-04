# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |
| `main`  | Yes       |

ACEZero is alpha software. Security fixes land on `main` and in the next
patch release.

## Reporting a Vulnerability

Please report vulnerabilities privately through GitHub. **Do not open a
public issue.**

1. Open the repository's **Security** tab.
2. Under "Security advisories", choose **Report a vulnerability**.
3. Describe the vulnerability and its impact, with step-by-step
   reproduction (a minimal proof of concept is ideal) and any relevant logs
   or payloads.

**What to expect:** an acknowledgment within 5 business days; if the report
is confirmed, a fix timeline agreed in the private advisory; and
coordinated disclosure once a fix is published. Please keep the report
confidential until then.

## What ACEZero does

ACEZero runs LLM-generated code as part of its TDD loop. During a build,
generated tests and implementations run only inside rootless Podman
containers started with `--network none`, `--cap-drop=all` and
`--security-opt no-new-privileges`, with a read-only workspace. Before
generated code is written to your project it must also pass a static
security gate (Bandit for Python, eslint-plugin-security for TypeScript,
gosec for Go).

The container is the security boundary. It keeps generated code off the
network and away from your files. It does not make a build's result
trustworthy if the generated code is written to game it; see the known
limitations below.

## Known limitations

These are deliberate scope limits or open work, not vulnerabilities:

- **The import filter is a guide, not a barrier.** It rejects generated
  Python that imports modules such as `os` or `subprocess`, to keep a
  cooperative model away from them. Determined code gets past it (string
  imports, re-exports such as `from pathlib import os`), and it doesn't run
  for TypeScript, Go or `ace project`'s batch path. The container, not the
  filter, protects your machine.
- **A pass is trusted, not proven.** For Python, a pulse passes only when
  pytest's own end-of-run report shows every collected test finished and
  none failed, so ending the process early (`os._exit(0)`,
  `pytest.exit(returncode=0)`) no longer turns a failing run into a pass.
  Code written to forge that report from inside the test process can still
  do so. The TypeScript, Go and simulation runners take the test runner's
  own result.
- **`ace view --video` runs an archived simulation controller on your
  machine,** outside the sandbox, to render it with PyBullet. It refuses
  unless you pass `--trust-attempt`. Plain `ace view` never runs it.
- **The local audit trail is tamper-evident only against partial edits.**
  Its hash chain has no key or signature: someone who can rewrite the
  whole SQLite file can regenerate a consistent chain.

## In scope

Reports in these areas are especially welcome:

- Escaping the container sandbox, or privilege escalation from it
- Bypassing the static security gate before generated code is written to
  disk
- Generated code that reaches your machine outside the cases above, for
  example by running on the host during a normal build or `ace view`
- Injection or path traversal through LLM output: file paths, patches,
  generated code, or curation directives applied with `ace apply-directive`
- Tampering with the local audit trail (`acezero/audit/`) that its hash
  chain does not detect, other than by rewriting the whole file

## Dependencies

The TypeScript harness (`acezero/harness/ts-harness/`) depends on vitest,
which has had advisories affecting its UI server. ACEZero runs vitest
headless (`vitest run`) inside a `--network none` container and never
starts the UI server.
