# Built via:
#   ace tdd --feature features/rust_language_pod.feature \
#           --impl acezero/agents/rust_language_pod.py \
#           --test tests/test_rust_language_pod.py \
#           --edit acezero/agents/polyglot_pod_builder.py \
#           --edit acezero/agents/polyglot_tdd_runner.py \
#           --edit acezero/mcp/tools.py
#
# Slice 2 of the Rust language pod: RustLanguagePod, and Rust wired in
# wherever Go is. RustRunner (features/rust_runner.feature) runs one crate,
# named pulse, in the Rust image: the implementation file is the crate root
# and each *_test.rs file is a Cargo integration test, which reaches the
# code with `use pulse::...;` and sees only `pub` items. Any clippy
# finding outside the test files fails the pulse; unsafe code fails it
# everywhere; #[allow]/#[expect] lint attributes fail it.
#
# Today GoLanguagePod (acezero/agents/go_language_pod.py) is reached through
# the MCP build_feature tool and PolyglotTDDRunner: build_feature checks the
# language against ACETools._LANGUAGES = ("python", "typescript", "go") and
# its input schema's "language" enum ["python", "typescript", "go"], names
# the files with _pod_file_paths(language, name, src_dir, test_dir),
# builds pod kwargs with polyglot_pod_builder.build_pod_kwargs (which
# raises ValueError for a language not in _SUPPORTED_LANGUAGES), and
# PodFactory.create(language, **kwargs) (acezero/agents/polyglot_tdd_runner.py)
# makes the pod, raising ValueError(f"Unsupported language: {language}")
# for any other name. RustLanguagePod mirrors GoLanguagePod's structure
# (the user's choice: a shared base comes later, after real runs), except
# that multi-file GREEN is not supported yet.
#
# Module acezero/agents/rust_language_pod.py imports only these at top level
# (R13 checks it uses the shared helpers, not copies):
#   import re
#   from pathlib import Path
#   from acezero.agents.go_language_pod import commit_to_disk
#   from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
#   from acezero.agents.podman_orchestrator import SecurityBreachError
#   from acezero.agents.rust_runner import lint_suppressions
#   from acezero.agents.usage_meter import UsageMeter
# and, inside the bullets method as GoLanguagePod does,
#   from acezero.retrieval.schemas import RetrievalContext
# It writes files only through commit_to_disk (Go's atomic write) and never
# imports os, subprocess, sys or shutil. Like GoLanguagePod it does not
# subclass LanguagePod; it satisfies the runtime-checkable protocol.
#
# Test doubles (tests never import from another test module, and never
# import subprocess, shutil, os or sys):
#   llm = MagicMock(); llm.generate.return_value = {"content": <reply>,
#     "tokens_used": 100, "latency_ms": 40, "model": "m"}; then
#     generate = llm.generate is kept BEFORE the pod is built, because the
#     pod's UsageMeter replaces llm.generate with its counting wrapper (as
#     tests/test_go_language_pod.py does with original_generate). Prompts are
#     read from generate.call_args_list, and side effects (exceptions) are
#     set on generate.
#   orchestrator = MagicMock(); orchestrator.pulse.return_value =
#     PhaseResult(passed=..., output=..., error=...); the files a pulse got
#     are orchestrator.pulse.call_args.args[0].
#   spec = PodSpec(feature_requirement="Add two numbers",
#     test_file=tmp_path / "add_test.rs", implementation_file=tmp_path / "add.rs",
#     cycle_number=1)
#   pod = RustLanguagePod(llm_client=llm, project_root=tmp_path,
#     orchestrator=orchestrator)
#   playbook_manager = MagicMock(); playbook_manager.get_bullets_with_ids
#     .return_value = [("b1", "Use ? to pass errors up.")]
#   retrieval_service = MagicMock(); its get_guidance_for_implementation
#     .return_value = SimpleNamespace(apply=[SimpleNamespace(bullet=
#     SimpleNamespace(id="r1", content="Prefer slices."))])
#   MCP tests copy tests/test_mcp_build_feature_language.py's fixtures:
#     tools = ACETools(playbook_id="pb1") with tools._audit =
#     LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db"),
#     PolyglotTDDRunner patched at
#     "acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner" (its
#     run.return_value a PolyglotRunResult with one LanguageRunResult for
#     "rust": red PhaseResult(passed=False, output="", error="AssertionError
#     (expected RED)"), green and refactor PhaseResult(passed=True,
#     output="ok"), cycles_to_green=1; efficiency_report=EfficiencyReport()),
#     and "acezero.agents.polyglot_pod_builder.build_pod_kwargs" patched to
#     return {}.
#
# Rules:
#   [R1] RustLanguagePod(llm_client, project_root, orchestrator,
#        playbook_manager=None, retrieval_service=None, team_id=None,
#        project_id=None) is a LanguagePod (isinstance with the
#        runtime-checkable protocol). Its __init__ wraps llm_client with a
#        UsageMeter as GoLanguagePod does, and token_usage() returns the meter's log:
#        one TokenUsage per recorded cycle, recorded once per phase call on
#        every path (success, failure, exception, rejection).
#   [R2] extract_rust_code(content) -> str returns the body of the first
#        fenced block (```rust or ```, closing fence on its own line),
#        stripped; with no fence, everything from the first line that
#        starts with one of "use ", "pub ", "fn ", "mod ", "struct ",
#        "enum ", "impl ", "trait ", "const ", "#[", "#![", stripped;
#        otherwise the whole content stripped.
#   [R3] run_red asks the LLM once for a test. Its prompt contains the
#        feature requirement, the test file's name, the sentences "The
#        crate is named pulse: import the code under test with `use
#        pulse::...;`.", "Write #[test] functions; the test must fail
#        until the implementation exists." and "Do not use unsafe code or
#        #[allow]/#[expect] attributes.", and, when spec.error_output is not
#        empty, "Your previous test was rejected: " + spec.error_output.
#        It pulses {test name: test code, implementation name:
#        implementation text}, where a file's name is its Path.name (as
#        GoLanguagePod names pulse files), and where the implementation text is the
#        implementation file's content, or "" when the file does not exist
#        (an empty crate root, so cargo can build the crate and the test
#        fails on the missing items rather than on a missing source file).
#        It commits the test file unless the pulse's error starts with
#        "Security gate:", and returns the pulse's PhaseResult.
#   [R4] A RED test that contains lint suppressions is rejected before any
#        pulse: when lint_suppressions({test name: test code}) is not
#        empty, run_red returns PhaseResult(passed=False, output="",
#        error="RED_INVALID: the test silences lints, which GREEN could
#        never undo: " + the entries joined with "; "), writes no file and
#        does not pulse. (TDDCycleRunner retries RED with that error as
#        spec.error_output.)
#   [R5] An exception from the LLM in run_red or run_green returns
#        PhaseResult(passed=False, output="", error=str(exc)) without a
#        pulse. SecurityBreachError from a pulse returns
#        PhaseResult(passed=False, output="", error=f"SecurityBreach: {exc}")
#        and commits nothing.
#   [R6] run_green with spec.extra_target_files not empty returns
#        PhaseResult(passed=False, output="",
#        error="MULTI_FILE_GREEN_UNSUPPORTED: Rust GREEN edits one file
#        (the crate root); extra target files: a.rs, b.rs") (the names of
#        the extra files, in order, joined with ", "), without calling the
#        LLM or pulsing.
#   [R7] run_green otherwise asks the LLM once. Its prompt contains the
#        feature requirement, the implementation file's name, the test
#        file's content in a ```rust fence after "Test file to satisfy
#        (<test name>):", "The implementation file is the root of the
#        crate pulse; make every item the test uses `pub`.", "Do not use
#        unsafe code or #[allow]/#[expect] attributes; any clippy warning
#        fails the build.", the bullets (R8) after "Rust idioms to apply:"
#        as "- <bullet>" lines, and, when spec.error_output is not empty,
#        "Previous attempt's build/test failure output:\n" +
#        spec.error_output. It pulses {test name: test file content,
#        implementation name: extracted code}, commits the implementation
#        only when the pulse passed, and returns the pulse's PhaseResult
#        with retrieved_bullet_ids set to the bullet ids (R8).
#   [R8] Bullets, as GoLanguagePod._get_go_bullets with Rust's names: with
#        a retrieval_service, RetrievalContext(team_id, project_id,
#        project_path=str(project_root), tech_stack={"language": "rust",
#        "testing": "cargo-test"}) goes to get_guidance_for_implementation
#        (feature_requirement, context=...); its apply list gives (ids,
#        contents); an empty list gives ([], DEFAULT_RUST_BULLETS); an
#        exception falls through to the playbook. With a playbook_manager,
#        get_bullets_with_ids("global-rust-bullets") gives (ids, contents);
#        empty, an exception or no manager gives ([], DEFAULT_RUST_BULLETS).
#        DEFAULT_RUST_BULLETS is exactly
#          ["return Result<T, E> for recoverable errors; keep panic! for bugs",
#           "borrow in parameters (&str, &[T], &T) when the function only reads",
#           "derive Debug, Clone and PartialEq on plain data types so tests can compare them"]
#   [R9] run_refactor pulses the test file and implementation file
#        contents (each "" when missing), makes no LLM call, and when the
#        pulse passed and its formatted_files holds the implementation
#        file's name, commits that formatted text to the implementation
#        file. A failed pulse commits nothing.
#   [R10] Wiring. polyglot_pod_builder._SUPPORTED_LANGUAGES is
#        ("python", "typescript", "go", "rust"); build_pod_kwargs("rust",
#        project_root, llm_client, playbook_manager=pm,
#        retrieval_service=rs, team_id="t", project_id="p") returns
#        {"llm_client", "project_root", "orchestrator", "playbook_manager",
#        "retrieval_service", "team_id", "project_id"} with the orchestrator
#        a PodmanOrchestrator whose _runner is a RustRunner.
#        PodFactory.create("rust", **those kwargs) returns a RustLanguagePod
#        holding them.
#   [R11] MCP. ACETools._LANGUAGES is ("python", "typescript", "go",
#        "rust"); build_feature's input schema "language" enum is
#        ["python", "typescript", "go", "rust"];
#        _pod_file_paths("rust", name, src_dir, test_dir) returns
#        (test_dir / f"{name}_test.rs", src_dir / f"{name}.rs"); and
#        build_feature with language "rust" runs the (patched)
#        PolyglotTDDRunner with languages=["rust"] and reports those paths.
#   [R12] Unchanged: _pod_file_paths for python, typescript and go;
#        PodFactory.create for "go"; build_pod_kwargs for "go"; and an
#        unknown language is still refused by each ("ruby": ValueError from
#        _pod_file_paths, build_pod_kwargs and PodFactory.create).
#   [R13] Module shape. rust_language_pod.lint_suppressions is
#        acezero.agents.rust_runner.lint_suppressions (the same object, not
#        a copy). The module's top-level function and class definitions
#        (ast.FunctionDef / ast.ClassDef in its source) are exactly
#        extract_rust_code and RustLanguagePod. Every file the pod writes
#        goes through the module-level name commit_to_disk(code, path),
#        imported from acezero.agents.go_language_pod. The module, the
#        RustLanguagePod class, extract_rust_code and each of __init__,
#        run_red, run_green, run_refactor and token_usage have a non-empty
#        docstring (ast.get_docstring), and the module docstring names
#        features/rust_language_pod.feature.

Feature: Rust language pod
  As ACE building Rust code
  I want a Rust pod wired in wherever the Go pod is
  So that build_feature can build a Rust crate through RED, GREEN and REFACTOR in the Rust sandbox

  @rule-R13
  Scenario: The pod reuses the runner's suppression scan and Go's atomic write
    Given llm replies "```rust\nuse pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n```" and the orchestrator pulse returns PhaseResult(passed=False, output="FAIL", error=None)
    And "acezero.agents.rust_language_pod.commit_to_disk" is patched with a MagicMock
    When pod.run_red(spec) is called
    Then rust_language_pod.lint_suppressions is acezero.agents.rust_runner.lint_suppressions
    And the module's top-level ast.FunctionDef and ast.ClassDef names are exactly {"extract_rust_code", "RustLanguagePod"}
    And the patched commit_to_disk was called once with ("use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }", tmp_path / "add_test.rs")
    And after RustLanguagePod(...) is built, llm.generate is no longer the kept generate double

  @rule-R13
  Scenario: The module, the pod and its public methods are documented
    When the source of acezero/agents/rust_language_pod.py is parsed with ast
    Then ast.get_docstring is non-empty for the module, for extract_rust_code, for the RustLanguagePod class, and for its __init__, run_red, run_green, run_refactor and token_usage
    And the module docstring contains "features/rust_language_pod.feature"

  @rule-R1
  Scenario: The pod is a LanguagePod and meters every phase
    Given llm replies "```rust\nuse pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n```" and the orchestrator pulse returns PhaseResult(passed=False, output="FAIL", error=None)
    When pod.run_red(spec) is called, then pod.run_refactor(spec with cycle_number=2)
    Then isinstance(pod, LanguagePod) is True
    And pod.token_usage() has one TokenUsage with cycle_number 1 and one with cycle_number 2

  @rule-R1
  Scenario: Usage is recorded when the LLM fails and when multi-file GREEN is refused
    Given the kept generate double raises RuntimeError("LLM unavailable")
    When pod.run_red(spec) is called, then pod.run_green(spec with cycle_number=2 and extra_target_files=[tmp_path / "a.rs"])
    Then the RED result's error is "LLM unavailable"
    And pod.token_usage() has one TokenUsage with cycle_number 1 and one with cycle_number 2

  @rule-R2
  Scenario Outline: Code is taken from the reply
    When extract_rust_code(<content>) is called
    Then the result is <code>

    Examples:
      | content                                                   | code                     |
      | "Here:\n```rust\npub fn a() {}\n```\nDone."               | "pub fn a() {}"          |
      | "```\nfn b() {}\n```"                                     | "fn b() {}"              |
      | "```rust\nlet s = \"```x\";\n```"                          | "let s = \"```x\";"      |
      | "Let me write it.\npub fn c() {}\n"                       | "pub fn c() {}"          |
      | "Sure!\n#[derive(Debug)]\npub struct S;\n"                | "#[derive(Debug)]\npub struct S;" |
      | "  just text  "                                           | "just text"              |

  @rule-R3
  Scenario: RED pulses the test with an empty crate root when there is no implementation yet
    Given llm replies "```rust\nuse pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n```" and the orchestrator pulse returns PhaseResult(passed=False, output="error[E0432]: unresolved import `pulse::add`", error=None)
    And tmp_path / "add.rs" does not exist
    When pod.run_red(spec) is called
    Then the pulse got {"add_test.rs": "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }", "add.rs": ""}
    And tmp_path / "add_test.rs" holds that test code
    And the result is the pulse's PhaseResult with passed False
    And tmp_path / "add.rs" still does not exist

  @rule-R3
  Scenario: RED pulses the existing implementation alongside the new test
    Given tmp_path / "add.rs" holds "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    And llm replies "```rust\nuse pulse::add;\n#[test]\nfn neg() { assert_eq!(add(-1, -2), -3); }\n```" and the pulse returns PhaseResult(passed=True, output="ok", error=None)
    When pod.run_red(spec) is called
    Then the pulse got "add.rs" with "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"

  @rule-R3
  Scenario: RED's prompt names the crate, the test style and the rules
    Given llm replies "```rust\n#[test]\nfn t() {}\n```" and the pulse returns PhaseResult(passed=False, output="FAIL", error=None)
    When pod.run_red(spec with error_output="RED_INVALID: the test silences lints") is called
    Then the prompt contains "Add two numbers", "add_test.rs", "The crate is named pulse: import the code under test with `use pulse::...;`.", "Write #[test] functions; the test must fail until the implementation exists.", "Do not use unsafe code or #[allow]/#[expect] attributes." and "Your previous test was rejected: RED_INVALID: the test silences lints"

  @rule-R3
  Scenario: RED's first prompt has no rejection note
    Given llm replies "```rust\n#[test]\nfn t() {}\n```" and the pulse returns PhaseResult(passed=False, output="FAIL", error=None)
    When pod.run_red(spec) is called
    Then the prompt does not contain "Your previous test was rejected"

  @rule-R3
  Scenario: A RED test stopped by the security gate is not committed
    Given llm replies "```rust\n#[test]\nfn t() {}\n```" and the pulse returns PhaseResult(passed=False, output="", error="Security gate: HIGH=1 MEDIUM=0 LOW=0")
    When pod.run_red(spec) is called
    Then tmp_path / "add_test.rs" does not exist
    And the result's error is "Security gate: HIGH=1 MEDIUM=0 LOW=0"

  @rule-R4
  Scenario: A RED test that silences lints is rejected before the pulse
    Given llm replies "```rust\n#![allow(clippy::all)]\nuse pulse::add;\n#[test]\n#[allow(clippy::bool_assert_comparison)]\nfn t() { assert_eq!(add(1, 2) == 3, true); }\n```"
    When pod.run_red(spec) is called
    Then the result is PhaseResult(passed=False, output="", error="RED_INVALID: the test silences lints, which GREEN could never undo: add_test.rs:1: #![allow(clippy::all)]; add_test.rs:4: #[allow(clippy::bool_assert_comparison)]")
    And the orchestrator was never pulsed
    And tmp_path / "add_test.rs" does not exist
    And pod.token_usage() has one entry, with cycle_number 1

  @rule-R5
  Scenario: An LLM error in RED or GREEN fails the phase without a pulse
    Given the kept generate double raises RuntimeError("LLM unavailable")
    When pod.run_red(spec) and pod.run_green(spec) are called
    Then both results are PhaseResult(passed=False, output="", error="LLM unavailable")
    And the orchestrator was never pulsed
    And neither tmp_path / "add_test.rs" nor tmp_path / "add.rs" exists

  @rule-R5
  Scenario: A sandbox breach commits nothing
    Given tmp_path / "add_test.rs" holds "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    And llm replies "```rust\npub fn add(a: i32, b: i32) -> i32 { a + b }\n```" and the pulse raises SecurityBreachError("hash mismatch")
    When pod.run_green(spec) is called
    Then the result's passed is False, output "" and error "SecurityBreach: hash mismatch"
    And tmp_path / "add.rs" does not exist

  @rule-R6
  Scenario: Multi-file GREEN is refused for now
    When pod.run_green(spec with extra_target_files=[tmp_path / "a.rs", tmp_path / "b.rs"]) is called
    Then the result is PhaseResult(passed=False, output="", error="MULTI_FILE_GREEN_UNSUPPORTED: Rust GREEN edits one file (the crate root); extra target files: a.rs, b.rs")
    And the kept generate double was never called and the orchestrator was never pulsed

  @rule-R7
  Scenario: GREEN pulses the test with the new code and commits it when it passes
    Given tmp_path / "add_test.rs" holds "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    And llm replies "```rust\npub fn add(a: i32, b: i32) -> i32 { a + b }\n```" and the pulse returns PhaseResult(passed=True, output="test result: ok", error=None)
    When pod.run_green(spec) is called
    Then the pulse got {"add_test.rs": "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n", "add.rs": "pub fn add(a: i32, b: i32) -> i32 { a + b }"}
    And tmp_path / "add.rs" holds "pub fn add(a: i32, b: i32) -> i32 { a + b }"
    And the result's passed is True and its retrieved_bullet_ids is []

  @rule-R7
  Scenario: A failing GREEN commits nothing
    Given tmp_path / "add_test.rs" holds "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    And llm replies "```rust\npub fn add(a: i32, b: i32) -> i32 { a - b }\n```" and the pulse returns PhaseResult(passed=False, output="test result: FAILED", error=None)
    When pod.run_green(spec) is called
    Then tmp_path / "add.rs" does not exist
    And the result's passed is False and output "test result: FAILED"

  @rule-R7
  Scenario: GREEN's prompt carries the test, the crate rules, the idioms and the last failure
    Given tmp_path / "add_test.rs" holds "use pulse::add;\n#[test]\nfn t() { assert_eq!(add(1, 2), 3); }\n"
    And llm replies "```rust\npub fn add(a: i32, b: i32) -> i32 { a + b }\n```" and the pulse returns PhaseResult(passed=True, output="ok", error=None)
    When pod.run_green(spec with error_output="error[E0425]: cannot find function `add`") is called
    Then the prompt contains "Add two numbers", "add.rs", "Test file to satisfy (add_test.rs):\n```rust\nuse pulse::add;", "The implementation file is the root of the crate pulse; make every item the test uses `pub`.", "Do not use unsafe code or #[allow]/#[expect] attributes; any clippy warning fails the build.", "Rust idioms to apply:\n- return Result<T, E> for recoverable errors; keep panic! for bugs" and "Previous attempt's build/test failure output:\nerror[E0425]: cannot find function `add`"

  @rule-R8
  Scenario: The playbook's Rust bullets are used and their ids reported
    Given pod = RustLanguagePod(llm_client=llm, project_root=tmp_path, orchestrator=orchestrator, playbook_manager=playbook_manager)
    And tmp_path / "add_test.rs" holds "#[test]\nfn t() {}\n", llm replies "```rust\npub fn add() {}\n```" and the pulse returns PhaseResult(passed=True, output="ok", error=None)
    When pod.run_green(spec) is called
    Then playbook_manager.get_bullets_with_ids was called with "global-rust-bullets"
    And the prompt contains "- Use ? to pass errors up."
    And the result's retrieved_bullet_ids is ["b1"]

  @rule-R8
  Scenario: Retrieval wins over the playbook and gets Rust's tech stack
    Given pod = RustLanguagePod(llm_client=llm, project_root=tmp_path, orchestrator=orchestrator, playbook_manager=playbook_manager, retrieval_service=retrieval_service, team_id="t", project_id="p")
    And tmp_path / "add_test.rs" holds "#[test]\nfn t() {}\n", llm replies "```rust\npub fn add() {}\n```" and the pulse returns PhaseResult(passed=True, output="ok", error=None)
    When pod.run_green(spec) is called
    Then get_guidance_for_implementation was called once with "Add two numbers" and a context whose team_id is "t", project_id "p", project_path str(tmp_path) and tech_stack {"language": "rust", "testing": "cargo-test"}
    And the prompt contains "- Prefer slices." and the result's retrieved_bullet_ids is ["r1"]
    And playbook_manager.get_bullets_with_ids was never called

  @rule-R8
  Scenario Outline: The default idioms stand in when nothing better is found
    Given <setup>
    And tmp_path / "add_test.rs" holds "#[test]\nfn t() {}\n", llm replies "```rust\npub fn add() {}\n```" and the pulse returns PhaseResult(passed=True, output="ok", error=None)
    When pod.run_green(spec) is called
    Then the prompt contains "- borrow in parameters (&str, &[T], &T) when the function only reads" and "- derive Debug, Clone and PartialEq on plain data types so tests can compare them"
    And the result's retrieved_bullet_ids is []

    Examples:
      | setup                                                                                               |
      | no playbook_manager and no retrieval_service                                                        |
      | a playbook_manager whose get_bullets_with_ids returns []                                             |
      | a playbook_manager whose get_bullets_with_ids raises RuntimeError("db down")                         |
      | a retrieval_service whose get_guidance_for_implementation returns SimpleNamespace(apply=[]), and the playbook_manager above |

  @rule-R8
  Scenario: A retrieval error falls back to the playbook
    Given a retrieval_service whose get_guidance_for_implementation raises RuntimeError("index gone") and the playbook_manager above
    And tmp_path / "add_test.rs" holds "#[test]\nfn t() {}\n", llm replies "```rust\npub fn add() {}\n```" and the pulse returns PhaseResult(passed=True, output="ok", error=None)
    When pod.run_green(spec) is called
    Then the prompt contains "- Use ? to pass errors up." and the result's retrieved_bullet_ids is ["b1"]

  @rule-R9
  Scenario: REFACTOR commits rustfmt's output when the pulse passes
    Given tmp_path / "add_test.rs" holds "#[test]\nfn t() {}\n" and tmp_path / "add.rs" holds "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    And the pulse returns PhaseResult(passed=True, output="ok", error=None, formatted_files={"add.rs": "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n", "add_test.rs": "x"})
    When pod.run_refactor(spec) is called
    Then the pulse got {"add_test.rs": "#[test]\nfn t() {}\n", "add.rs": "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"}
    And tmp_path / "add.rs" holds "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n"
    And tmp_path / "add_test.rs" still holds "#[test]\nfn t() {}\n"
    And the kept generate double was never called

  @rule-R9
  Scenario: A failed REFACTOR pulse leaves the implementation alone
    Given tmp_path / "add_test.rs" holds "#[test]\nfn t() {}\n" and tmp_path / "add.rs" holds "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
    And the pulse returns PhaseResult(passed=False, output="clippy failed (lint)", error=None, formatted_files={"add.rs": "formatted"})
    When pod.run_refactor(spec) is called
    Then tmp_path / "add.rs" still holds "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"

  @rule-R10
  Scenario: The pod builder makes Rust pods with the Rust sandbox
    When build_pod_kwargs("rust", tmp_path, llm, playbook_manager=playbook_manager, retrieval_service=retrieval_service, team_id="t", project_id="p") is called
    Then polyglot_pod_builder._SUPPORTED_LANGUAGES == ("python", "typescript", "go", "rust")
    And the result's keys are exactly {"llm_client", "project_root", "orchestrator", "playbook_manager", "retrieval_service", "team_id", "project_id"}, with llm_client llm, project_root tmp_path, playbook_manager playbook_manager, retrieval_service retrieval_service, team_id "t" and project_id "p"
    And the result's orchestrator is a PodmanOrchestrator and its _runner is a RustRunner

  @rule-R10
  Scenario: PodFactory makes a RustLanguagePod
    When PodFactory.create("rust", llm_client=llm, project_root=tmp_path, orchestrator=orchestrator, playbook_manager=playbook_manager, retrieval_service=None, team_id="t", project_id="p") is called
    Then the result is a RustLanguagePod whose _llm_client is llm, _project_root tmp_path, _orchestrator orchestrator, _playbook_manager playbook_manager, _team_id "t" and _project_id "p"

  @rule-R11
  Scenario: Rust files follow Cargo's naming
    When _pod_file_paths("rust", "user_auth", tmp_path / "src", tmp_path / "tests") is called
    Then the result is (tmp_path / "tests" / "user_auth_test.rs", tmp_path / "src" / "user_auth.rs")

  @rule-R11
  Scenario: build_feature accepts Rust
    Then ACETools._LANGUAGES == ("python", "typescript", "go", "rust")
    And in ACETools(playbook_id="pb1").get_tool_definitions(), the entry named "build_feature" has inputSchema["properties"]["language"]["enum"] == ["python", "typescript", "go", "rust"]

  @rule-R11
  Scenario: build_feature runs the Rust pod with Rust's file names
    When tools._handle_build_feature({"feature": "User logs in with a valid token", "language": "rust", "name": "login", "project_path": str(tmp_path)}) is called with the patched PolyglotTDDRunner and build_pod_kwargs
    Then the result's success is True and its language "rust"
    And its test_file ends with "login_test.rs" and its implementation_file ends with "login.rs"
    And the patched runner's run was called with languages=["rust"]

  @rule-R12
  Scenario: The other languages are unchanged and unknown ones are still refused
    Then _pod_file_paths("go", "x", tmp_path, tmp_path) == (tmp_path / "x_test.go", tmp_path / "x.go") and _pod_file_paths("python", "x", tmp_path, tmp_path) == (tmp_path / "test_x.py", tmp_path / "x.py") and _pod_file_paths("typescript", "x", tmp_path, tmp_path) == (tmp_path / "x.test.ts", tmp_path / "x.ts")
    And PodFactory.create("go", llm_client=llm, project_root=tmp_path, orchestrator=orchestrator) is a GoLanguagePod
    And build_pod_kwargs("go", tmp_path, llm)["orchestrator"]._runner is a GoRunner
    And _pod_file_paths("ruby", "x", tmp_path, tmp_path), build_pod_kwargs("ruby", tmp_path, llm) and PodFactory.create("ruby") each raise ValueError
