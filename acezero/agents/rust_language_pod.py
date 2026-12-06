# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Rust language pod for the RED-GREEN-REFACTOR workflow described in features/rust_language_pod.feature."""

from pathlib import Path

from acezero.agents.go_language_pod import commit_to_disk
from acezero.agents.language_pod import LanguagePod, PhaseResult, PodSpec
from acezero.agents.podman_orchestrator import PodmanOrchestrator, SecurityBreachError
from acezero.agents.rust_runner import lint_suppressions
from acezero.agents.usage_meter import UsageMeter

_RUST_CODE_PREFIXES = (
    "pub ", "fn ", "use ", "mod ", "struct ", "enum ", "trait ", "impl ",
    "const ", "static ", "type ", "let ", "#[", "#!", "async ",
)

DEFAULT_RUST_BULLETS = [
    "return Result<T, E> for recoverable errors; keep panic! for bugs",
    "borrow in parameters (&str, &[T], &T) when the function only reads",
    "derive Debug, Clone and PartialEq on plain data types so tests can compare them",
]


def extract_rust_code(reply: str) -> str:
    """Return Rust source from a fenced or plain-text LLM reply."""
    lines = reply.strip().splitlines()
    for start, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("```"):
            continue

        fence_header = stripped[3:].strip()
        if fence_header.split(maxsplit=1)[:1] != ["rust"]:
            continue

        end = next(
            (
                index
                for index in range(start + 1, len(lines))
                if lines[index].strip().startswith("```")
            ),
            len(lines),
        )
        return "\n".join(lines[start + 1:end]).strip()

    if lines and lines[0].startswith("```"):
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        elif lines:
            lines = [line for line in lines if not line.strip().startswith("```")]
    for index, line in enumerate(lines):
        if line.strip().startswith(_RUST_CODE_PREFIXES):
            return "\n".join(lines[index:]).strip()

    return "\n".join(lines).strip()


class RustLanguagePod(LanguagePod):
    """Coordinate sandboxed Rust test, implementation, and refactor phases."""

    def __init__(
        self,
        llm_client,
        project_root: Path,
        orchestrator: PodmanOrchestrator,
        playbook_manager=None,
        retrieval_service=None,
        team_id: str | None = None,
        project_id: str | None = None,
    ) -> None:
        """Initialize the Rust pod and wrap its LLM client for usage tracking."""
        self.llm_client = llm_client
        self.project_root = project_root
        self.orchestrator = orchestrator
        self.playbook_manager = playbook_manager
        self.retrieval_service = retrieval_service
        self.team_id = team_id
        self.project_id = project_id
        self._llm_client = llm_client
        self._project_root = project_root
        self._orchestrator = orchestrator
        self._playbook_manager = playbook_manager
        self._retrieval_service = retrieval_service
        self._team_id = team_id
        self._project_id = project_id
        self._usage_meter = UsageMeter()
        self._usage_meter.wrap(llm_client)

    def _generate(self, prompt: str, cycle_number: int) -> str:
        try:
            response = self.llm_client.generate(prompt)
            return extract_rust_code(response.get("content", ""))
        finally:
            self._usage_meter.record(cycle_number)

    def _generate_safely(
        self, prompt: str, cycle_number: int
    ) -> tuple[str | None, str | None]:
        try:
            return self._generate(prompt, cycle_number), None
        except Exception as exc:
            return None, str(exc)

    def _pulse_files(self, spec: PodSpec, include_implementation: bool = False) -> dict[str, str]:
        files = {
            spec.test_file.name: (
                spec.test_file.read_text() if spec.test_file.exists() else ""
            )
        }
        if include_implementation:
            files[spec.implementation_file.name] = (
                spec.implementation_file.read_text()
                if spec.implementation_file.exists()
                else ""
            )
        return files

    def run_red(self, spec: PodSpec) -> PhaseResult:
        """Generate and sandbox a failing Rust test before committing it."""
        prompt = (
            "Write a failing Rust test for the following feature. "
            "Return the complete test source code.\n\n"
            f"Feature: {spec.feature_requirement}\n"
            f"Test file: {spec.test_file.name}\n"
            "The crate is named pulse: import the code under test with `use pulse::...;`.\n"
            "Write #[test] functions; the test must fail until the implementation exists.\n"
            "Do not use unsafe code or #[allow]/#[expect] attributes."
        )
        if spec.error_output:
            prompt += "\nYour previous test was rejected: " + spec.error_output

        code, error = self._generate_safely(prompt, spec.cycle_number)
        if error is not None:
            return PhaseResult(passed=False, output="", error=error)

        files = {spec.test_file.name: code}
        if spec.implementation_file.exists():
            files[spec.implementation_file.name] = spec.implementation_file.read_text()
        else:
            files[spec.implementation_file.name] = ""
        suppressions = lint_suppressions({spec.test_file.name: code})
        if suppressions:
            return PhaseResult(
                passed=False,
                output="",
                error=(
                    "RED_INVALID: the test silences lints, which GREEN could never undo: "
                    + "; ".join(suppressions)
                ),
            )
        try:
            result = self.orchestrator.pulse(files)
        except SecurityBreachError as exc:
            return PhaseResult(
                passed=False, output="", error=f"SecurityBreach: {exc}"
            )
        if (result.error or "").startswith("Security gate:"):
            return result

        commit_to_disk(code, spec.test_file)
        return result

    def _get_idiom_bullets(
        self, spec: PodSpec
    ) -> tuple[list[str], list[str]]:
        idiom_bullets = []
        retrieved_bullet_ids = []
        use_playbook = self.retrieval_service is None

        if self.retrieval_service is not None:
            from acezero.retrieval import RetrievalContext

            try:
                guidance = self.retrieval_service.get_guidance_for_implementation(
                    spec.feature_requirement,
                    context=RetrievalContext(
                        team_id=self.team_id,
                        project_id=self.project_id,
                        project_path=str(self.project_root),
                        tech_stack={"language": "rust", "testing": "cargo-test"},
                    ),
                )
                for retrieved in guidance.apply:
                    idiom_bullets.append(retrieved.bullet.content)
                    retrieved_bullet_ids.append(retrieved.bullet.id)
                if not idiom_bullets:
                    idiom_bullets = list(DEFAULT_RUST_BULLETS)
            except Exception:
                use_playbook = True

        if use_playbook:
            try:
                if self.playbook_manager is None:
                    raise LookupError("Rust playbook manager is unavailable")
                bullets = self.playbook_manager.get_bullets_with_ids(
                    "global-rust-bullets"
                )
                for bullet_id, content in bullets:
                    retrieved_bullet_ids.append(bullet_id)
                    idiom_bullets.append(content)
                if not idiom_bullets:
                    idiom_bullets = list(DEFAULT_RUST_BULLETS)
            except Exception:
                retrieved_bullet_ids = []
                idiom_bullets = list(DEFAULT_RUST_BULLETS)

        return idiom_bullets, retrieved_bullet_ids

    def run_green(self, spec: PodSpec) -> PhaseResult:
        """Generate and sandbox the Rust implementation required by the tests."""
        if spec.extra_target_files:
            self._usage_meter.record(spec.cycle_number)
            extra_names = ", ".join(path.name for path in spec.extra_target_files)
            error = (
                "MULTI_FILE_GREEN_UNSUPPORTED: Rust GREEN edits one file "
                "(the crate root); extra target files: " + extra_names
            )
            return PhaseResult(passed=False, output="", error=error)

        test_exists = spec.test_file.exists()
        test_code = spec.test_file.read_text() if test_exists else ""

        idiom_bullets, retrieved_bullet_ids = self._get_idiom_bullets(spec)

        test_section = (
            f"Test file to satisfy ({spec.test_file.name}):\n"
            f"```rust\n{test_code}\n```\n"
        )
        visibility_guidance = (
            "The implementation file is the root of the crate pulse; make every item "
            "the test uses `pub`.\n"
        )
        lint_guidance = (
            "Do not use unsafe code or #[allow]/#[expect] attributes; any clippy "
            "warning fails the build.\n"
        )
        idiom_guidance = (
            "Rust idioms to apply:\n"
            + "".join(f"- {bullet}\n" for bullet in idiom_bullets)
        )
        prompt = (
            "Implement the Rust code required to pass the following feature and tests. "
            "Return the complete implementation source code.\n\n"
            f"Feature: {spec.feature_requirement}\n"
            f"Implementation file: {spec.implementation_file.name}\n"
            + test_section
            + visibility_guidance
            + lint_guidance
            + idiom_guidance
        )
        if spec.error_output:
            prompt += (
                "\nPrevious attempt's build/test failure output:\n"
                + spec.error_output
            )

        code, error = self._generate_safely(prompt, spec.cycle_number)
        if error is not None:
            return PhaseResult(passed=False, output="", error=error)
        if not test_exists:
            return PhaseResult(
                passed=False, output="", error="Test file does not exist"
            )

        files = {
            spec.test_file.name: test_code,
            spec.implementation_file.name: code,
        }
        try:
            result = self.orchestrator.pulse(files)
        except SecurityBreachError as exc:
            return PhaseResult(
                passed=False, output="", error=f"SecurityBreach: {exc}"
            )

        if result.passed:
            commit_to_disk(code, spec.implementation_file)
        from dataclasses import replace

        return replace(result, retrieved_bullet_ids=retrieved_bullet_ids)

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        """Sandbox the refactor and commit formatted code only when it passes."""
        files = self._pulse_files(spec, include_implementation=True)
        self._usage_meter.record(spec.cycle_number)
        try:
            result = self.orchestrator.pulse(files)
        except SecurityBreachError as exc:
            return PhaseResult(
                passed=False, output="", error=f"SecurityBreach: {exc}"
            )

        if not result.passed:
            return result

        formatted_files = result.formatted_files or {}
        implementation_name = spec.implementation_file.name
        if implementation_name in formatted_files:
            commit_to_disk(
                formatted_files[implementation_name],
                spec.implementation_file,
            )
        return result

    def token_usage(self):
        """Return the usage records accumulated by the pod."""
        return self._usage_meter.log()
