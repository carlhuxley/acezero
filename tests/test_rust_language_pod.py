# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_red_reuses_rust_lint_scan_and_commits_through_shared_writer(tmp_path):
    import ast
    from pathlib import Path
    from unittest.mock import MagicMock, patch

    from acezero.agents import rust_language_pod
    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod
    from acezero.agents.rust_runner import lint_suppressions

    reply = (
        "```rust\n"
        "use pulse::add;\n"
        "#[test]\n"
        "fn t() { assert_eq!(add(1, 2), 3); }\n"
        "```"
    )
    code = "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }"

    llm = MagicMock()
    llm.generate.return_value = {
        "content": reply,
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="FAIL", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )

    with patch("acezero.agents.rust_language_pod.commit_to_disk") as commit_to_disk:
        pod = RustLanguagePod(
            llm_client=llm,
            project_root=tmp_path,
            orchestrator=orchestrator,
        )

        assert rust_language_pod.lint_suppressions is lint_suppressions
        tree = ast.parse(Path(rust_language_pod.__file__).read_text())
        definition_names = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        }
        assert definition_names == {"extract_rust_code", "RustLanguagePod"}

        pod.run_red(spec)

        commit_to_disk.assert_called_once_with(code, tmp_path / "add_test.rs")
        assert llm.generate is not generate


def test_language_pod_records_usage_for_red_and_refactor_cycles(tmp_path):
    from dataclasses import replace
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import LanguagePod, PhaseResult, PodSpec, TokenUsage
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.return_value = {
        "content": (
            "```rust\n"
            "use pulse::add;\n"
            "#[test]\n"
            "fn t() { assert_eq!(add(1, 2), 3); }\n"
            "```"
        ),
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="FAIL", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    pod.run_red(spec)
    pod.run_refactor(replace(spec, cycle_number=2))

    assert isinstance(pod, LanguagePod) is True
    usage = pod.token_usage()
    assert len(usage) == 2
    assert all(isinstance(entry, TokenUsage) for entry in usage)
    assert [entry.cycle_number for entry in usage].count(1) == 1
    assert [entry.cycle_number for entry in usage].count(2) == 1
    assert llm.generate is not generate


def test_extract_rust_code_returns_first_rust_fence_after_prose():
    from acezero.agents.rust_language_pod import extract_rust_code

    assert extract_rust_code("Here:\n```rust\npub fn a() {}\n```\nDone.") == "pub fn a() {}"


def test_extract_rust_code_accepts_a_plain_fenced_block():
    from acezero.agents.rust_language_pod import extract_rust_code

    assert extract_rust_code("```\nfn b() {}\n```") == "fn b() {}"


def test_extract_rust_code_preserves_fence_markers_inside_string_literals():
    from acezero.agents.rust_language_pod import extract_rust_code

    assert extract_rust_code('```rust\nlet s = "```x";\n```') == 'let s = "```x";'


def test_extract_rust_code_finds_pub_item_after_introductory_prose():
    from acezero.agents.rust_language_pod import extract_rust_code

    assert extract_rust_code("Let me write it.\npub fn c() {}\n") == "pub fn c() {}"


def test_extract_rust_code_keeps_derive_attribute_with_following_struct():
    from acezero.agents.rust_language_pod import extract_rust_code

    assert (
        extract_rust_code("Sure!\n#[derive(Debug)]\npub struct S;\n")
        == "#[derive(Debug)]\npub struct S;"
    )


def test_extract_rust_code_strips_unfenced_plain_text():
    from acezero.agents.rust_language_pod import extract_rust_code

    assert extract_rust_code("  just text  ") == "just text"


def test_red_pulses_empty_crate_root_when_implementation_is_absent(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    reply = "```rust\nuse pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n```"
    test_code = "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }"

    llm = MagicMock()
    llm.generate.return_value = {
        "content": reply,
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }

    pulse_result = PhaseResult(
        passed=False,
        output="error[E0432]: unresolved import `pulse::add`",
        error=None,
    )
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse_result

    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    assert not spec.implementation_file.exists()

    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_red(spec)

    assert orchestrator.pulse.call_args.args[0] == {
        "add_test.rs": test_code,
        "add.rs": "",
    }
    assert spec.test_file.read_text() == test_code + "\n"
    assert result is pulse_result
    assert result.passed is False
    assert not spec.implementation_file.exists()


def test_red_pulses_existing_add_implementation_with_the_new_test(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    implementation = "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    implementation_file = tmp_path / "add.rs"
    implementation_file.write_text(implementation)

    llm = MagicMock()
    llm.generate.return_value = {
        "content": (
            "```rust\n"
            "use pulse::add;\n"
            "#[test]\n"
            "fn adds_negative_numbers() { assert_eq!(add(-1, -2), -3); }\n"
            "```"
        ),
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True, output="ok", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=implementation_file,
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    pod.run_red(spec)

    assert orchestrator.pulse.call_args.args[0]["add.rs"] == (
        "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    )


def test_red_prompt_includes_previous_lint_rejection_and_rust_instructions(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\n#[test]\nfn t() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="FAIL", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
        error_output="RED_INVALID: the test silences lints",
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    pod.run_red(spec)

    assert len(generate.call_args_list) == 1
    prompt = generate.call_args_list[0].args[0]
    assert "Add two numbers" in prompt
    assert "add_test.rs" in prompt
    assert "The crate is named pulse: import the code under test with `use pulse::...;`." in prompt
    assert "Write #[test] functions; the test must fail until the implementation exists." in prompt
    assert "Do not use unsafe code or #[allow]/#[expect] attributes." in prompt
    assert "Your previous test was rejected: RED_INVALID: the test silences lints" in prompt


def test_first_red_prompt_has_no_previous_rejection_note(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\n#[test]\nfn t() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="FAIL", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    pod.run_red(spec)

    assert len(generate.call_args_list) == 1
    prompt = generate.call_args_list[0].args[0]
    assert "Your previous test was rejected" not in prompt


def test_red_security_gate_rejection_does_not_write_generated_test(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\n#[test]\nfn t() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="",
        error="Security gate: HIGH=1 MEDIUM=0 LOW=0",
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_red(spec)

    assert not (tmp_path / "add_test.rs").exists()
    assert result.error == "Security gate: HIGH=1 MEDIUM=0 LOW=0"


def test_red_rejects_lint_suppressions_before_pulsing_and_records_usage(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.return_value = {
        "content": (
            "```rust\n"
            "#![allow(clippy::all)]\n"
            "use pulse::add;\n"
            "#[test]\n"
            "#[allow(clippy::bool_assert_comparison)]\n"
            "fn t() { assert_eq!(add(1, 2) == 3, true); }\n"
            "```"
        ),
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_red(spec)

    assert result == PhaseResult(
        passed=False,
        output="",
        error=(
            "RED_INVALID: the test silences lints, which GREEN could never undo: "
            "add_test.rs:1: #![allow(clippy::all)]; "
            "add_test.rs:4: #[allow(clippy::bool_assert_comparison)]"
        ),
    )
    orchestrator.pulse.assert_not_called()
    assert not (tmp_path / "add_test.rs").exists()
    usage = pod.token_usage()
    assert len(usage) == 1
    assert usage[0].cycle_number == 1
    assert generate.call_count == 1


def test_red_and_green_llm_failures_return_phase_errors_without_pulsing_or_writing(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.side_effect = RuntimeError("LLM unavailable")
    generate = llm.generate

    orchestrator = MagicMock()
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    expected = PhaseResult(passed=False, output="", error="LLM unavailable")
    assert pod.run_red(spec) == expected
    assert pod.run_green(spec) == expected
    assert generate.call_count == 2
    orchestrator.pulse.assert_not_called()
    assert not (tmp_path / "add_test.rs").exists()
    assert not (tmp_path / "add.rs").exists()


def test_green_security_breach_returns_error_without_creating_implementation(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PodSpec
    from acezero.agents.podman_orchestrator import SecurityBreachError
    from acezero.agents.rust_language_pod import RustLanguagePod

    test_code = "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    (tmp_path / "add_test.rs").write_text(test_code)

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add(a: i32, b: i32) -> i32 { a + b }\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }

    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = SecurityBreachError("hash mismatch")
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_green(spec)

    assert result.passed is False
    assert result.output == ""
    assert result.error == "SecurityBreach: hash mismatch"
    assert not (tmp_path / "add.rs").exists()


def test_green_rejects_multiple_extra_target_files_without_llm_or_pulse(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
        extra_target_files=[tmp_path / "a.rs", tmp_path / "b.rs"],
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_green(spec)

    assert result == PhaseResult(
        passed=False,
        output="",
        error=(
            "MULTI_FILE_GREEN_UNSUPPORTED: Rust GREEN edits one file (the crate root); "
            "extra target files: a.rs, b.rs"
        ),
    )
    generate.assert_not_called()
    orchestrator.pulse.assert_not_called()


def test_green_pulses_add_test_with_extracted_code_and_commits_passing_implementation(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    test_code = "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    implementation_code = "pub fn add(a: i32, b: i32) -> i32 { a + b }"
    (tmp_path / "add_test.rs").write_text(test_code)

    llm = MagicMock()
    llm.generate.return_value = {
        "content": f"```rust\n{implementation_code}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    pulse_result = PhaseResult(passed=True, output="test result: ok", error=None)
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse_result
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_green(spec)

    assert orchestrator.pulse.call_args.args[0] == {
        "add_test.rs": test_code,
        "add.rs": implementation_code,
    }
    assert (tmp_path / "add.rs").read_text() == implementation_code + "\n"
    assert result.passed is True
    assert result.retrieved_bullet_ids == []
    assert generate.call_count == 1


def test_green_failing_pulse_does_not_create_implementation(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    test_code = "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    (tmp_path / "add_test.rs").write_text(test_code)

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add(a: i32, b: i32) -> i32 { a - b }\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False, output="test result: FAILED", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_green(spec)

    assert not (tmp_path / "add.rs").exists()
    assert result.passed is False
    assert result.output == "test result: FAILED"


def test_green_prompt_includes_crate_rules_idioms_and_previous_build_error(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    test_code = "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    (tmp_path / "add_test.rs").write_text(test_code)

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add(a: i32, b: i32) -> i32 { a + b }\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True, output="ok", error=None
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
        error_output="error[E0425]: cannot find function `add`",
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    pod.run_green(spec)

    assert len(generate.call_args_list) == 1
    prompt = generate.call_args_list[0].args[0]
    assert "Add two numbers" in prompt
    assert "add.rs" in prompt
    assert "Test file to satisfy (add_test.rs):\n```rust\nuse pulse::add;" in prompt
    assert (
        "The implementation file is the root of the crate pulse; "
        "make every item the test uses `pub`."
    ) in prompt
    assert (
        "Do not use unsafe code or #[allow]/#[expect] attributes; "
        "any clippy warning fails the build."
    ) in prompt
    assert (
        "Rust idioms to apply:\n"
        "- return Result<T, E> for recoverable errors; keep panic! for bugs"
    ) in prompt
    assert (
        "Previous attempt's build/test failure output:\n"
        "error[E0425]: cannot find function `add`"
    ) in prompt


def test_green_uses_playbook_rust_bullets_and_reports_their_ids(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True, output="ok", error=None
    )
    playbook_manager = MagicMock()
    playbook_manager.get_bullets_with_ids.return_value = [
        ("b1", "Use ? to pass errors up.")
    ]
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
    )

    result = pod.run_green(spec)

    playbook_manager.get_bullets_with_ids.assert_called_once_with(
        "global-rust-bullets"
    )
    assert "- Use ? to pass errors up." in generate.call_args.args[0]
    assert result.retrieved_bullet_ids == ["b1"]


def test_green_retrieval_context_wins_over_playbook_and_reports_retrieved_id(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok")
    playbook_manager = MagicMock()
    retrieval_service = MagicMock()
    retrieval_service.get_guidance_for_implementation.return_value = SimpleNamespace(
        apply=[
            SimpleNamespace(
                bullet=SimpleNamespace(id="r1", content="Prefer slices.")
            )
        ]
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
        retrieval_service=retrieval_service,
        team_id="t",
        project_id="p",
    )

    result = pod.run_green(spec)

    retrieval_service.get_guidance_for_implementation.assert_called_once()
    args, kwargs = retrieval_service.get_guidance_for_implementation.call_args
    assert args == ("Add two numbers",)
    context = kwargs["context"]
    assert context.team_id == "t"
    assert context.project_id == "p"
    assert context.project_path == str(tmp_path)
    assert context.tech_stack == {"language": "rust", "testing": "cargo-test"}
    prompt = generate.call_args.args[0]
    assert "- Prefer slices." in prompt
    assert result.retrieved_bullet_ids == ["r1"]
    playbook_manager.get_bullets_with_ids.assert_not_called()


def test_green_without_guidance_services_uses_default_rust_idioms(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok")
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    result = pod.run_green(spec)

    prompt = generate.call_args.args[0]
    assert "- borrow in parameters (&str, &[T], &T) when the function only reads" in prompt
    assert "- derive Debug, Clone and PartialEq on plain data types so tests can compare them" in prompt
    assert result.retrieved_bullet_ids == []


def test_green_empty_playbook_uses_default_rust_idioms(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True, output="ok", error=None
    )
    playbook_manager = MagicMock()
    playbook_manager.get_bullets_with_ids.return_value = []
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
    )

    result = pod.run_green(spec)

    prompt = generate.call_args.args[0]
    assert "- borrow in parameters (&str, &[T], &T) when the function only reads" in prompt
    assert "- derive Debug, Clone and PartialEq on plain data types so tests can compare them" in prompt
    assert result.retrieved_bullet_ids == []


def test_green_playbook_lookup_error_uses_default_rust_idioms(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True, output="ok", error=None
    )
    playbook_manager = MagicMock()
    playbook_manager.get_bullets_with_ids.side_effect = RuntimeError("db down")
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
    )

    result = pod.run_green(spec)

    prompt = generate.call_args.args[0]
    assert "- borrow in parameters (&str, &[T], &T) when the function only reads" in prompt
    assert "- derive Debug, Clone and PartialEq on plain data types so tests can compare them" in prompt
    assert result.retrieved_bullet_ids == []


def test_green_empty_retrieval_uses_default_idioms_without_playbook_ids(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True, output="ok", error=None
    )
    playbook_manager = MagicMock()
    playbook_manager.get_bullets_with_ids.return_value = [
        ("b1", "Use ? to pass errors up.")
    ]
    retrieval_service = MagicMock()
    retrieval_service.get_guidance_for_implementation.return_value = SimpleNamespace(
        apply=[]
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
        retrieval_service=retrieval_service,
    )

    result = pod.run_green(spec)

    prompt = generate.call_args.args[0]
    assert "- borrow in parameters (&str, &[T], &T) when the function only reads" in prompt
    assert "- derive Debug, Clone and PartialEq on plain data types so tests can compare them" in prompt
    assert result.retrieved_bullet_ids == []


def test_green_retrieval_error_falls_back_to_playbook_bullets(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")

    llm = MagicMock()
    llm.generate.return_value = {
        "content": "```rust\npub fn add() {}\n```",
        "tokens_used": 100,
        "latency_ms": 40,
        "model": "m",
    }
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok")
    playbook_manager = MagicMock()
    playbook_manager.get_bullets_with_ids.return_value = [
        ("b1", "Use ? to pass errors up.")
    ]
    retrieval_service = MagicMock()
    retrieval_service.get_guidance_for_implementation.side_effect = RuntimeError(
        "index gone"
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
        retrieval_service=retrieval_service,
    )

    result = pod.run_green(spec)

    assert "- Use ? to pass errors up." in generate.call_args.args[0]
    assert result.retrieved_bullet_ids == ["b1"]


def test_refactor_commits_only_formatted_implementation_without_generating(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    test_code = "#[test]\nfn t() {}\n"
    implementation = "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    formatted_implementation = (
        "pub fn add(a: i32, b: i32) -> i32 {\n"
        "    a + b\n"
        "}\n"
    )
    test_file = tmp_path / "add_test.rs"
    implementation_file = tmp_path / "add.rs"
    test_file.write_text(test_code)
    implementation_file.write_text(implementation)

    llm = MagicMock()
    generate = llm.generate

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=True,
        output="ok",
        error=None,
        formatted_files={
            "add.rs": formatted_implementation,
            "add_test.rs": "x",
        },
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    pod.run_refactor(spec)

    assert orchestrator.pulse.call_args.args[0] == {
        "add_test.rs": test_code,
        "add.rs": implementation,
    }
    assert implementation_file.read_text() == formatted_implementation
    assert test_file.read_text() == test_code
    generate.assert_not_called()


def test_failed_refactor_clippy_does_not_overwrite_add_implementation(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.rust_language_pod import RustLanguagePod

    (tmp_path / "add_test.rs").write_text("#[test]\nfn t() {}\n")
    implementation = "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    implementation_file = tmp_path / "add.rs"
    implementation_file.write_text(implementation)

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="clippy failed (lint)",
        error=None,
        formatted_files={"add.rs": "formatted"},
    )
    pod = RustLanguagePod(
        llm_client=MagicMock(),
        project_root=tmp_path,
        orchestrator=orchestrator,
    )
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    pod.run_refactor(spec)

    assert implementation_file.read_text() == implementation


def test_rust_pod_builder_uses_rust_runner_and_preserves_all_pod_kwargs(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.podman_orchestrator import PodmanOrchestrator
    from acezero.agents.polyglot_pod_builder import (
        _SUPPORTED_LANGUAGES,
        build_pod_kwargs,
    )
    from acezero.agents.rust_runner import RustRunner

    llm = MagicMock()
    playbook_manager = MagicMock()
    retrieval_service = MagicMock()

    kwargs = build_pod_kwargs(
        "rust",
        tmp_path,
        llm,
        playbook_manager=playbook_manager,
        retrieval_service=retrieval_service,
        team_id="t",
        project_id="p",
    )

    assert _SUPPORTED_LANGUAGES == ("python", "typescript", "go", "rust")
    assert set(kwargs) == {
        "llm_client",
        "project_root",
        "orchestrator",
        "playbook_manager",
        "retrieval_service",
        "team_id",
        "project_id",
    }
    assert kwargs["llm_client"] is llm
    assert kwargs["project_root"] == tmp_path
    assert kwargs["playbook_manager"] is playbook_manager
    assert kwargs["retrieval_service"] is retrieval_service
    assert kwargs["team_id"] == "t"
    assert kwargs["project_id"] == "p"
    assert isinstance(kwargs["orchestrator"], PodmanOrchestrator)
    assert isinstance(kwargs["orchestrator"]._runner, RustRunner)


def test_pod_factory_creates_rust_pod_with_all_injected_dependencies(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.polyglot_tdd_runner import PodFactory
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    orchestrator = MagicMock()
    playbook_manager = MagicMock()

    pod = PodFactory.create(
        "rust",
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
        playbook_manager=playbook_manager,
        retrieval_service=None,
        team_id="t",
        project_id="p",
    )

    assert isinstance(pod, RustLanguagePod)
    assert pod._llm_client is llm
    assert pod._project_root == tmp_path
    assert pod._orchestrator is orchestrator
    assert pod._playbook_manager is playbook_manager
    assert pod._team_id == "t"
    assert pod._project_id == "p"


def test_pod_file_paths_uses_cargo_integration_test_naming_for_rust(tmp_path):
    from acezero.mcp.tools import _pod_file_paths

    assert _pod_file_paths(
        "rust", "user_auth", tmp_path / "src", tmp_path / "tests"
    ) == (
        tmp_path / "tests" / "user_auth_test.rs",
        tmp_path / "src" / "user_auth.rs",
    )


def test_build_feature_language_enum_includes_rust():
    from acezero.mcp.tools import ACETools

    assert ACETools._LANGUAGES == ("python", "typescript", "go", "rust")
    build_feature = next(
        tool for tool in ACETools(playbook_id="pb1").get_tool_definitions()
        if tool["name"] == "build_feature"
    )
    assert build_feature["inputSchema"]["properties"]["language"]["enum"] == [
        "python",
        "typescript",
        "go",
        "rust",
    ]


def test_build_feature_rust_runs_patched_runner_with_rust_paths(tmp_path):
    from unittest.mock import patch

    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.polyglot_tdd_runner import (
        LanguageRunResult,
        PolyglotRunResult,
    )
    from acezero.analytics.token_efficiency import EfficiencyReport
    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")
    run_result = PolyglotRunResult(
        language_results={
            "rust": LanguageRunResult(
                language="rust",
                red=PhaseResult(
                    passed=False,
                    output="",
                    error="AssertionError (expected RED)",
                ),
                green=PhaseResult(passed=True, output="ok"),
                refactor=PhaseResult(passed=True, output="ok"),
                cycles_to_green=1,
            )
        },
        efficiency_report=EfficiencyReport(),
    )

    with (
        patch(
            "acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner"
        ) as runner_cls,
        patch(
            "acezero.agents.polyglot_pod_builder.build_pod_kwargs",
            return_value={},
        ),
    ):
        runner_cls.return_value.run.return_value = run_result

        result = tools._handle_build_feature(
            {
                "feature": "User logs in with a valid token",
                "language": "rust",
                "name": "login",
                "project_path": str(tmp_path),
            }
        )

    assert result["success"] is True
    assert result["language"] == "rust"
    assert result["test_file"].endswith("login_test.rs")
    assert result["implementation_file"].endswith("login.rs")
    runner_cls.return_value.run.assert_called_once()
    assert runner_cls.return_value.run.call_args.kwargs["languages"] == ["rust"]


def test_r12_preserves_existing_language_paths_and_rejects_ruby(tmp_path):
    from unittest.mock import MagicMock

    import pytest

    from acezero.agents.go_language_pod import GoLanguagePod
    from acezero.agents.go_runner import GoRunner
    from acezero.agents.polyglot_pod_builder import build_pod_kwargs
    from acezero.agents.polyglot_tdd_runner import PodFactory
    from acezero.mcp.tools import _pod_file_paths

    assert _pod_file_paths("go", "x", tmp_path, tmp_path) == (
        tmp_path / "x_test.go",
        tmp_path / "x.go",
    )
    assert _pod_file_paths("python", "x", tmp_path, tmp_path) == (
        tmp_path / "test_x.py",
        tmp_path / "x.py",
    )
    assert _pod_file_paths("typescript", "x", tmp_path, tmp_path) == (
        tmp_path / "x.test.ts",
        tmp_path / "x.ts",
    )

    llm = MagicMock()
    orchestrator = MagicMock()
    assert isinstance(
        PodFactory.create(
            "go",
            llm_client=llm,
            project_root=tmp_path,
            orchestrator=orchestrator,
        ),
        GoLanguagePod,
    )
    assert isinstance(
        build_pod_kwargs("go", tmp_path, llm)["orchestrator"]._runner,
        GoRunner,
    )

    with pytest.raises(ValueError):
        _pod_file_paths("ruby", "x", tmp_path, tmp_path)
    with pytest.raises(ValueError):
        build_pod_kwargs("ruby", tmp_path, llm)
    with pytest.raises(ValueError):
        PodFactory.create("ruby")


def test_llm_failure_and_multi_file_green_each_record_cycle_usage(tmp_path):
    from dataclasses import replace
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PodSpec, TokenUsage
    from acezero.agents.rust_language_pod import RustLanguagePod

    llm = MagicMock()
    generate = llm.generate
    generate.side_effect = RuntimeError("LLM unavailable")

    orchestrator = MagicMock()
    spec = PodSpec(
        feature_requirement="Add two numbers",
        test_file=tmp_path / "add_test.rs",
        implementation_file=tmp_path / "add.rs",
        cycle_number=1,
    )
    pod = RustLanguagePod(
        llm_client=llm,
        project_root=tmp_path,
        orchestrator=orchestrator,
    )

    red_result = pod.run_red(spec)
    pod.run_green(
        replace(
            spec,
            cycle_number=2,
            extra_target_files=[tmp_path / "a.rs"],
        )
    )

    assert red_result.error == "LLM unavailable"
    usage = pod.token_usage()
    assert len(usage) == 2
    assert all(isinstance(entry, TokenUsage) for entry in usage)
    assert sum(entry.cycle_number == 1 for entry in usage) == 1
    assert sum(entry.cycle_number == 2 for entry in usage) == 1


def test_rust_language_pod_public_ast_nodes_have_feature_documentation():
    import ast
    from pathlib import Path

    source_path = (
        Path(__file__).resolve().parents[1]
        / "acezero"
        / "agents"
        / "rust_language_pod.py"
    )
    tree = ast.parse(source_path.read_text())

    assert ast.get_docstring(tree)
    assert "features/rust_language_pod.feature" in ast.get_docstring(tree)

    definitions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.ClassDef))
    }
    assert ast.get_docstring(definitions["extract_rust_code"])

    pod_class = definitions["RustLanguagePod"]
    assert ast.get_docstring(pod_class)
    methods = {
        node.name: node
        for node in pod_class.body
        if isinstance(node, ast.FunctionDef)
    }
    for name in ("__init__", "run_red", "run_green", "run_refactor", "token_usage"):
        assert ast.get_docstring(methods[name])
