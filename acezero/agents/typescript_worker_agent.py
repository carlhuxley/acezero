# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
TypeScriptWorkerAgent — code generation for TypeScript TDD cycles.

Mirrors WorkerAgent's interface but uses TypeScript-specific prompts:
- Tests use vitest globals (describe/it/expect) — no import needed for the runner
- Implementations use named exports so test files can import selectively
- Type annotations are required; strict mode is assumed
"""
from __future__ import annotations

import re

from acezero.agents.language_pod import PodSpec

_DEFAULT_HARD_RULES = [
    "Use camelCase for ALL identifiers — variables, parameters, properties, private fields. Never snake_case.",
    "Never use Math.random() as a default or fallback — callers must supply values explicitly.",
    "Never write a custom hash function (no djb2, no bitwise hash, no charCodeAt loops). Use crypto.createHash('sha256') only if the spec explicitly requires hashing; for IDs use crypto.randomUUID().",
    "No hardcoded stub IDs like 'ctx-001' or 'pb-existing' — generate IDs from crypto.randomUUID() or a counter.",
    "No Python idioms: no __enter__/__exit__, no to_dict/from_dict, no Python exception names.",
    "No `any` — type caught exceptions as `unknown` and type-guard before access.",
    "The test harness only has vitest and Node built-ins. Never import express, hono, fastify, supertest, axios, or any HTTP framework/client. Implement HTTP-style routes as plain exported functions taking typed request objects; tests call them directly.",
]

_TECH_STACK = {"language": "typescript", "testing": "vitest"}

_DEFAULT_TEST_RULES = [
    (
        "Assert PROPERTIES not exact value when multiple correct outputs exist "
        "(e.g. shortest paths, orderings, set members): use .length, structural checks, "
        "membership checks like result[0]===start and result[result.length-1]===end"
    ),
    (
        "Use toEqual or toBe only when there is provably ONE correct answer "
        "(arithmetic, deterministic transformations, unique key lookup)"
    ),
    (
        "Never assert a specific ordering when the algorithm may produce "
        "any valid result of equal quality"
    ),
]


class TypeScriptWorkerAgent:
    """Generates TypeScript code for each TDD phase given a PodSpec.

    Supports a two-pass escalation strategy: the first `escalate_after` green
    attempts use `llm_client` (fast/cheap); subsequent attempts use
    `fallback_client` (more capable) if one is provided.
    """

    def __init__(
        self,
        llm_client,
        playbook_manager=None,
        temperature: float = 0.0,
        fallback_client=None,
        escalate_after: int = 2,
        retrieval_service=None,
        team_id: str | None = None,
        project_id: str | None = None,
        project_path: str | None = None,
    ) -> None:
        self.llm_client = llm_client
        self._playbook_manager = playbook_manager
        self._temperature = temperature
        self._fallback_client = fallback_client
        self._escalate_after = escalate_after
        self._impl_attempts: dict[str, int] = {}
        # Optional acezero.retrieval.service.InstitutionalKnowledgeService (CGR3),
        # mirrors WorkerAgent's own retrieval_service (acezero#66).
        # None preserves the unconditional-dump behavior exactly.
        self._retrieval_service = retrieval_service
        # Real signal for RetrievalContext (acezero#66 gap 2) -- see
        # WorkerAgent's own fields of the same name for the full rationale.
        self._team_id = team_id
        self._project_id = project_id
        self._project_path = project_path
        # IDs from the most recent _get_hard_rules() call. _get_hard_rules()
        # is shared by all three phase prompts, but GREEN's own call is
        # always the last one before TypeScriptLanguagePod.run_green() reads
        # this, so it correctly reflects that phase's retrieval (mirrors
        # WorkerAgent.last_retrieved_bullet_ids, acezero/agents/worker_agent.py).
        self.last_retrieved_bullet_ids: list[str] = []

    def generate_test(self, spec: PodSpec, existing_code: str = "") -> str:
        prompt = self._test_prompt(spec, existing_code)
        response = self.llm_client.generate(prompt, temperature=self._temperature)
        return _extract_code(response.get("content", ""))

    def generate_implementation(
        self,
        spec: PodSpec,
        error_output: str = "",
        test_code: str = "",
    ) -> str:
        key = spec.test_file.name
        attempts = self._impl_attempts.get(key, 0)
        client = (
            self._fallback_client
            if self._fallback_client and attempts >= self._escalate_after
            else self.llm_client
        )
        self._impl_attempts[key] = attempts + 1
        prompt = self._impl_prompt(spec, error_output, test_code)
        response = client.generate(prompt, temperature=self._temperature)
        return _extract_code(response.get("content", ""))

    def generate_refactor(self, spec: PodSpec, current_code: str = "") -> str:
        prompt = self._refactor_prompt(spec, current_code)
        response = self.llm_client.generate(prompt, temperature=self._temperature)
        return _extract_code(response.get("content", ""))

    def generate_multi_file_patch(
        self,
        spec: PodSpec,
        *,
        existing_by_file: dict[str, str],
        error_output: str = "",
        test_code: str = "",
    ) -> str:
        """Coordinated SEARCH/REPLACE edit across multiple existing
        TypeScript files in one GREEN (follow-up to acezero#64).
        `existing_by_file` maps filename (as it must be referenced in the
        response's '### FILE:' markers) to that file's current content;
        acezero/utils/patcher.py's apply_multi_file_patch() applies the result.
        Returns the raw response text -- not code-fence-extracted, since
        the payload is SEARCH/REPLACE markers, not a source file."""
        prompt = self._multi_file_patch_prompt(spec, existing_by_file, error_output, test_code)
        response = self.llm_client.generate(prompt, temperature=self._temperature)
        return response.get("content", "")

    # --- prompt builders ---

    def _test_prompt(self, spec: PodSpec, existing_code: str) -> str:
        stem = spec.test_file.stem.replace(".test", "").replace("test_", "")
        parts = [
            f"Add ONE new failing vitest test for: {spec.feature_requirement}",
            f"Test file: {spec.test_file.name}",
            f"Implementation file: {spec.implementation_file.name}",
            "The new test must FAIL before any implementation exists (RED phase).",
            "Do NOT duplicate or overlap with any existing test.",
            "vitest globals (describe, it, test, expect, beforeEach) are available without imports.",
            f"Import the implementation with: import {{ ... }} from './{stem}';",
        ]
        if spec.gherkin_context:
            parts.append(
                f"\nAcceptance criteria (Gherkin — use exact values from relevant scenarios):\n"
                f"```gherkin\n{spec.gherkin_context}\n```"
            )
        hard_rules = self._get_hard_rules(spec.feature_requirement)
        if hard_rules:
            parts.append("\nHard constraints (violations cause automatic rejection):\n" + "\n".join(f"- {r}" for r in hard_rules))
        rules = self._get_test_rules()
        if rules:
            parts.append("\nAssertion rules:\n" + "\n".join(f"- {r}" for r in rules))
        if existing_code:
            parts.append(
                f"\nExisting tests (KEEP ALL of these unchanged):\n{existing_code}"
                "\n\nOutput the COMPLETE test file: all existing tests preserved, "
                "plus exactly ONE new failing test appended at the end."
            )
        else:
            parts.append("Output only valid TypeScript code.")
        return "\n".join(parts)

    def _impl_prompt(self, spec: PodSpec, error_output: str, test_code: str) -> str:
        parts = [
            "Write minimal TypeScript implementation to make the failing tests pass.",
            f"Implementation file: {spec.implementation_file.name}",
            "Use named exports. Strict TypeScript — all parameters and return types annotated.",
        ]
        hard_rules = self._get_hard_rules(spec.feature_requirement)
        if hard_rules:
            parts.append("\nHard constraints (violations cause automatic rejection):\n" + "\n".join(f"- {r}" for r in hard_rules))
        if test_code:
            parts.append(f"\nTest file to satisfy:\n```typescript\n{test_code}\n```")
        if error_output:
            # Truncate to avoid recursive prompt explosion when errors contain the prior prompt
            truncated = error_output[:3000] + "\n[truncated]" if len(error_output) > 3000 else error_output
            parts.append(f"\nTest failure output:\n{truncated}")
        parts.append("Output only valid TypeScript code.")
        return "\n".join(parts)

    def _refactor_prompt(self, spec: PodSpec, current_code: str) -> str:
        parts = [
            "Refactor the TypeScript implementation while keeping tests green.",
            f"Feature: {spec.feature_requirement}",
            f"Implementation file: {spec.implementation_file.name}",
        ]
        hard_rules = self._get_hard_rules(spec.feature_requirement)
        if hard_rules:
            parts.append("\nHard constraints (violations cause automatic rejection):\n" + "\n".join(f"- {r}" for r in hard_rules))
        if current_code:
            parts.append(f"\nCurrent code:\n{current_code}")
        parts.append("Output only the refactored TypeScript code.")
        return "\n".join(parts)

    def _multi_file_patch_prompt(
        self,
        spec: PodSpec,
        existing_by_file: dict[str, str],
        error_output: str,
        test_code: str,
    ) -> str:
        parts = [
            "Modify the EXISTING TypeScript files below so the whole test "
            "file passes, using SEARCH/REPLACE blocks -- do NOT output "
            "whole files. This change spans multiple files; coordinate the "
            "edits across all of them as needed, but only touch a file if "
            "it actually needs to change.",
            f"Feature: {spec.feature_requirement}",
        ]
        hard_rules = self._get_hard_rules(spec.feature_requirement)
        if hard_rules:
            parts.append("\nHard constraints (violations cause automatic rejection):\n" + "\n".join(f"- {r}" for r in hard_rules))
        for filename, content in existing_by_file.items():
            parts.append(f"\nExisting file ({filename}):\n```typescript\n{content}\n```")
        if test_code:
            parts.append(f"\nTest file to satisfy:\n```typescript\n{test_code}\n```")
        if error_output:
            truncated = error_output[:3000] + "\n[truncated]" if len(error_output) > 3000 else error_output
            parts.append(f"\nTest failure output:\n{truncated}")
        parts.append(
            "\nOutput ONLY one or more '### FILE: <filename>' sections, "
            "each followed by one or more SEARCH/REPLACE blocks, in this "
            "EXACT format, nothing else -- no prose, no markdown fence:\n\n"
            "### FILE: <filename>\n"
            "<<<<<<< SEARCH\n"
            "<exact existing lines to find, copied verbatim from that file above>\n"
            "=======\n"
            "<the replacement lines>\n"
            ">>>>>>> REPLACE\n\n"
            "Rules:\n"
            "- <filename> must be EXACTLY one of the file names given above, "
            "e.g. \"schemas.ts\" — not a path, not invented.\n"
            "- The SEARCH text must match a contiguous block of lines EXACTLY "
            "as they appear in that file above (same whitespace/indentation) -- "
            "copy it, don't retype it from memory.\n"
            "- Keep each block minimal: only the lines that change, plus just "
            "enough surrounding context to make the match unambiguous within "
            "that file (it must match exactly once).\n"
            "- Output multiple '### FILE:' sections to edit multiple files, "
            "and multiple SEARCH/REPLACE blocks within one section for "
            "multiple separate edits to that file.\n"
            "- Do not include a '### FILE:' section for a file that needs no change."
        )
        return "\n".join(parts)

    def _get_test_rules(self) -> list[str]:
        if not self._playbook_manager:
            return _DEFAULT_TEST_RULES
        try:
            bullets = self._playbook_manager.get_bullets("test_assertion_rules") or []
            return bullets if bullets else _DEFAULT_TEST_RULES
        except Exception:
            return _DEFAULT_TEST_RULES

    def _get_hard_rules(self, feature_requirement: str = "") -> list[str]:
        if self._retrieval_service is not None:
            try:
                from acezero.retrieval.schemas import RetrievalContext

                context = RetrievalContext(
                    team_id=self._team_id,
                    project_id=self._project_id,
                    project_path=self._project_path,
                    tech_stack=dict(_TECH_STACK),
                )
                response = self._retrieval_service.get_guidance_for_implementation(
                    feature_requirement, context=context,
                )
                pairs = [(rb.bullet.id, rb.bullet.content) for rb in response.apply]
            except Exception:
                pairs = None
            if pairs is not None:
                # A genuinely empty result (CGR3 ran, nothing cleared its
                # verdict) is a real answer, not a failure -- only an
                # exception from the retrieval call falls through below.
                # Unlike WorkerAgent's strategies_and_hard_rules (no
                # baseline at all when empty), _DEFAULT_HARD_RULES are
                # universal TypeScript style/safety rules meant to apply
                # regardless of task-specific relevance, so an empty CGR3
                # result still falls back to them rather than leaving GREEN
                # with zero hard constraints.
                self.last_retrieved_bullet_ids = [bullet_id for bullet_id, _ in pairs]
                return [content for _, content in pairs] or _DEFAULT_HARD_RULES
        if not self._playbook_manager:
            self.last_retrieved_bullet_ids = []
            return _DEFAULT_HARD_RULES
        try:
            pairs = self._playbook_manager.get_bullets_with_ids("strategies_and_hard_rules") or []
        except Exception:
            self.last_retrieved_bullet_ids = []
            return _DEFAULT_HARD_RULES
        if not pairs:
            self.last_retrieved_bullet_ids = []
            return _DEFAULT_HARD_RULES
        self.last_retrieved_bullet_ids = [bullet_id for bullet_id, _ in pairs]
        return [content for _, content in pairs]


_TS_CODE_START = re.compile(
    r"^(import\s|export\s|const\s|let\s|var\s|function\s|async function\s|class\s|interface\s|type\s)",
    re.MULTILINE,
)


def _extract_code(content: str) -> str:
    for lang in ("typescript", "ts", ""):
        # Closing fence = a line of its own; code may hold ``` in a string (#101).
        pattern = rf"```{lang}\n(.*?)^[ \t]*```[ \t]*$" if lang else r"```\w*\n(.*?)^[ \t]*```[ \t]*$"
        match = re.search(pattern, content, re.DOTALL | re.MULTILINE)
        if match:
            return match.group(1).strip()
    # Unclosed fence
    match = re.search(r"```(?:\w+)?\n(.*?)$", content, re.DOTALL)
    if match:
        return match.group(1).strip()
    # No fence at all -- the LLM occasionally skips it and replies with a
    # conversational preamble directly followed by source. Drop everything
    # before the first line that's actually TypeScript.
    code_match = _TS_CODE_START.search(content)
    if code_match:
        return content[code_match.start():].strip()
    return content.strip()
