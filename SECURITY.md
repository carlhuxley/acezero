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

ACEZero runs LLM-generated code as part of its TDD loop. Generated tests
and implementations execute only inside rootless Podman containers started
with `--network none`, `--cap-drop=all` and
`--security-opt no-new-privileges`, and pass a static security gate (Bandit
for Python, eslint-plugin-security for TypeScript, gosec for Go) and an
import filter before anything is written to your project.

## In scope

Reports in these areas are especially welcome:

- Escaping the container sandbox, or privilege escalation from it
- Bypassing the static security gate or the import filter before generated
  code is written to disk
- Injection or path traversal through LLM output: file paths, patches,
  generated code, or curation directives applied with `ace apply-directive`
- Tampering with the local audit trail (`acezero/audit/`) that its hash
  chain does not detect

The local audit trail is tamper-evident only against partial edits: someone
who can rewrite the whole SQLite file can regenerate a consistent chain.
Reports that rely only on that are known limitations, not vulnerabilities.

## Dependencies

The TypeScript harness (`acezero/harness/ts-harness/`) depends on vitest,
which has had advisories affecting its UI server. ACEZero runs vitest
headless (`vitest run`) inside a `--network none` container and never
starts the UI server.
