# Issue #118, step 3 of splitting acezero/cli/project_builder.py (see
# the project builder's behaviour spec, rule "Assembly testing
# and entry-module checks"). Build in two passes:
#   Pass 1, the new module ([R1]-[R7]):
#   ace tdd --feature features/project_assembly.feature
#     --impl acezero/cli/project_assembly.py
#     --test tests/test_project_assembly.py
#     --scenario "The entry script check is a pytest file naming the entry"
#     --scenario "The script check is added only for an entry module that exists"
#     --scenario "No tests means a pass without a sandbox"
#     --scenario "Source, tests and extra tests go into one flat sandbox run"
#     --scenario "An image build failure is reported without a sandbox run"
#     --scenario "Third-party packages are inferred without sibling modules"
#     --scenario "Sandbox errors are reported and the sandbox is stopped"
#     --scenario "A failed run reports at most 2000 characters"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 8 of 8 (2026-11-16, $0.15). Review: GREEN wrote its own
#   infer_third_party_packages in project_assembly.py instead of importing
#   the one in acezero.utils.third_party_imports, so stdlib imports (os, sys) became
#   packages and yaml was not mapped to PyYAML: every real assembly would
#   fail its image build. The tests patched ensure_image_with_packages, so
#   none saw it. It also made extra_tests positional and read files without
#   _safe_read. Rules R3 and R5 now say so, and three scenarios were added
#   and built with --scenario: "Packages are ACE's own inference: stdlib
#   left out, PyPI names mapped", "extra_tests is keyword-only" and "An
#   unreadable file is sent as empty text". Rebuild 3 of 3 ($0.05). Hand
#   changes after it: the module docstring (it named the spec file) and one
#   extra blank line; tests/test_entry_module_wiring.py and
#   tests/test_project_builder.py now import from project_assembly.
#   Pass 2, project_builder.py uses it ([R8]):
#   ace tdd --feature features/project_assembly.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_project_assembly_wiring.py
#     --scenario "project_builder uses project_assembly"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2 built 1 of 1 (2026-11-16, $0.02). Review: GREEN kept passing
#   extra_tests only when set (needed: three assembler doubles in
#   tests/test_project_builder.py take (t, s)) but dropped the comment
#   saying why; restored by hand.
#
# The whole-project test run that ace project does after its modules are
# built (assembly), and the script check for the entry module (#115), move
# to their own module, unchanged.
#
# Today (checked 2026-11-16 at an earlier commit): acezero/cli/project_builder.py
# defines, near its end,
#   ENTRY_SMOKE_TEST = "test_ace_entry_runs_as_script.py"
#   def entry_smoke_test(entry: str) -> str
#   def _run_assembly(test_dir, src_dir, *, extra_tests=None) -> tuple[bool, list[str]]
# and private _safe_read(path) -> str (the file's text, "" on OSError),
# which ProjectBuilder also uses elsewhere. ProjectBuilder.__init__ sets
# self._assemble = assembler or _run_assembly, and build() builds the
# script check's keyword arguments inline:
#   smoke = (
#       {"extra_tests": {ENTRY_SMOKE_TEST: entry_smoke_test(self._entry)}}
#       if self._entry and (src_dir / f"{self._entry}.py").is_file() else {}
#   )
#   passed, failures = self._assemble(test_dir, src_dir, **smoke)
# tests/test_entry_module_wiring.py imports ENTRY_SMOKE_TEST and
# entry_smoke_test from project_builder; tests/test_project_builder.py
# imports _run_assembly (class TestAssemblySandboxImage).
#
# acezero/cli/project_assembly.py (new) has exactly these public names:
#   ENTRY_SMOKE_TEST: str
#   entry_smoke_test(entry: str) -> str
#   entry_extra_tests(entry: str, src_dir: Path) -> dict[str, str]
#   run_assembly(test_dir: Path, src_dir: Path, *, extra_tests: dict[str, str] | None = None) -> tuple[bool, list[str]]
# and its own private _safe_read. It imports only the standard library at
# module level. run_assembly imports, inside the function as today,
# PodmanOrchestrator and SecurityBreachError from
# acezero.agents.podman_orchestrator, PodmanRunner from
# acezero.agents.podman_runner, SandboxImageBuildError and
# ensure_image_with_packages from acezero.agents.sandbox_image_builder, and
# infer_third_party_packages from acezero.utils.third_party_imports, so
# tests patch those names where they are defined, as
# tests/test_project_builder.py's TestAssemblySandboxImage does with
#   patch("acezero.agents.sandbox_image_builder.ensure_image_with_packages", ...)
#   patch("acezero.agents.podman_runner.PodmanRunner")
#   patch("acezero.agents.podman_orchestrator.PodmanOrchestrator")
# Copy run_assembly's body from _run_assembly unchanged.
#
# Rules:
#   [R1] ENTRY_SMOKE_TEST == "test_ace_entry_runs_as_script.py".
#        entry_smoke_test(entry) returns, for entry "cli", exactly
#          "import subprocess\nimport sys\nfrom pathlib import Path\n\n\n"
#          "def test_entry_module_runs_as_a_script():\n"
#          "    here = Path(__file__).resolve().parent\n"
#          "    proc = subprocess.run(\n"
#          "        [sys.executable, str(here / 'cli.py'), '--help'],\n"
#          "        cwd=here, capture_output=True, text=True, timeout=30,\n"
#          "    )\n"
#          "    assert 'Traceback (most recent call last)' not in proc.stderr, (\n"
#          "        'python cli.py --help raised:' + '\\n' + proc.stderr[-2000:]\n"
#          "    )\n"
#        (the Python string literal above, joined), with the entry's name
#        in place of cli in both places, written with repr() as today.
#   [R2] entry_extra_tests(entry, src_dir) returns
#        {ENTRY_SMOKE_TEST: entry_smoke_test(entry)} when entry is not ""
#        and src_dir / f"{entry}.py" is a file, and {} otherwise.
#   [R3] run_assembly puts every src_dir/*.py and test_dir/test_*.py
#        (not recursive; other files in test_dir are left out) into one
#        dict keyed by file name, each read with _safe_read (a file that
#        cannot be read is sent as ""), then adds extra_tests. extra_tests
#        is keyword-only. With no
#        test_dir/test_*.py and no extra_tests it returns (True, []) at
#        once: no image is built and no sandbox starts.
#   [R4] Otherwise it builds the image with
#        ensure_image_with_packages(<inferred packages>), runs one
#        PodmanOrchestrator(PodmanRunner(image=<image>, test_timeout=60,
#        writable_workdir=True)).pulse(files), and stops the orchestrator
#        once however the pulse ends. A passing pulse gives (True, []).
#   [R5] The packages are the return value, passed on unchanged, of
#        acezero.utils.third_party_imports.infer_third_party_packages(list
#        of every file's text, known_local_names=<the file names' stems>),
#        imported inside run_assembly. project_assembly defines no package
#        inference of its own: ACE's function leaves out the standard
#        library and maps import names to PyPI names (yaml -> PyYAML), and a
#        sibling module is never a package. A SandboxImageBuildError gives
#        (False, ["sandbox image build failed: <error>"]) with no
#        orchestrator made.
#   [R6] A pulse raising SecurityBreachError gives
#        (False, ["SecurityBreach: <error>"]); any other exception gives
#        (False, ["assembly run error: <error>"]).
#   [R7] A failed pulse gives (False, [text]), where text is the first of
#        phase.error, phase.output and "assembly tests failed" that is not
#        empty, stripped, then cut to its first 2000 characters.
#   [R8] acezero/cli/project_builder.py has no ENTRY_SMOKE_TEST,
#        entry_smoke_test or _run_assembly, and uses run_assembly and
#        entry_extra_tests from project_assembly. ProjectBuilder's default
#        assembler is project_assembly.run_assembly. _safe_read stays in
#        project_builder: ProjectBuilder still uses it.
#
# Testing strategy, pass 1: pytest's tmp_path holds src/ and tests/
# directories; patch the sandbox names listed above (never run Podman);
# the orchestrator double is patch(...PodmanOrchestrator) whose
# return_value.pulse returns MagicMock(passed=..., error=..., output=...)
# or raises; SecurityBreachError comes from
# acezero.agents.podman_orchestrator and SandboxImageBuildError from
# acezero.agents.sandbox_image_builder.
#
# Pass 2: acezero/cli/project_builder.py changes in exactly these four
# places, each a small patch of its own, and nothing else in the file:
#   1. After the line
#        from acezero.cli.module_status_store import load_module_status, save_module_status
#      add the line
#        from acezero.cli.project_assembly import entry_extra_tests, run_assembly
#   2. In ProjectBuilder.__init__, the line
#        self._assemble = assembler or _run_assembly
#      becomes
#        self._assemble = assembler or run_assembly
#   3. In ProjectBuilder.build, the statement
#            smoke = (
#                {"extra_tests": {ENTRY_SMOKE_TEST: entry_smoke_test(self._entry)}}
#                if self._entry and (src_dir / f"{self._entry}.py").is_file() else {}
#            )
#      becomes the two lines
#            extra_tests = entry_extra_tests(self._entry, src_dir)
#            smoke = {"extra_tests": extra_tests} if extra_tests else {}
#      (the comment above it and the self._assemble call after it stay).
#   4. Delete, near the end of the file, `ENTRY_SMOKE_TEST = ...`, the
#      function `def entry_smoke_test(entry: str) -> str:` and the function
#      `def _run_assembly(` with their bodies and the blank lines between
#      them, so `def _context_from_built` is followed, after two blank
#      lines, by `def _safe_read`.
# Before pass 2, tests/test_entry_module_wiring.py and
# tests/test_project_builder.py are changed by hand to import
# ENTRY_SMOKE_TEST, entry_smoke_test and run_assembly from
# acezero.cli.project_assembly.

Feature: Assembly of an ace project build in its own module
  As ProjectBuilder finishing a build
  I want the whole-project test run and the entry script check in a module of their own
  So that ProjectBuilder can be split and assembly can be tested on its own

  @rule-R1
  Scenario: The entry script check is a pytest file naming the entry
    When entry_smoke_test("cli") is called
    Then it returns exactly the text rule R1 gives for "cli"
    And ENTRY_SMOKE_TEST == "test_ace_entry_runs_as_script.py"
    And entry_smoke_test("backup_scheduler") contains "str(here / 'backup_scheduler.py')" and "'python backup_scheduler.py --help raised:'"
    And entry_smoke_test("backup_scheduler") compiles as Python

  @rule-R2
  Scenario: The script check is added only for an entry module that exists
    Given src_dir holding cli.py
    Then entry_extra_tests("cli", src_dir) == {ENTRY_SMOKE_TEST: entry_smoke_test("cli")}
    And entry_extra_tests("", src_dir) == {}
    And entry_extra_tests("main", src_dir) == {}

  @rule-R3
  Scenario: No tests means a pass without a sandbox
    Given src_dir holding api.py and test_dir holding only helper.py
    When run_assembly(test_dir, src_dir) runs with ensure_image_with_packages and PodmanOrchestrator patched
    Then it returns (True, [])
    And ensure_image_with_packages and PodmanOrchestrator were not called

  @rule-R3 @rule-R4
  Scenario: Source, tests and extra tests go into one flat sandbox run
    Given src_dir holding api.py "import storage\n" and storage.py "X = 1\n", and test_dir holding test_api.py "def test_x(): pass\n" and helper.py "H = 1\n"
    And ensure_image_with_packages returns "localhost/img:1" and the pulse passes
    When run_assembly(test_dir, src_dir, extra_tests={"test_entry.py": "def test_e(): pass\n"}) runs
    Then it returns (True, [])
    And the pulse was called once with exactly {"api.py": "import storage\n", "storage.py": "X = 1\n", "test_api.py": "def test_x(): pass\n", "test_entry.py": "def test_e(): pass\n"}
    And PodmanRunner was called with image="localhost/img:1", test_timeout=60 and writable_workdir=True
    And the orchestrator's stop was called once

  @rule-R5
  Scenario: An image build failure is reported without a sandbox run
    Given src_dir holding api.py "from flask import Flask\n" and test_dir holding test_api.py
    And ensure_image_with_packages raises SandboxImageBuildError("no matching distribution")
    When run_assembly(test_dir, src_dir) runs
    Then it returns (False, ["sandbox image build failed: no matching distribution"])
    And PodmanOrchestrator was not called

  @rule-R5
  Scenario: Third-party packages are inferred without sibling modules
    Given src_dir holding storage.py "def load_data(): return {}\n" and api.py "from flask import Flask\nimport storage\n", and test_dir holding test_api.py
    And the pulse passes
    When run_assembly(test_dir, src_dir) runs
    Then ensure_image_with_packages was called once with frozenset({"flask"})

  @rule-R4 @rule-R6
  Scenario: Sandbox errors are reported and the sandbox is stopped
    Given src_dir holding api.py and test_dir holding test_api.py, with ensure_image_with_packages patched
    When the pulse raises SecurityBreachError("denied")
    Then run_assembly returns (False, ["SecurityBreach: denied"]) and the orchestrator's stop was called once
    When the pulse raises RuntimeError("boom") instead
    Then run_assembly returns (False, ["assembly run error: boom"]) and the orchestrator's stop was called once

  @rule-R7
  Scenario: A failed run reports at most 2000 characters
    Given src_dir holding api.py and test_dir holding test_api.py, with ensure_image_with_packages patched
    When the pulse fails with error "  " + "x" * 3000 + "  " and output ""
    Then run_assembly returns (False, ["x" * 2000])
    And with error None and output " 1 failed \n", it returns (False, ["1 failed"])
    And with error "" and output "", it returns (False, ["assembly tests failed"])

  @rule-R8
  Scenario: project_builder uses project_assembly
    Given acezero.cli.project_builder and acezero.cli.project_assembly are imported
    Then project_builder has no attribute ENTRY_SMOKE_TEST, entry_smoke_test or _run_assembly
    And ProjectBuilder(llm_client=object())._assemble is project_assembly.run_assembly
    And the source of acezero/cli/project_builder.py contains "from acezero.cli.project_assembly import entry_extra_tests, run_assembly"
    And the source of acezero/cli/project_builder.py contains "extra_tests = entry_extra_tests(self._entry, src_dir)"
    And the source of acezero/cli/project_builder.py contains no line starting with "ENTRY_SMOKE_TEST =", "def entry_smoke_test" or "def _run_assembly"

  @rule-R5
  Scenario: Packages are ACE's own inference: stdlib left out, PyPI names mapped
    Given src_dir holding api.py "import os\nimport sys\nimport yaml\nfrom flask import Flask\nimport storage\n" and storage.py "X = 1\n", and test_dir holding test_api.py "def test_x(): pass\n"
    And ensure_image_with_packages and PodmanOrchestrator patched, the pulse passing, and infer_third_party_packages not patched
    When run_assembly(test_dir, src_dir) runs
    Then ensure_image_with_packages was called once with frozenset({"PyYAML", "flask"})
    And acezero.cli.project_assembly has no attribute infer_third_party_packages

  @rule-R3
  Scenario: extra_tests is keyword-only
    When the signature of run_assembly is inspected
    Then its parameters are test_dir, src_dir and extra_tests, and extra_tests is keyword-only with default None

  @rule-R3
  Scenario: An unreadable file is sent as empty text
    Given src_dir holding api.py "X = 1\n" and a directory named "pkg.py", and test_dir holding test_api.py "def test_x(): pass\n"
    And ensure_image_with_packages and PodmanOrchestrator patched, and the pulse passing
    When run_assembly(test_dir, src_dir) runs
    Then it returns (True, [])
    And the pulse's files hold "pkg.py" as "" and "api.py" as "X = 1\n"
