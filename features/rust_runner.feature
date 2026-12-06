# Built via:
#   ace tdd --feature features/rust_runner.feature \
#           --impl acezero/agents/rust_runner.py \
#           --test tests/test_rust_runner.py
#
# The Rust sandbox runner: slice 1 of the Rust language pod. GoRunner
# (acezero/agents/go_runner.py) runs go vet, go test -race, gofmt, gosec,
# errcheck and revive in localhost/ace-go-harness:latest. RustRunner does
# the same job for one Rust crate in localhost/ace-rust-harness:latest:
# cargo test, clippy as the lint and security gate, rustfmt for REFACTOR.
# The language pod that uses it (prompts, RED/GREEN/REFACTOR, the pod
# builder) is a later slice; nothing calls RustRunner yet.
#
# Prerequisite, by hand before the build:
#   acezero/harness/Containerfile.rust (rust:1.99-alpine, musl-dev, clippy,
#   rustfmt, user ace, CARGO_TARGET_DIR=/tmp/target, CARGO_HOME=/tmp/cargo-home,
#   CARGO_NET_OFFLINE=true), and harness_images.IMAGES["rust"] with tag
#   "localhost/ace-rust-harness:latest", so `ace setup --rust` builds it.
#
# Checked by hand (2026-12-06) in that image, under PodmanRunner.start()'s
# flags (read-only root, read-only /workspace, tmpfs /tmp, --network none,
# user ace):
#   - Cargo cannot write Cargo.lock into the read-only workspace ("failed to
#     write .../Cargo.lock ... Permission denied"); with the lock file below
#     written beforehand, `cargo test --offline --locked` works.
#   - `cargo clippy --lib --tests --message-format=json` prints one JSON
#     object per line. Diagnostics have "reason": "compiler-message" and a
#     "message" holding "code" (null, or {"code": "clippy::ptr_arg",
#     "explanation": ...}), "level" ("warning", "error", "failure-note",
#     ...), "message", "spans" (list; the first has "file_name",
#     "line_start", "column_start"; may be empty) and "rendered" (the
#     human-readable text, ending in a newline). A lib finding is printed
#     twice, once for the lib and once for its test build.
#   - `-F unsafe_code` turns any unsafe block or fn into an "error" with code
#     "unsafe_code", and #[allow(unsafe_code)] cannot undo it. Group forbids
#     (-F warnings, -F clippy::all) do NOT stop #[allow(clippy::ptr_arg)],
#     #![allow(clippy::all)] or #[expect(...)] from silencing a lint (clippy
#     then exits 0 and prints nothing), so the runner rejects those
#     attributes in the source itself, as PodmanRunner runs bandit with
#     --ignore-nosec.
#   - `rustfmt --edition 2021 --emit stdout -q FILE` prints the formatted
#     file and nothing else.
#
# Module acezero/agents/rust_runner.py imports exactly:
#   import json, re, shutil, subprocess
#   from acezero.agents.podman_orchestrator import PulseResult
#   from acezero.agents.podman_runner import PodmanRunner, _run_streaming
# and uses subprocess.run and _run_streaming through those names, so tests
# patch acezero.agents.rust_runner._run_streaming and
# acezero.agents.rust_runner.subprocess.run.
#
# Test doubles. No test starts a container except the R11 ones. A unit
# test makes runner = RustRunner(container_name="rr"), sets
# runner._host_ws = tmp_path / "ws" (created first) and never calls start().
# It replaces _run_streaming with a fake fake_stream(cmd, *, timeout=None,
# text=True) that records (cmd, timeout) and returns
# subprocess.CompletedProcess(cmd, returncode, stdout, stderr): the test
# result when "test" is in cmd, the clippy result when "clippy" is in cmd.
# It replaces subprocess.run with fake_run(cmd, capture_output=False,
# text=False, timeout=None) that records cmd and returns
# CompletedProcess(cmd, 0, "FMT:" + cmd[-1] + "\n", ""). Clippy output is
# built with
#   def diag(code, level, file="widget.rs", line=1, col=1, text="t"):
#       return json.dumps({"reason": "compiler-message", "message": {
#           "code": None if code is None else {"code": code, "explanation": None},
#           "level": level, "message": text,
#           "spans": [{"file_name": file, "line_start": line, "column_start": col}],
#           "rendered": f"{level}: {text}\n"}})
# joined with "\n". The default workspace is
#   {"widget.rs": "pub fn add(a: i32, b: i32) -> i32 { a + b }\n",
#    "widget_test.rs": "use pulse::add;\n#[test]\nfn adds() { assert_eq!(add(2, 3), 5); }\n"}
#
# Rules:
#   [R1] RustRunner subclasses PodmanRunner. RUST_IMAGE =
#        "localhost/ace-rust-harness:latest", the same string as
#        harness_images.IMAGES["rust"].tag. RustRunner(container_name=None,
#        cpus="2", memory="1g", test_timeout=10) passes image=RUST_IMAGE and
#        these values to PodmanRunner.__init__, so describe() reports them.
#   [R2] cargo_manifest(filenames) -> str. Source files are the names ending
#        in ".rs" and not in "_test.rs"; test files end in "_test.rs";
#        other names are ignored. The lib path is the one source file, or
#        "lib.rs" when there are several and "lib.rs" is one of them. The
#        text is exactly the R2 scenario's, with one [[test]] block per test
#        file in sorted order (name = the file name without ".rs"),
#        separated by one blank line, ending in a newline.
#   [R3] cargo_manifest raises ValueError with exactly "Rust workspace has
#        no source file (a .rs file not ending in _test.rs)" when there is
#        no source file, and "Rust workspace has several source files and
#        no lib.rs: ['a.rs', 'b.rs']" (the sorted list's repr) when there
#        are several and none is lib.rs.
#   [R4] CARGO_LOCK is exactly
#        "# This file is automatically @generated by Cargo.\n# It is not
#        intended for manual editing.\nversion = 4\n\n[[package]]\nname =
#        \"pulse\"\nversion = \"0.0.0\"\n" (the line break after "not" is
#        this comment's, not the string's).
#   [R5] lint_suppressions(files: dict[str, str]) -> list[str]. For each
#        file ending in ".rs", in sorted name order, and each line in
#        order (numbered from 1), a line whose stripped text does not start
#        with "//" and matches the regex  #!?\[.*\b(allow|expect)\s*\(
#        gives the entry f"{name}:{number}: {stripped line}". This catches
#        #[allow(...)], #![allow(...)], #[expect(...)] and
#        #[cfg_attr(test, allow(...))]; #[deny], #[forbid] and #[warn] are
#        not entries.
#   [R6] clippy_findings(raw: str) -> tuple[list[str], int]. It reads raw
#        line by line, skipping lines that are not JSON objects, objects
#        whose "reason" is not "compiler-message", and messages whose
#        "level" is not "warning" or "error". A finding's key is (code
#        string or None, then file_name, line_start and column_start of the
#        first span, or None for each when spans is empty, then the
#        message text); a key seen before is skipped. It returns the
#        findings' "rendered" texts in first-seen order and the count of
#        HIGH findings: code "unsafe_code", or level "error" with a code
#        starting "clippy::".
#   [R7] send_pulse(files) first computes cargo_manifest(list(files)). On
#        ValueError it returns PulseResult(exit_code=1, stdout=<the error
#        message>, stderr="") and writes nothing and runs no command.
#        Otherwise it empties runner._host_ws (files and folders), writes
#        Cargo.toml (the manifest), Cargo.lock (CARGO_LOCK) and every file
#        of files, then runs, in this order, with timeout
#        max(60, test_timeout * 6) each:
#          _run_streaming(["podman", "exec", "--workdir", "/workspace",
#            <container name>, "cargo", "test", "--offline", "--locked"])
#          _run_streaming(["podman", "exec", "--workdir", "/workspace",
#            <container name>, "cargo", "clippy", "--offline", "--locked",
#            "--lib", "--tests", "--message-format=json", "--",
#            "-F", "unsafe_code"])
#        and, for each name in files ending in ".rs", in files' order,
#          subprocess.run(["podman", "exec", "--workdir", "/workspace",
#            <container name>, "rustfmt", "--edition", "2021", "--emit",
#            "stdout", "-q", name], capture_output=True, text=True,
#            timeout=<the same>)
#        keeping its stdout as formatted_files[name] when the return code
#        is 0 and stdout is not empty.
#   [R8] The pulse passes (exit_code 0) only when cargo test returned 0 and
#        the lint gate is clean: clippy returned 0, clippy_findings found
#        nothing and lint_suppressions(files) is empty. Otherwise
#        exit_code is 1.
#   [R9] PulseResult fields. stdout is cargo test's stdout, then, when
#        clippy returned non-zero or found anything,
#        "\n\nclippy failed (lint):\n" + the rendered texts joined with ""
#        (or clippy's stderr when there are none), then, when there are
#        suppressions, "\n\nlint suppression not allowed (allow/expect
#        attributes):\n" + the entries joined with "\n". stderr is the
#        non-empty ones of test's and clippy's stderr joined with "\n".
#        bandit_output is clippy's stdout; bandit_high the HIGH count;
#        bandit_medium and bandit_low 0; bandit_clean is HIGH == 0;
#        h_executed is self._compute_workspace_hash(list(files));
#        formatted_files is the R7 dict, or None when it is empty.
#   [R10] Unchanged: PodmanRunner and GoRunner, and the languages the pod
#        builder supports: polyglot_pod_builder._SUPPORTED_LANGUAGES is
#        still ("python", "typescript", "go"). Wiring Rust in is slice 2.
#   [R11] In the real image (tests skip unless podman is on PATH and
#        `podman image exists localhost/ace-rust-harness:latest` returns 0;
#        one runner, started once for the module's R11 tests, stopped after):
#        the default workspace passes, with bandit_high 0 and
#        formatted_files["widget.rs"] equal to
#        "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n";
#        a failing assertion fails the pulse; an unsafe block fails it with
#        bandit_high >= 1; `pub fn n(v: &Vec<i32>) -> usize { v.len() }`
#        fails it with "clippy::ptr_arg" in stdout; the same function under
#        #[allow(clippy::ptr_arg)] fails it with
#        "lint suppression not allowed" in stdout.

Feature: Rust sandbox runner
  As ACE building Rust code
  I want a runner that tests, lints and formats one crate in the Rust image
  So that a Rust pod gets the same gates as the Go pod

  @rule-R1
  Scenario: The runner uses the Rust image with Go's resources
    When RustRunner(container_name="rr") is created
    Then it is an instance of PodmanRunner
    And RUST_IMAGE equals harness_images.IMAGES["rust"].tag and "localhost/ace-rust-harness:latest"
    And its describe() has "runner" "RustRunner", "image" "localhost/ace-rust-harness:latest", "container" "rr", "cpus" "2", "memory" "1g" and "test_timeout" 10

  @rule-R1
  Scenario: Resource settings can be changed
    When RustRunner(container_name="rr", cpus="4", memory="2g", test_timeout=20) is created
    Then its describe() has "cpus" "4", "memory" "2g" and "test_timeout" 20

  @rule-R2
  Scenario: One source file and one test file
    When cargo_manifest(["widget.rs", "widget_test.rs"]) is called
    Then the result is exactly:
      """
      [package]
      name = "pulse"
      version = "0.0.0"
      edition = "2021"
      autotests = false
      autobins = false
      autoexamples = false
      autobenches = false

      [lib]
      path = "widget.rs"

      [[test]]
      name = "widget_test"
      path = "widget_test.rs"
      """
    And it ends with a newline

  @rule-R2
  Scenario: Several test files are listed in sorted order, other names ignored
    When cargo_manifest(["z_test.rs", "lib.rs", "helper.rs", "a_test.rs", "notes.txt"]) is called
    Then the result contains 'path = "lib.rs"' once
    And its [[test]] blocks are, in order, name "a_test" with path "a_test.rs", then name "z_test" with path "z_test.rs", separated by one blank line
    And it does not contain "notes.txt" or "helper.rs"

  @rule-R2
  Scenario: A crate with no test file ends after the lib path
    When cargo_manifest(["widget.rs"]) is called
    Then the result ends with '[lib]\npath = "widget.rs"\n'
    And it does not contain "[[test]]"

  @rule-R3
  Scenario Outline: A workspace cargo cannot build is refused
    When cargo_manifest(<names>) is called
    Then it raises ValueError with message <message>

    Examples:
      | names                          | message                                                                   |
      | ["widget_test.rs"]             | "Rust workspace has no source file (a .rs file not ending in _test.rs)"  |
      | []                             | "Rust workspace has no source file (a .rs file not ending in _test.rs)"  |
      | ["b.rs", "a.rs", "a_test.rs"]  | "Rust workspace has several source files and no lib.rs: ['a.rs', 'b.rs']" |

  @rule-R4
  Scenario: The lock file the runner writes
    Then CARGO_LOCK == "# This file is automatically @generated by Cargo.\n# It is not intended for manual editing.\nversion = 4\n\n[[package]]\nname = \"pulse\"\nversion = \"0.0.0\"\n"

  @rule-R5
  Scenario: Lint attributes that would silence clippy are listed
    When lint_suppressions is called with:
      | name           | content                                                                                                     |
      | widget.rs      | "#![allow(clippy::all)]\npub fn a() {}\n    #[expect(unused_variables)]\nfn b() {}\n"                     |
      | b_test.rs      | "#[cfg_attr(test, allow(dead_code))]\nfn c() {}\n"                                                          |
      | notes.txt      | "#[allow(x)]\n"                                                                                             |
    Then the result is ["b_test.rs:1: #[cfg_attr(test, allow(dead_code))]", "widget.rs:1: #![allow(clippy::all)]", "widget.rs:3: #[expect(unused_variables)]"]

  @rule-R5
  Scenario: Stricter attributes and comments are not suppressions
    When lint_suppressions is called with {"widget.rs": "#![forbid(unsafe_code)]\n#[deny(clippy::ptr_arg)]\n#[warn(missing_docs)]\n// #[allow(dead_code)] is not allowed here\n#[derive(Debug)]\nstruct S;\n"}
    Then the result is []

  @rule-R6
  Scenario: Findings are counted once and only warnings and errors count
    When clippy_findings is called with these lines joined by "\n":
      | line                                                                                             |
      | diag("clippy::ptr_arg", "warning", line=3, text="writing &Vec")                                  |
      | diag("clippy::ptr_arg", "warning", line=3, text="writing &Vec")                                  |
      | diag("clippy::ptr_arg", "warning", line=7, text="writing &Vec")                                  |
      | diag(None, "failure-note", text="For more information")                                          |
      | json.dumps({"reason": "compiler-artifact", "target": {}})                                        |
      | "not json"                                                                                       |
    Then the result is (["warning: writing &Vec\n", "warning: writing &Vec\n"], 0)

  @rule-R6
  Scenario Outline: Which findings are HIGH
    When clippy_findings is called with diag(<code>, "<level>")
    Then the HIGH count is <high> and one rendered text is returned

    Examples:
      | code                               | level   | high |
      | "unsafe_code"                      | error   | 1    |
      | "unsafe_code"                      | warning | 1    |
      | "clippy::not_unsafe_ptr_arg_deref" | error   | 1    |
      | "clippy::needless_return"          | warning | 0    |
      | "E0425"                            | error   | 0    |
      | None                               | error   | 0    |

  @rule-R6
  Scenario: A message with no spans is still a finding
    When clippy_findings is called with a compiler-message whose message is {"code": None, "level": "error", "message": "m", "spans": [], "rendered": "error: m\n"}
    Then the result is (["error: m\n"], 0)

  @rule-R7
  Scenario: A pulse writes the crate and runs test, clippy and rustfmt in order
    Given runner._host_ws already holds a stale file "old.rs" and a folder "old_dir"
    And the fake test result is (0, "1 passed", "") and the fake clippy result is (0, "", "")
    When runner.send_pulse(the default workspace) is called
    Then runner._host_ws holds exactly Cargo.toml, Cargo.lock, widget.rs and widget_test.rs
    And Cargo.toml equals cargo_manifest(["widget.rs", "widget_test.rs"]) and Cargo.lock equals CARGO_LOCK
    And fake_stream was called twice, first with ["podman", "exec", "--workdir", "/workspace", "rr", "cargo", "test", "--offline", "--locked"], then with ["podman", "exec", "--workdir", "/workspace", "rr", "cargo", "clippy", "--offline", "--locked", "--lib", "--tests", "--message-format=json", "--", "-F", "unsafe_code"], both with timeout 60
    And fake_run was called with ["podman", "exec", "--workdir", "/workspace", "rr", "rustfmt", "--edition", "2021", "--emit", "stdout", "-q", "widget.rs"], then the same ending in "widget_test.rs"
    And the result's formatted_files is {"widget.rs": "FMT:widget.rs\n", "widget_test.rs": "FMT:widget_test.rs\n"}

  @rule-R7
  Scenario: The timeout grows with test_timeout
    Given runner = RustRunner(container_name="rr", test_timeout=20) with the same fakes, test (0, "", "") and clippy (0, "", "")
    When runner.send_pulse(the default workspace) is called
    Then both fake_stream calls had timeout 120

  @rule-R7
  Scenario: Only .rs files are formatted and an empty or failed format is dropped
    Given fake_run returns CompletedProcess(cmd, 0, "", "") for "widget.rs" and CompletedProcess(cmd, 1, "x", "err") for "widget_test.rs"
    And the fake test result is (0, "", "") and the fake clippy result is (0, "", "")
    When runner.send_pulse({"widget.rs": "...", "widget_test.rs": "...", "README.md": "# r\n"}) is called
    Then fake_run was not called for "README.md"
    And the result's formatted_files is None

  @rule-R7
  Scenario: A workspace cargo cannot build runs nothing
    Given runner._host_ws holds a file "keep.rs"
    When runner.send_pulse({"a.rs": "", "b.rs": ""}) is called
    Then the result's exit_code is 1 and its stdout is "Rust workspace has several source files and no lib.rs: ['a.rs', 'b.rs']" and its stderr is ""
    And fake_stream and fake_run were never called
    And runner._host_ws still holds exactly "keep.rs"

  @rule-R8 @rule-R9
  Scenario: A clean crate passes
    Given the fake test result is (0, "test result: ok. 1 passed", "") and the fake clippy result is (0, "", "    Checking pulse")
    When runner.send_pulse(the default workspace) is called
    Then the result's exit_code is 0
    And its stdout is "test result: ok. 1 passed" and its stderr is "    Checking pulse"
    And its bandit_output is "", bandit_high 0, bandit_medium 0, bandit_low 0 and bandit_clean True
    And its h_executed equals runner._compute_workspace_hash(["widget.rs", "widget_test.rs"]) and is not ""

  @rule-R8 @rule-R9
  Scenario: A failing test fails the pulse
    Given the fake test result is (101, "test result: FAILED. 0 passed; 1 failed", "error: test failed") and the fake clippy result is (0, "", "")
    When runner.send_pulse(the default workspace) is called
    Then the result's exit_code is 1
    And its stdout is "test result: FAILED. 0 passed; 1 failed" and its stderr is "error: test failed"
    And its bandit_clean is True

  @rule-R8 @rule-R9
  Scenario: Unsafe code fails the pulse and the security gate
    Given the fake test result is (0, "ok", "") and the fake clippy result is (101, diag("unsafe_code", "error", text="usage of an `unsafe` block"), "error: could not compile")
    When runner.send_pulse(the default workspace) is called
    Then the result's exit_code is 1
    And its stdout is "ok\n\nclippy failed (lint):\nerror: usage of an `unsafe` block\n"
    And its bandit_high is 1 and bandit_clean is False
    And its bandit_output is the fake clippy stdout
    And its stderr is "error: could not compile"

  @rule-R8 @rule-R9
  Scenario: A style warning fails the pulse but not the security gate
    Given the fake test result is (0, "ok", "") and the fake clippy result is (0, diag("clippy::needless_return", "warning", text="unneeded return") + "\n" + diag("clippy::ptr_arg", "warning", line=2, text="writing &Vec"), "")
    When runner.send_pulse(the default workspace) is called
    Then the result's exit_code is 1
    And its stdout is "ok\n\nclippy failed (lint):\nwarning: unneeded return\nwarning: writing &Vec\n"
    And its bandit_high is 0 and bandit_clean is True

  @rule-R8 @rule-R9
  Scenario: Clippy failing with no findings shows its stderr
    Given the fake test result is (0, "ok", "") and the fake clippy result is (101, "", "error: could not find Cargo.toml")
    When runner.send_pulse(the default workspace) is called
    Then the result's exit_code is 1
    And its stdout is "ok\n\nclippy failed (lint):\nerror: could not find Cargo.toml"

  @rule-R8 @rule-R9
  Scenario: A suppression fails the pulse even when clippy is silent
    Given the fake test result is (0, "ok", "") and the fake clippy result is (0, "", "")
    When runner.send_pulse({"widget.rs": "#[allow(clippy::ptr_arg)]\npub fn n(v: &Vec<i32>) -> usize { v.len() }\n", "widget_test.rs": "use pulse::n;\n#[test]\nfn t() { assert_eq!(n(&vec![1]), 1); }\n"}) is called
    Then the result's exit_code is 1
    And its stdout is "ok\n\nlint suppression not allowed (allow/expect attributes):\nwidget.rs:1: #[allow(clippy::ptr_arg)]"
    And its bandit_clean is True

  @rule-R9
  Scenario: Lint findings come before suppressions in stdout
    Given the fake test result is (0, "ok", "") and the fake clippy result is (0, diag("clippy::needless_return", "warning", text="unneeded return"), "")
    When runner.send_pulse({"widget.rs": "#![allow(dead_code)]\npub fn f() -> i32 { return 1; }\n"}) is called
    Then its stdout is "ok\n\nclippy failed (lint):\nwarning: unneeded return\n\n\nlint suppression not allowed (allow/expect attributes):\nwidget.rs:1: #![allow(dead_code)]"

  @rule-R10
  Scenario: The Rust pod is not wired in yet and the other runners are unchanged
    Then polyglot_pod_builder._SUPPORTED_LANGUAGES == ("python", "typescript", "go")
    And GoRunner().describe()["image"] is "localhost/ace-go-harness:latest" and PodmanRunner().describe()["image"] is "localhost/ace-harness:latest"
    And acezero.agents.rust_runner.PodmanRunner is acezero.agents.podman_runner.PodmanRunner and acezero.agents.rust_runner._run_streaming is acezero.agents.podman_runner._run_streaming

  @rule-R11
  Scenario: In the real image a clean crate passes and is formatted
    Given a started RustRunner (skipped unless podman and the Rust image are available)
    When send_pulse(the default workspace) is called
    Then the result's exit_code is 0 and bandit_high is 0
    And formatted_files["widget.rs"] == "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n"

  @rule-R11
  Scenario: In the real image a failing test, unsafe code, a clippy lint and a suppression each fail the pulse
    Given a started RustRunner (skipped unless podman and the Rust image are available)
    Then send_pulse with the default widget.rs and widget_test.rs "use pulse::add;\n#[test]\nfn adds() { assert_eq!(add(2, 2), 5); }\n" gives exit_code 1
    And send_pulse with widget.rs "pub fn d(p: *const i32) -> i32 { unsafe { *p } }\n" and widget_test.rs "#[test]\nfn t() {}\n" gives exit_code 1 and bandit_high >= 1
    And send_pulse with widget.rs "pub fn n(v: &Vec<i32>) -> usize { v.len() }\n" and widget_test.rs "#[test]\nfn t() {}\n" gives exit_code 1 and "clippy::ptr_arg" in stdout
    And send_pulse with widget.rs "#[allow(clippy::ptr_arg)]\npub fn n(v: &Vec<i32>) -> usize { v.len() }\n" and widget_test.rs "#[test]\nfn t() {}\n" gives exit_code 1 and "lint suppression not allowed" in stdout
