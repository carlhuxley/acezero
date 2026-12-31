# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
WorkerAgent — standalone LLM code-generation component.

Separates the prompt-building + LLM-calling concern from the TDD loop
orchestration. Receives feature context and optional constraints (playbook
bullets, AST context map) explicitly; returns code strings. File I/O and
test execution are the caller's (pod's) responsibility.
"""
from __future__ import annotations

import logging

from acezero.agents.import_filter import DEFAULT_BLOCKED_BUILTINS, DEFAULT_BLOCKLIST, SAFE_OS_ATTRS
from acezero.agents.language_pod import PodSpec
from acezero.agents.prompt_sections import prompt_sections
from acezero.utils.code_extraction import extract_code as _extract_code
from acezero.utils.cognitive_trace import split_reply
from acezero.utils.curated_rules import CURATED_TAG, curated_test_rules
from acezero.utils.refactor_scope import scope_note
from acezero.utils.rule_coverage import scenario_spec_rules
from acezero.utils.scenario_view import scenario_view

_PLAYBOOK_SECTION = "strategies_and_hard_rules"
_TEST_RULES_SECTION = "test_assertion_rules"

logger = logging.getLogger(__name__)

# WorkerAgent always generates for pytest-run Python (see PodmanRunner's
# `python -m pytest` invocation) -- fixed by this class's own design, not
# something a caller configures.
_TECH_STACK = {"language": "python", "testing": "pytest"}

# WorkerAgent.generate_refactor_patch's "nothing worth changing" reply.
NO_REFACTOR_CHANGES = "NO_CHANGES"

# features/refactor_size.feature (glue): REFACTOR's rule when the size check is on.
_REFACTOR_SIZE_RULE = (
    "A refactor that makes the code bigger is dropped. Size is counted in syntax "
    "nodes, so comments, docstrings and line breaks are free. Shrink the code or "
    "leave it: remove duplication and dead code, and inline a helper or constant "
    "used once. Do not split code into more functions or name a value used once."
)

# The sandbox's static import filter rejects these outright and does NOT retry,
# so every prompt has to warn the model up front (see acezero/agents/import_filter.py).
_SANDBOX_IMPORT_RULE = (
    "SANDBOX: adding these imports aborts the run — "
    f"{', '.join(sorted(DEFAULT_BLOCKLIST - {'os'}))}; "
    "one the file already imports may stay and be used. "
    f"os is allowed only for os.{', os.'.join(sorted(SAFE_OS_ATTRS))} "
    "(any other os attribute aborts the run); "
    f"{', '.join(sorted(DEFAULT_BLOCKED_BUILTINS))}() are blocked as calls. "
    "Use pathlib.Path for all filesystem work (mkdir(parents=True, exist_ok=True), "
    "write_text, read_text, exists); use pytest's tmp_path fixture for temp dirs."
)


def _flat_import_rule(spec: PodSpec) -> str:
    """Neither _test_prompt nor _impl_prompt stated any convention for
    importing sibling project modules, so the model guessed -- often a
    `src.`-qualified package path that doesn't exist in this project's flat
    layout (test/impl files as siblings, no package wrapper), failing every
    run at pytest collection before any test logic runs, with no retry able
    to recover since the same guess repeats. State it explicitly and
    concretely, naming this module, rather than leaving it to a prior."""
    if getattr(spec, "module_import_path", None):
        dotted = spec.module_import_path
        return (
            f"LAYOUT: this project is a package -- {spec.implementation_file.name} "
            f"is imported as `from {dotted} import ...`, and every other project "
            f"module by its full package path from the project root (e.g. "
            f"`from src.storage.schemas import DeltaBullet`). NEVER import a "
            f"project module by its bare filename (e.g. `from "
            f"{spec.implementation_file.stem} import ...` is wrong here) -- the "
            f"sandbox mounts the real package tree, not a flat directory."
        )
    stem = spec.implementation_file.stem
    return (
        f"LAYOUT: this project is flat — {spec.implementation_file.name} and every "
        f"sibling module live directly under the source directory, with no package "
        f"wrapper. Import this module as `from {stem} import ...`, and any other "
        f"project module the same way: `from other_module import ...`. NEVER "
        f"prefix a project-module import with `src.` or any other package/"
        f"directory name (e.g. `from src.{stem} import ...` is wrong) — that path "
        f"does not exist in the sandbox and fails at collection before any test "
        f"logic runs."
    )


def _trace_instructions(
    curated_ids: list[str], callers: list[str] = (), spec_rules: list[dict] = (),
) -> str:
    """The GREEN prompts' cognitive-trace requirement (features/
    cognitive_trace.feature): the format, the curated ids to acknowledge,
    the callers to acknowledge when there are any (part 3), the spec rules
    the scenario is tagged with (features/cognitive_trace_spec_rules.feature),
    and the instruction to implement every gap and rule. It shows no comments:
    parse_trace refuses "<!", and a model copies a template's comments."""
    if curated_ids:
        rules = (
            "Acknowledge exactly these curated rule ids, one <rule> each: "
            + ", ".join(curated_ids) + "."
        )
    else:
        rules = "No curated rules were given: leave <playbook_rules> empty."
    return (
        "\nCOGNITIVE TRACE (required): begin your reply with this block, before "
        "any code; then give the code exactly as instructed above. A reply with "
        "a ```python fence or a <<<<<<< SEARCH block before the trace is "
        "rejected. Do not add, omit, or reorder sections; element names are "
        "exact. Write &lt; for a literal \"<\"; never write \"<!\" (no "
        "comments or CDATA).\n"
        "<cognitive_trace>\n"
        "  <spec_requirements>\n"
        "    <requirement>each requirement the spec states for this change, "
        "including ones the test does not check</requirement>\n"
        f"{_SPEC_RULE_TEMPLATE if spec_rules else ''}"
        "  </spec_requirements>\n"
        "  <test_assertions>\n"
        "    <assertion>each thing the failing test actually asserts</assertion>\n"
        "  </test_assertions>\n"
        "  <gaps>\n"
        "    <gap>each requirement the test does not check, or a single "
        "\"none: REASON\"</gap>\n"
        "  </gaps>\n"
        "  <playbook_rules>\n"
        '    <rule id="RULE_ID">how this rule restricts this change</rule>\n'
        "  </playbook_rules>\n"
        "  <shapes>\n"
        '    <input name="PARAM">its type and meaning; zero or more</input>\n'
        "    <returns>the return shape; exactly one</returns>\n"
        "    <edge_case>an edge case; one or more</edge_case>\n"
        "  </shapes>\n"
        f"{_CALLERS_TEMPLATE if callers else ''}"
        "</cognitive_trace>\n"
        f"{rules}\n"
        f"{_callers_instruction(callers)}"
        f"{_spec_rules_instruction(spec_rules)}"
        "Then write code that satisfies ALL the requirements, explicitly "
        "including every gap and playbook rule you listed, not only what the "
        "test asserts. A missing, malformed or incomplete trace rejects the "
        "whole reply."
    )


_CALLERS_TEMPLATE = (
    "  <callers>\n"
    '    <caller module="MODULE">what it calls in the module you change, and '
    "how your change keeps that working</caller>\n"
    "  </callers>\n"
)


def _scenario_spec_rules(spec) -> list[dict]:
    """The rules spec's scenario is tagged with, from its Gherkin context."""
    return scenario_spec_rules(spec.gherkin_context, spec.scenario_name)


_SPEC_RULE_TEMPLATE = (
    '    <requirement rule="RULE_ID">the spec rule in your words, and how this '
    "change meets it, including inputs no example in the test uses</requirement>\n"
)


def _spec_rules_section(spec) -> str:
    """features/green_spec_rules.feature: the [Rn] rules the scenario is
    tagged with, for every GREEN prompt whether or not the trace is on; ""
    when it has none."""
    spec_rules = _scenario_spec_rules(spec)
    if not spec_rules:
        return ""
    return (
        "\nSpec rules this scenario must meet (from the spec's header; the test "
        "gives one example of each, and the code must meet the rule, not just "
        "the example):\n"
        + "".join(f"[{rule['id']}] {rule['text']}\n" for rule in spec_rules)
    )


def _spec_rules_instruction(spec_rules) -> str:
    """features/cognitive_trace_spec_rules.feature part 2: each tagged rule,
    already listed by _spec_rules_section, to state as <requirement rule="Rn">."""
    if not spec_rules:
        return ""
    return (
        "State each spec rule above as its own <requirement rule=\"ID\"> with "
        "exactly these ids: " + ", ".join(rule["id"] for rule in spec_rules)
        + ". Name no other id in a rule attribute.\n"
    )


def _callers_instruction(callers) -> str:
    """Part 3: name the callers GREEN was shown, each to acknowledge."""
    if not callers:
        return ""
    return (
        "Acknowledge exactly these modules that import the code you change, "
        "one <caller> each, by the path shown: " + ", ".join(callers) + ".\n"
    )


def _previous_attempts_instruction(previous_attempts: list[str] | None) -> str:
    """Format failed, unapplied attempts for the next prompt."""
    if not previous_attempts:
        return ""
    lines = [
        "\nYour earlier attempts in this cycle were NOT applied -- the module above is the version before them, and their + lines are not in it: base your change, and any SEARCH text, on the module above. Each was rejected; do not repeat one as it was:"
    ]
    for number, diff in enumerate(previous_attempts, start=1):
        if not diff.strip():
            lines.append(f"Attempt {number}: changed nothing.")
            continue
        earlier = None
        for index, prior in enumerate(previous_attempts[: number - 1], start=1):
            if prior == diff:
                earlier = index
                break
        if earlier is not None:
            lines.append(f"Attempt {number}: the same change as attempt {earlier}.")
        else:
            lines.extend([f"Attempt {number}:", "```diff", diff.rstrip(), "```"])
    lines.append("The failure output below is from your most recent attempt.")
    return "\n".join(lines)


def _failure_output_heading(error_output: str) -> str:
    """Distinguish rejected patches from test failures in prompt feedback."""
    if error_output.startswith("PATCH_APPLY_FAILED: "):
        return (
            "Patch failure output (your SEARCH/REPLACE blocks were rejected, "
            "so nothing was changed and no test ran):"
        )
    return "Test failure output:"


_DEFAULT_TEST_RULES = [
    (
        "Assert PROPERTIES not exact value when multiple correct outputs exist "
        "(e.g. shortest paths, orderings, set members): use len(), structural validity loops, "
        "membership checks like result[0]==start and result[-1]==end"
    ),
    (
        "Use == equality on the full result only when there is provably ONE correct answer "
        "(arithmetic, deterministic transformations, unique key lookup)"
    ),
    (
        "Never assert a specific path or ordering when the algorithm may produce "
        "any valid path of equal quality"
    ),
]


# features/red_test_view.feature (glue): the heading over the folded file.
_RED_TEST_VIEW_HEADING = (
    "Existing tests (already in the file; only the last two tests and the "
    "fixtures and helpers are shown whole, the other bodies are folded):"
)


def acceptance_criteria(spec: PodSpec) -> str:
    """RED's Gherkin section: the feature file with only this cycle's scenario
    (features/red_one_scenario.feature), or whole when it can't be told."""
    view = scenario_view(spec.gherkin_context, spec.scenario_name)
    scope = (
        "use exact values from relevant scenarios" if view == spec.gherkin_context
        else "this scenario only; use its exact values"
    )
    return f"\nAcceptance criteria (Gherkin — {scope}):\n```gherkin\n{view}\n```"


class WorkerAgent:
    """
    Generates code for each TDD phase given a PodSpec and optional context.

    Call generate_test for RED, generate_implementation for GREEN,
    and generate_refactor for REFACTOR. All methods return raw code strings.
    """

    def __init__(
        self, llm_client, playbook_manager=None, context_map=None, temperature: float = 0.0,
        retrieval_service=None, team_id: str | None = None, project_id: str | None = None,
        project_path: str | None = None, playbook_id: str | None = None,
        cognitive_trace: bool = False, refactor_size_check: bool = False,
        red_test_view: bool = False,
    ) -> None:
        self.llm_client = llm_client
        self.event_sink = None
        self._playbook_manager = playbook_manager
        # The playbook this run learns into, and so the only one its prompts
        # should read from. None reads every playbook on disk -- in this repo
        # ~43k tokens of unrelated projects' strategies in every GREEN prompt
        # and ~12k of their test rules in every RED one.
        self._playbook_id = playbook_id
        self._context_map = context_map
        self._temperature = temperature
        # Optional acezero.retrieval.service.InstitutionalKnowledgeService (CGR3).
        # When set, _get_bullets() asks it for context-ranked, verdict-filtered
        # guidance instead of dumping every bullet in the section -- see
        # None preserves the original unconditional-dump
        # behavior exactly, so this is additive, not a breaking change.
        self._retrieval_service = retrieval_service
        # Real signal for RetrievalContext -- until
        # now every retrieval_service call passed context=None, so CGR3's
        # team/tech_stack/project scoring dimensions (acezero/retrieval/
        # context_scorer.py) never had anything to score against. team_id
        # and project_id mirror ProjectConfig's own fields of the same name
        # (acezero/cli/config.py); tech_stack is this pod's own fixed toolchain,
        # not caller-configurable.
        self._team_id = team_id
        self._project_id = project_id
        self._project_path = project_path
        # IDs from the most recent _get_bullets() call (the GREEN/patch strategy
        # bullets, not test-rules bullets) -- pods read this right after calling
        # generate_implementation/generate_patch to attach it to the PhaseResult,
        # so TDDCycleRunner can put it on the CYCLE_COMPLETED audit payload.
        self.last_retrieved_bullet_ids: list[str] = []
        # .ace/config.yaml `cognitive_trace` (features/cognitive_trace.feature):
        # GREEN prompts require a trace block ahead of the code. The pod checks
        # last_reply against last_curated_ids -- the served ids that are
        # curated -- before anything is applied. False keeps today's prompts
        # and parsing exactly.
        self.cognitive_trace = cognitive_trace
        self.refactor_size_check = refactor_size_check
        # features/red_test_view.feature: RED sees the test file with all but
        # the last two test bodies folded. False shows the whole file.
        self.red_test_view = red_test_view
        self.last_curated_ids: list[str] = []
        # features/red_curated_rules.feature R4: ids of the reviewed rules
        # the last RED prompt showed.
        self._red_curated_ids: list[str] = []
        # Ids of the bullets _get_bullets last returned, in the same order,
        # so the GREEN prompts can show each rule with the id the cognitive
        # trace acknowledges (features/cognitive_trace.feature part 2).
        self.last_bullet_ids: list[str] = []
        self.last_reply = ""

    def generate_test(self, spec: PodSpec, existing_code: str = "") -> str:
        prompt = self._test_prompt(spec, existing_code)
        response = self._generate_response("generate_test", prompt)
        return _extract_code(response.get("content", ""))

    def generate_implementation(
        self,
        spec: PodSpec,
        error_output: str = "",
        module_context: str = "",
        failing_test_ids: list[str] | None = None,
        test_code: str = "",
        existing_code: str = "",
        previous_attempts: list[str] | None = None,
    ) -> str:
        if not module_context and self._context_map and failing_test_ids:
            module_context = self._context_from_map(failing_test_ids)
        bullets = self._get_bullets(spec.feature_requirement)
        prompt = self._impl_prompt(
            spec, error_output, module_context, bullets, test_code, existing_code,
            previous_attempts,
        )
        response = self._generate_response("generate_implementation", prompt)
        return _extract_code(self._code_reply(response.get("content", "")))

    def generate_refactor(self, spec: PodSpec, current_code: str = "", lint: str = "") -> str:
        prompt = self._refactor_prompt(spec, current_code, lint)
        response = self._generate_response("generate_refactor", prompt)
        return _extract_code(response.get("content", ""))

    def generate_refactor_patch(self, spec: PodSpec, current_code: str, lint: str = "") -> str:
        """REFACTOR as SEARCH/REPLACE blocks against `current_code`,
        or the literal NO_REFACTOR_CHANGES when nothing is worth changing.
        A whole-file regeneration of a large module came back truncated;
        blocks keep the response proportional to the edit. Returns the raw
        response text, like generate_patch."""
        prompt = self._refactor_patch_prompt(spec, current_code, lint)
        response = self._generate_response("generate_refactor_patch", prompt)
        return response.get("content", "")

    def generate_patch(
        self,
        spec: PodSpec,
        *,
        existing_code: str,
        error_output: str = "",
        test_code: str = "",
        previous_attempts: list[str] | None = None,
    ) -> str:
        """SEARCH/REPLACE-block edit of `existing_code` (acezero/utils/patcher.py
        applies it deterministically, host-side) rather than a whole-file
        rewrite. Returns the raw response text -- not code-fence-extracted,
        since the payload is SEARCH/REPLACE markers, not a source file."""
        bullets = self._get_bullets(spec.feature_requirement)
        prompt = self._patch_prompt(
            spec, existing_code, error_output, test_code, bullets, previous_attempts
        )
        response = self._generate_response("generate_patch", prompt)
        return self._code_reply(response.get("content", ""))

    def generate_multi_file_patch(
        self,
        spec: PodSpec,
        *,
        existing_by_file: dict[str, str],
        error_output: str = "",
        test_code: str = "",
        ran_by_file: dict[str, set[str]] | None = None,
    ) -> str:
        """Coordinated SEARCH/REPLACE edit across multiple existing files in
        one GREEN -- e.g. a change that spans an enum in
        one module and a method using it in another. `existing_by_file` maps
        filename (as it must be referenced in the response's '### FILE:'
        markers) to that file's current content; acezero/utils/patcher.py's
        apply_multi_file_patch() applies the result. Returns the raw
        response text, same as generate_patch()."""
        bullets = self._get_bullets(spec.feature_requirement)
        prompt = self._multi_file_patch_prompt(
            spec, existing_by_file, error_output, test_code, bullets, ran_by_file
        )
        response = self._generate_response("generate_multi_file_patch", prompt)
        return self._code_reply(response.get("content", ""))

    def _generate_response(self, method: str, prompt: str) -> dict:
        """Emit prompt metadata, then request a response from the LLM."""
        self._emit_prompt_context(method, prompt)
        return self.llm_client.generate(prompt, temperature=self._temperature)

    def _emit_prompt_context(self, method: str, prompt: str) -> None:
        """Send prompt size and section metadata to the optional event sink."""
        if self.event_sink is None:
            return
        if method == "generate_test":
            # features/red_curated_rules.feature R4: RED reports the reviewed
            # rules its prompt showed, and leaves GREEN's retrieval state alone.
            bullet_ids, curated_ids = [], list(self._red_curated_ids)
        else:
            bullet_ids = list(self.last_retrieved_bullet_ids)
            curated_ids = list(self.last_curated_ids)
        data = {
            "method": method,
            "chars": len(prompt),
            "approx_tokens": (len(prompt) + 3) // 4,
            "sections": prompt_sections(prompt),
            "bullet_ids": bullet_ids,
            "curated_ids": curated_ids,
        }
        try:
            self.event_sink("prompt_context", data)
        except Exception:
            logger.warning("Prompt context event sink failed", exc_info=True)

    def _code_reply(self, content: str) -> str:
        """A GREEN reply with its cognitive trace removed, so fence extraction
        and SEARCH/REPLACE parsing read it as before; the raw reply is kept in
        last_reply for the pod's check. Unchanged when the trace is off."""
        self.last_reply = content
        if not self.cognitive_trace:
            return content
        return split_reply(content)["code_reply"]

    # --- prompt builders ---

    def _test_prompt(self, spec: PodSpec, existing_code: str) -> str:
        parts = [
            f"Add exactly ONE new pytest test for: {spec.feature_requirement}",
            f"Test file: {spec.test_file.name}",
            # features/red_guard.feature: run_red rejects a rewrite with no
            # new test, so "it must fail" can no longer be met by adding
            # nothing for a scenario the code already handles.
            # features/red_one_scenario.feature: told to fail, RED tested another
            # scenario when the code already handled this one.
            "Test this scenario and no other. If the code already does what it "
            "asks, the test will pass, and that is fine: the cycle is recorded "
            "as already satisfied. Never reply without a new test.",
            "Give it a unique name and do not repeat an existing test's case.",
            _SANDBOX_IMPORT_RULE,
            _flat_import_rule(spec),
        ]
        if spec.gherkin_context:
            parts.append(acceptance_criteria(spec))
        if spec.dependency_context:
            parts.append(f"\n{spec.dependency_context}")
        guidance = self._curated_test_guidance()
        self._red_curated_ids = [entry["id"] for entry in guidance["served"]]
        if guidance["served"]:
            parts.append(
                "\nReviewed test rules (a person approved each one; follow every one):\n"
                + "\n".join(f"- [{e['id']}] {e['content']}" for e in guidance["served"])
            )
        rules = self._get_test_bullets(
            served={entry["content"] for entry in guidance["served"]}
        )
        if rules:
            parts.append("\nAssertion contract rules:\n" + "\n".join(f"- {r}" for r in rules))
        if spec.error_output:
            # Set only on a RED retry: TDDCycleRunner hands back why the last
            # attempt was rejected (e.g. RED_INVALID: it broke in its own
            # fixture setup) so the retry doesn't repeat the same mistake.
            parts.append(
                "\nYour previous test was rejected and was NOT written to disk. "
                "Fix this problem in the new test:\n" + spec.error_output
            )
        if existing_code:
            # features/red_append.feature: the pod appends the reply to the
            # file on disk, so a large file is never retyped.
            heading = "Existing tests (already in the file):"
            if self.red_test_view:
                from acezero.utils.red_test_view import red_test_view

                heading = _RED_TEST_VIEW_HEADING
                existing_code = red_test_view(existing_code)
            parts.append(
                f"\n{heading}\n{existing_code}"
                "\n\nOutput ONLY what to append to this file: the ONE new test, "
                "plus any import or helper it needs that the file lacks. Do not "
                "repeat the existing tests; they are kept as they are. To test a "
                "method of an existing Test class, write a top-level test instead."
            )
        else:
            parts.append("Output only valid Python code.")
        return "\n".join(parts)

    def _impl_prompt(
        self,
        spec: PodSpec,
        error_output: str,
        module_context: str,
        bullets: list[str],
        test_code: str = "",
        existing_code: str = "",
        previous_attempts: list[str] | None = None,
    ) -> str:
        if existing_code:
            lead = (
                "Extend the EXISTING module below so the whole test file passes. "
                "Keep every function, class, and import that the already-passing "
                "tests depend on — add to or refactor the code, do NOT rewrite it "
                "from scratch or drop anything. Output the COMPLETE updated module."
            )
        else:
            lead = "Write the minimal implementation to make the failing tests pass."
        parts = [
            lead,
            f"Feature: {spec.feature_requirement}",
            f"Implementation file: {spec.implementation_file.name}",
            _SANDBOX_IMPORT_RULE,
            _flat_import_rule(spec),
        ]
        if spec.dependency_context:
            parts.append(f"\n{spec.dependency_context}")
        if existing_code:
            parts.append(f"\nExisting module ({spec.implementation_file.name}):\n"
                         f"```python\n{existing_code}\n```")
        if test_code:
            parts.append(f"\nTest file to satisfy:\n```python\n{test_code}\n```")
        attempts_instruction = _previous_attempts_instruction(previous_attempts)
        if attempts_instruction:
            parts.append(attempts_instruction)
        if error_output:
            parts.append(f"\nTest failure output:\n{error_output}")
        if module_context:
            parts.append(f"\nModule context (AST signatures):\n{module_context}")
        if bullets:
            parts.append(self._guidance(bullets))
        if rules := _spec_rules_section(spec):
            parts.append(rules)
        if self.cognitive_trace:
            parts.append("Output the complete module in one ```python fence.")
            parts.append(_trace_instructions(
                self.last_curated_ids, spec.caller_modules, _scenario_spec_rules(spec),
            ))
        else:
            parts.append("Output only valid Python code.")
        return "\n".join(parts)

    def _patch_prompt(
        self,
        spec: PodSpec,
        existing_code: str,
        error_output: str,
        test_code: str,
        bullets: list[str],
        previous_attempts: list[str] | None = None,
    ) -> str:
        from acezero.utils.patcher import outline

        file_outline = outline(existing_code)
        parts = [
            "Modify the EXISTING module below so the whole test file passes, "
            "using SEARCH/REPLACE blocks -- do NOT output the whole file.",
            f"Feature: {spec.feature_requirement}",
            f"Implementation file: {spec.implementation_file.name}",
            _SANDBOX_IMPORT_RULE,
            _flat_import_rule(spec),
            *(
                [
                    f"\nOutline of {spec.implementation_file.name} "
                    f"(each def and class, with its lines):\n{file_outline}"
                ]
                if file_outline
                else []
            ),
            f"\nExisting module ({spec.implementation_file.name}):\n"
            f"```python\n{existing_code}\n```",
        ]
        if spec.dependency_context:
            parts.append(f"\n{spec.dependency_context}")
        if test_code:
            parts.append(f"\nTest file to satisfy:\n```python\n{test_code}\n```")
        attempts_instruction = _previous_attempts_instruction(previous_attempts)
        if attempts_instruction:
            parts.append(attempts_instruction)
        if error_output:
            heading = _failure_output_heading(error_output)
            parts.append(f"\n{heading}\n{error_output}")
        if bullets:
            parts.append(self._guidance(bullets))
        parts.append(
            "\nOutput ONLY one or more SEARCH/REPLACE blocks in this EXACT "
            "format, nothing else -- no prose, no markdown fence around the "
            "blocks themselves:\n\n"
            "<<<<<<< SEARCH\n"
            "<exact existing lines to find, copied verbatim from the module above>\n"
            "=======\n"
            "<the replacement lines>\n"
            ">>>>>>> REPLACE\n\n"
            "Rules:\n"
            "- The SEARCH text must match a contiguous block of lines EXACTLY "
            "as they appear above (same whitespace/indentation) -- copy it, "
            "don't retype it from memory.\n"
            "- Keep each block minimal: only the lines that change, plus just "
            "enough surrounding context to make the match unambiguous (it "
            "must match exactly once).\n"
            "- If the lines you SEARCH for could appear in more than one def or class, put "
            "'### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the "
            "module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n"
            "- If every match of the SEARCH text should change the same way, put '### ALL' "
            "on the line before '<<<<<<< SEARCH' instead.\n"
            "- Output multiple SEARCH/REPLACE blocks for multiple separate edits.\n"
            "- To add new code with nothing to anchor it to, SEARCH for the "
            "last line of the existing module and REPLACE it with itself plus "
            "the new code appended after."
        )
        if rules := _spec_rules_section(spec):
            parts.append(rules)
        if self.cognitive_trace:
            parts.append(_trace_instructions(
                self.last_curated_ids, spec.caller_modules, _scenario_spec_rules(spec),
            ))
        return "\n".join(parts)

    def _multi_file_patch_prompt(
        self,
        spec: PodSpec,
        existing_by_file: dict[str, str],
        error_output: str,
        test_code: str,
        bullets: list[str],
        ran_by_file: dict[str, set[str]] | None = None,
    ) -> str:
        parts = [
            "Modify the EXISTING files below so the whole test file passes, "
            "using SEARCH/REPLACE blocks -- do NOT output whole files. This "
            "change spans multiple files; coordinate the edits across all of "
            "them as needed, but only touch a file if it actually needs to change.",
            f"Feature: {spec.feature_requirement}",
            _SANDBOX_IMPORT_RULE,
            _flat_import_rule(spec),
        ]
        from acezero.utils.call_trace import mark_ran
        from acezero.utils.patcher import outline

        has_ran_marker = False
        for filename, content in existing_by_file.items():
            if filename.endswith(".py"):
                file_outline = outline(content)
                if ran_by_file is not None:
                    ran = ran_by_file.get(filename, set())
                    file_outline = mark_ran(file_outline, ran)
                if "[ran by the failing test]" in file_outline:
                    has_ran_marker = True
                if file_outline:
                    parts.append(
                        f"\nOutline of {filename} (each def and class, with its lines):\n"
                        f"{file_outline}"
                    )
            parts.append(f"\nExisting file ({filename}):\n```python\n{content}\n```")
        if test_code:
            parts.append(f"\nTest file to satisfy:\n```python\n{test_code}\n```")
        if error_output:
            heading = _failure_output_heading(error_output)
            parts.append(f"\n{heading}\n{error_output}")
        if bullets:
            parts.append(self._guidance(bullets))
        ran_marker_instruction = (
            "- An outline line marked [ran by the failing test] is a def the failing test called before it failed, or a class holding one.\n"
            if has_ran_marker else ""
        )
        parts.append(
            "\nOutput ONLY one or more '### FILE: <filename>' sections, each "
            "followed by one or more SEARCH/REPLACE blocks, in this EXACT "
            "format, nothing else -- no prose, no markdown fence:\n\n"
            "### FILE: <filename>\n"
            "<<<<<<< SEARCH\n"
            "<exact existing lines to find, copied verbatim from that file above>\n"
            "=======\n"
            "<the replacement lines>\n"
            ">>>>>>> REPLACE\n\n"
            "Rules:\n"
            "- <filename> must be EXACTLY one of the file names given above, "
            "e.g. \"schemas.py\" — not a path, not invented.\n"
            "- The SEARCH text must match a contiguous block of lines EXACTLY "
            "as they appear in that file above (same whitespace/indentation) -- "
            "copy it, don't retype it from memory.\n"
            "- Keep each block minimal: only the lines that change, plus just "
            "enough surrounding context to make the match unambiguous within "
            "that file (it must match exactly once).\n"
            "- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from that file's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n"
            + ran_marker_instruction
            + "- Output multiple '### FILE:' sections to edit multiple files, "
            "and multiple SEARCH/REPLACE blocks within one section for "
            "multiple separate edits to that file.\n"
            "- To add new code with nothing to anchor it to, SEARCH for the "
            "last line of that file and REPLACE it with itself plus the new "
            "code appended after.\n"
            "- Do not include a '### FILE:' section for a file that needs no change."
        )
        if rules := _spec_rules_section(spec):
            parts.append(rules)
        if self.cognitive_trace:
            parts.append(_trace_instructions(
                self.last_curated_ids, spec.caller_modules, _scenario_spec_rules(spec),
            ))
        return "\n".join(parts)

    def _refactor_prompt(self, spec: PodSpec, current_code: str, lint: str = "") -> str:
        parts = [
            "Refactor the implementation while keeping tests green.",
            f"Feature: {spec.feature_requirement}",
            f"Implementation file: {spec.implementation_file.name}",
            _SANDBOX_IMPORT_RULE,
            _flat_import_rule(spec),
        ]
        if current_code:
            parts.append(f"\nCurrent code:\n{current_code}")
        if spec.dependency_context:  # cognitive_trace.feature part 3
            parts.append(f"\n{spec.dependency_context}")
        if lint:  # features/lint_feedback.feature
            parts.append(f"\n{lint}")
        if spec.refactor_scope is not None:  # features/refactor_scope_prompt.feature
            parts.append(f"\n{scope_note(spec.refactor_scope)}")
        if self.refactor_size_check:
            parts.append(_REFACTOR_SIZE_RULE)
        parts.append("Output only the refactored Python code.")
        return "\n".join(parts)

    def _refactor_patch_prompt(self, spec: PodSpec, current_code: str, lint: str = "") -> str:
        from acezero.utils.patcher import outline

        file_outline = outline(current_code)
        parts = [
            "Refactor the EXISTING module below for clarity without changing its "
            "behavior -- every test that passes now must still pass. Use "
            "SEARCH/REPLACE blocks; do NOT output the whole file.",
            f"Feature: {spec.feature_requirement}",
            f"Implementation file: {spec.implementation_file.name}",
            _SANDBOX_IMPORT_RULE,
            _flat_import_rule(spec),
            *(
                [
                    f"\nOutline of {spec.implementation_file.name} "
                    f"(each def and class, with its lines):\n{file_outline}"
                ]
                if file_outline
                else []
            ),
            f"\nExisting module ({spec.implementation_file.name}):\n"
            f"```python\n{current_code}\n```",
            # cognitive_trace.feature part 3: the callers block, as RED and GREEN get it
            *([f"\n{spec.dependency_context}"] if spec.dependency_context else []),
            *([f"\n{lint}"] if lint else []),  # features/lint_feedback.feature
            # features/refactor_scope_prompt.feature
            *([f"\n{scope_note(spec.refactor_scope)}"] if spec.refactor_scope is not None else []),
            "\nOutput ONLY SEARCH/REPLACE blocks in this EXACT format, nothing "
            "else:\n\n"
            "<<<<<<< SEARCH\n"
            "<exact existing lines, copied verbatim from the module above>\n"
            "=======\n"
            "<the replacement lines>\n"
            ">>>>>>> REPLACE\n\n"
            "The SEARCH text must match the module EXACTLY (same whitespace) and "
            "only once. Keep each block minimal.\n"
            "- If the lines you SEARCH for could appear in more than one def or class, put "
            "'### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the "
            "module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n"
            "- If every match of the SEARCH text should change the same way, put '### ALL' "
            "on the line before '<<<<<<< SEARCH' instead.\n"
            f"If the code needs no refactoring, output exactly {NO_REFACTOR_CHANGES} and nothing else.",
        ]
        if self.refactor_size_check:
            parts.append(f"{_REFACTOR_SIZE_RULE} If nothing makes it smaller, output {NO_REFACTOR_CHANGES}.")
        return "\n".join(parts)

    # --- context helpers ---

    def _get_bullets(self, feature_requirement: str = "") -> list[str]:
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
                curated_ids = [
                    rb.bullet.id for rb in response.apply if CURATED_TAG in (rb.bullet.tags or [])
                ]
            except Exception:
                pairs = None
            if pairs is not None:
                # A genuinely empty result (CGR3 ran and found nothing that
                # clears its verdict) is meaningful, not a failure -- return
                # it as-is rather than falling through to the unconditional
                # dump below. Only an exception (the retrieval call itself
                # breaking) falls through, so a real answer is still given.
                self.last_retrieved_bullet_ids = [bullet_id for bullet_id, _ in pairs]
                self.last_bullet_ids = [bullet_id for bullet_id, _ in pairs]
                self.last_curated_ids = curated_ids
                return [content for _, content in pairs]
            # The fallback dump below is not a selection: recording its ids
            # would let TDDCycleRunner tag the whole section as if CGR3 had
            # chosen it. Guidance is still given, just not attributed.
            fallback = self._dump_bullets()
            self.last_retrieved_bullet_ids = []
            return fallback
        return self._dump_bullets()

    def _dump_bullets(self) -> list[str]:
        """Every strategies bullet, unconditionally: the default when no CGR3
        retrieval_service is configured, and CGR3's fallback when it breaks."""
        self.last_curated_ids = []
        self.last_bullet_ids = []
        if not self._playbook_manager:
            self.last_retrieved_bullet_ids = []
            return []
        try:
            pairs = self._playbook_manager.get_bullets_with_ids(
                _PLAYBOOK_SECTION, playbook_id=self._playbook_id,
            ) or []
        except Exception:
            self.last_retrieved_bullet_ids = []
            return []
        pairs = self._with_curated(pairs)
        self.last_retrieved_bullet_ids = [bullet_id for bullet_id, _ in pairs]
        self.last_bullet_ids = [bullet_id for bullet_id, _ in pairs]
        return [content for _, content in pairs]

    def _with_curated(self, pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """The dump's (id, content) pairs with the playbook's curated rules
        from every GREEN section first (features/curated_rules.feature), as
        CGR3's get_guidance_for_implementation serves them."""
        from acezero.playbook.manager import rule_view
        from acezero.utils.curated_rules import curated_guidance, merge_guidance

        try:
            playbook = self._playbook_manager.get_playbook(self._playbook_id)
        except Exception:
            return pairs
        if playbook is None:
            return pairs
        guidance = curated_guidance(
            [rule_view(b) for section in playbook.sections.values() for b in section]
        )
        self.last_curated_ids = [entry["id"] for entry in guidance["served"]]
        if guidance["overflow"]:
            logger.warning(
                f"Curated rules in playbook {self._playbook_id} exceed their "
                f"character budget; not served: {', '.join(guidance['overflow'])}"
            )
        merged = merge_guidance(
            guidance["served"],
            [{"id": bullet_id, "content": content} for bullet_id, content in pairs],
        )
        return [(entry["id"], entry["content"]) for entry in merged]

    def _guidance(self, bullets: list[str]) -> str:
        """The GREEN prompts' playbook guidance, each rule shown with its id
        when _get_bullets supplied these bullets: the cognitive trace asks
        GREEN to acknowledge curated rules by id, and without the ids it
        could only guess which rule an id named."""
        if len(self.last_bullet_ids) == len(bullets):
            lines = [f"- [{i}] {b}" for i, b in zip(self.last_bullet_ids, bullets, strict=True)]
        else:
            lines = [f"- {b}" for b in bullets]
        return "\nPlaybook guidance:\n" + "\n".join(lines)

    def _get_test_bullets(self, served: set[str] = frozenset()) -> list[str]:
        # Learned rules are appended to the built-in defaults, never substituted
        # for them, so a playbook entry cannot silently disable a default rule.
        # A curated rule already shown under "Reviewed test rules" (served) is
        # not repeated (features/red_curated_rules.feature R2).
        defaults = list(_DEFAULT_TEST_RULES)
        if not self._playbook_manager:
            return defaults
        try:
            learned = self._playbook_manager.get_bullets(
                _TEST_RULES_SECTION, playbook_id=self._playbook_id,
            ) or []
        except Exception:
            return defaults
        merged = list(defaults)
        for rule in learned:
            if rule not in merged and rule not in served:
                merged.append(rule)
        return merged

    def _curated_test_guidance(self) -> dict:
        """features/red_curated_rules.feature: the playbook's curated test
        rules that fit their budget (served) and those that don't (overflow).
        Empty when there is no playbook or reading it fails (R3)."""
        empty = {"served": [], "overflow": []}
        if not self._playbook_manager or not self._playbook_id:
            return empty
        try:
            from acezero.playbook.manager import rule_view

            playbook = self._playbook_manager.get_playbook(self._playbook_id)
            if playbook is None:
                return empty
            bullets = playbook.sections.get(_TEST_RULES_SECTION, [])
            guidance = curated_test_rules([rule_view(bullet) for bullet in bullets])
        except Exception:
            return empty
        if guidance["overflow"]:
            logger.warning(
                f"Curated test rules in playbook {self._playbook_id} "
                f"exceed their character budget; not served first: "
                f"{', '.join(guidance['overflow'])}"
            )
        return guidance

    def _context_from_map(self, failing_test_ids: list[str]) -> str:
        try:
            nodes = self._context_map.nodes_relevant_to(failing_test_ids)
            return "\n".join(n.format_compact() for n in nodes)
        except Exception:
            return ""



