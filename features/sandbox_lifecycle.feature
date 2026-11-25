# Hand-written, not built by ACE: every part touches podman, subprocess,
# os or signal, which ACE's import filter blocks (and acezero.cli.factory cannot
# be imported in its sandbox). The scenarios are the tests' contract.
#
# Every sandbox container ACE starts is removed when the run that started
# it ends, however it ends.
#
# Today (checked 2026-11-01): 76 harness_<id> containers had built up (31
# still running `sleep infinity`, 45 exited), all Go harnesses (impl.go,
# impl_test.go). Measured per test file: tests/test_clean_room_air_gap.py
# leaves one on every full-suite run. PolyglotTDDRunner never stops its
# pods' orchestrators (it has no stop and no finally), so real polyglot
# builds leak too. cmd_tdd already stops its handle in a finally,
# which Ctrl+C runs (KeyboardInterrupt); SIGTERM, SIGHUP (a closed
# terminal) and SIGKILL skip it.
#
# 1. PolyglotTDDRunner.run (acezero/agents/polyglot_tdd_runner.py)
#    After each language's run, in a finally, stops the orchestrator in
#    that language's pod_kwargs ("orchestrator", when present). A stopped
#    PodmanOrchestrator restarts on its next pulse, so a runner reused for
#    another run still works.
#
# 2. Context managers
#    PodmanOrchestrator and TDDRunHandle: __enter__ returns self, __exit__
#    calls stop() and never suppresses the exception, for callers without
#    their own teardown. _build_feature keeps its try/finally, which already
#    stops the handle on every exception (and its CLI tests stub the handle
#    as a MagicMock, whose __exit__ would not call stop).
#
# 3. Signals (acezero/cli/main.py main)
#    Before dispatching, SIGTERM and SIGHUP are handled by raising
#    SystemExit(128 + signum), so every finally and __exit__ runs as it
#    does for Ctrl+C. Only in the main thread; the previous handlers are not
#    restored (the process is exiting).
#
# 4. Reaper (acezero/agents/podman_runner.py)
#    - `podman run` adds --label ace.harness=1 and --label
#      ace.owner_pid=<os.getpid()>.
#    - PodmanRunner.start() first removes (podman rm -f) every container
#      labelled ace.harness=1 whose ace.owner_pid is not a live process
#      (os.kill(pid, 0) raises ProcessLookupError). A live pid, a
#      PermissionError, a missing or non-numeric label: kept. Containers
#      without the label (made before this change, or not by ACE) are never
#      touched. podman failing to list is ignored: start goes on.
#    - This is the only part that covers SIGKILL and a WSL shutdown.
#
# Not here:
# - A pid reused by an unrelated process keeps its old container until that
#   process exits (the safe direction).
# - Workspace directories under /dev/shm of reaped containers: removed by
#   name (ace_ws_<name>) with the container.
#
# Tests (hand-written): tests/test_sandbox_lifecycle.py, with podman calls
# stubbed (subprocess.run patched), plus one real-podman check that skips
# without podman.

Feature: Sandbox containers never outlive their run
  As ACE
  I want every harness container removed when the run that started it ends
  So that crashed, killed or polyglot runs stop leaving containers on sleep infinity

  Scenario: A polyglot run stops each language's orchestrator
    Given a PolyglotTDDRunner whose "go" pod_kwargs hold a recording orchestrator
    When run is called for ["go"]
    Then the orchestrator's stop was called once

  Scenario: A polyglot run that raises still stops the orchestrator
    Given the "go" pod's RED raises RuntimeError
    When run is called for ["go"]
    Then RuntimeError propagates and the orchestrator's stop was called once

  Scenario: The handle and the orchestrator stop when their with block ends
    When a with block on a TDDRunHandle (or a PodmanOrchestrator) raises ValueError
    Then ValueError propagates and stop was called once

  Scenario: SIGTERM runs the finally blocks
    Given main has installed its signal handlers
    When the process receives SIGTERM while a command runs
    Then SystemExit(143) is raised inside the command

  Scenario: Containers are labelled with their owner
    When PodmanRunner.start runs
    Then its podman run command holds --label ace.harness=1 and --label ace.owner_pid=<this pid>

  Scenario Outline: start reaps only harness containers whose owner is gone
    Given podman lists a container labelled ace.harness=1 with ace.owner_pid <owner>
    When PodmanRunner.start runs
    Then that container is <action>

    Examples:
      | owner                    | action  |
      | a pid with no process    | removed |
      | this process's pid       | kept    |
      | ""                       | kept    |
      | "abc"                    | kept    |
