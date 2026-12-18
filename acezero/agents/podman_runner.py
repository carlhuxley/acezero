# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
PodmanRunner — production ContainerRunner backed by rootless Podman.

Hot sandbox: one persistent container per session (podman run -d sleep infinity).
Workspace is a host-side directory bind-mounted into the container at /workspace.
On Linux the host directory lives under /dev/shm (tmpfs), so file writes from the
host are instantly visible inside the container with zero copy overhead.
Tests skip gracefully when podman is absent.
"""
import json
import os
import secrets
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

from acezero.agents.podman_orchestrator import PulseResult, canonical_hash
from acezero.ui.broadcaster import broadcast_event, current_phase
from acezero.ui.events import ExecutionStreamEvent
from acezero.utils.pulse_verdict import check_pulse

_REMOTE_WS = "/workspace"
_BANDIT_COMMAND = (
    "python", "-m", "bandit", "-r", "/workspace", "--format", "json", "-q",
    "--ignore-nosec",
)
# features/call_trace.feature: the pytest plugin trace_functions loads, and
# the most one trace may take (about one more run of the failing tests).
_CALLTRACE_PLUGIN = Path(__file__).resolve().parent.parent / "harness" / "ace_calltrace.py"
_VERDICT_PLUGIN = Path(__file__).resolve().parent.parent / "harness" / "ace_verdict.py"
# features/mutation_advice.feature (glue): the in-sandbox mutant driver,
# and the most one mutant's test run may take.
_MUTATE_DRIVER = Path(__file__).resolve().parent.parent / "harness" / "ace_mutate.py"
_MUTANT_LIMIT_SECONDS = 60
_TRACE_LIMIT_SECONDS = 120
_REAP_SCRIPT = (
    'for d in /proc/[0-9]*; do p=${d#/proc/}; [ "$p" -gt 2 ] && '
    '[ "$p" != "$$" ] && kill -9 "$p" 2>/dev/null; done; true'
)


def _run_streaming(
    cmd: list[str],
    *,
    timeout: float | None = None,
    text: bool = True,
) -> subprocess.CompletedProcess:
    """Popen-based equivalent of
    `subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)`
    that additionally broadcasts one `ExecutionStreamEvent(status="chunk")`
    per line of stdout/stderr as it's produced, tagged with
    `broadcaster.current_phase()`. Returns the same shape `subprocess.run`
    does (`.returncode`/`.stdout`/`.stderr`) so every existing caller
    (`_parse_bandit`, `_parse_gosec`, `_parse_vitest`, `_parse_eslint`, the
    `vet_proc.returncode`/`.stdout` checks in go_runner.py) needs no changes
    beyond the call-site swap.

    Drains stdout and stderr CONCURRENTLY via two reader threads -- the
    classic pipe-buffer deadlock: a naive sequential `.stdout.read()` then
    `.stderr.read()` hangs forever if the child fills the undrained pipe's
    OS buffer while nothing is reading it. `subprocess.run`'s own
    `communicate()` avoids this the same way internally.
    """
    phase = current_phase()
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=text, bufsize=1,
    )
    out_lines: list[str] = []
    err_lines: list[str] = []

    def _drain(pipe, sink: list[str]) -> None:
        for line in iter(pipe.readline, ""):
            sink.append(line)
            if phase:
                broadcast_event(ExecutionStreamEvent(
                    phase=phase, status="chunk", stdout_chunk=line.rstrip("\n"),
                ))
        pipe.close()

    t_out = threading.Thread(target=_drain, args=(proc.stdout, out_lines), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, err_lines), daemon=True)
    t_out.start()
    t_err.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        t_out.join(timeout=2)
        t_err.join(timeout=2)
        raise
    t_out.join()
    t_err.join()
    return subprocess.CompletedProcess(cmd, proc.returncode, "".join(out_lines), "".join(err_lines))


_HARNESS_LABEL = "ace.harness"
_OWNER_LABEL = "ace.owner_pid"


def _owner_is_gone(owner: str) -> bool:
    """True only for a numeric pid with no live process; anything doubtful
    (live, not ours to signal, unparseable) keeps the container."""
    if not owner.isdigit():
        return False
    try:
        os.kill(int(owner), 0)
    except ProcessLookupError:
        return True
    except (PermissionError, OverflowError, OSError):
        return False
    return False


def _reap_orphaned_containers() -> None:
    """Remove harness containers whose owning process has exited. Only
    containers labelled by PodmanRunner are considered; a failing podman
    listing is ignored."""
    result = subprocess.run(
        ["podman", "ps", "-a", "--filter", f"label={_HARNESS_LABEL}=1",
         "--format", f'{{{{.Names}}}}\t{{{{index .Labels "{_OWNER_LABEL}"}}}}'],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return
    for row in result.stdout.splitlines():
        name, _, owner = row.partition("\t")
        if name and _owner_is_gone(owner.strip()):
            subprocess.run(["podman", "rm", "-f", name], capture_output=True)
            for base in (Path("/dev/shm"), Path("/tmp")):
                shutil.rmtree(base / f"ace_ws_{name}", ignore_errors=True)


class PodmanRunner:
    """
    ContainerRunner implementation using rootless Podman.

    Lifecycle:
        runner = PodmanRunner()
        runner.start()          # launches container with tmpfs workspace mounted
        result = runner.send_pulse({"test.py": ..., "impl.py": ...})
        runner.stop()           # removes container and workspace
    """

    def __init__(
        self,
        image: str = "localhost/ace-harness:latest",
        container_name: str | None = None,
        cpus: str = "0.5",
        memory: str = "256m",
        pids_limit: str = "100",
        test_timeout: int = 10,
        writable_workdir: bool = False,
        pulse_timeout: int = 300,
    ) -> None:
        self._image = image
        self._name = container_name or f"harness_{uuid.uuid4().hex[:8]}"
        self._cpus = cpus
        self._memory = memory
        # Caps total processes/OS threads in the container's PID namespace --
        # defense against generated code fork-bombing or spawning unbounded
        # OS threads (goroutines are user-space and multiplexed onto a small
        # OS thread pool by the Go runtime, so this doesn't cap concurrency
        # itself, only runaway process/thread creation). 100 is generous
        # headroom above what a real `go test -race` run needs -- confirmed
        # live against the full existing pod test suites plus a full
        # characterization+extraction+Go-synthesis migration run.
        self._pids_limit = pids_limit
        self._test_timeout = test_timeout
        self._pulse_timeout = pulse_timeout
        # RED/GREEN pods keep pytest's cwd on the read-only /workspace mount so
        # generated code can't rewrite its own test file mid-run. Validation
        # runners (validate_module, ContractValidator, the `ace project`
        # assembly run) instead run pytest with cwd on the writable /tmp tmpfs,
        # so a module that legitimately does relative-path disk I/O (atomic
        # manifest writes, etc.) can be verified. The /workspace mount stays
        # read-only either way — only the working directory changes.
        self._writable_workdir = writable_workdir
        self._alive = False
        self._host_ws: Path | None = None

    def describe(self) -> dict[str, object]:
        """Return this runner's identity and container configuration."""
        workdir = "/tmp" if self._writable_workdir else "/workspace"
        return {
            "runner": type(self).__name__,
            "image": self._image,
            "container": self._name,
            "network": "none",
            "workspace": "/workspace (read-only)",
            "workdir": workdir,
            "cpus": self._cpus,
            "memory": self._memory,
            "pids_limit": self._pids_limit,
            "test_timeout": self._test_timeout,
        }

    # ------------------------------------------------------------------
    # ContainerRunner protocol
    # ------------------------------------------------------------------

    def start(self) -> None:
        # Host-side workspace: prefer /dev/shm (always tmpfs), fall back to /tmp
        shm = Path("/dev/shm")
        base = shm if shm.is_dir() else Path("/tmp")
        self._host_ws = base / f"ace_ws_{self._name}"
        if self._host_ws.exists():
            shutil.rmtree(self._host_ws)
        self._host_ws.mkdir(parents=True)
        # World-readable/executable so the container's non-root (or capability-
        # dropped root) user can read workspace files despite the uid remap from
        # rootless Podman's user namespace. The workspace mount itself is read-only
        # (see -v ...:ro below) so the write bit no longer does anything for the
        # container; left permissive since the host process still needs full
        # access to clear/rewrite the workspace between pulses.
        self._host_ws.chmod(0o777)

        subprocess.run(
            ["podman", "rm", "-f", self._name],
            capture_output=True,
        )
        _reap_orphaned_containers()
        run_cmd = [
            "podman", "run", "-d",
            "--name", self._name,
            # features/sandbox_lifecycle.feature: who owns this container, so
            # a later start() can remove it if this process dies without
            # stop() (SIGKILL, WSL shutdown).
            "--label", f"{_HARNESS_LABEL}=1",
            "--label", f"{_OWNER_LABEL}={os.getpid()}",
            "--network", "none",
            "--cpus", self._cpus,
            "--memory", self._memory,
            # Belt-and-suspenders alongside --cap-drop/--cpus/--memory: caps
            # total processes+threads regardless of how they're spawned
            # (fork bomb, thread-per-connection bug, etc.) rather than
            # relying on CPU/memory pressure to eventually stop it.
            "--pids-limit", self._pids_limit,
            # tini-based init reaps zombie child processes (esbuild, node forks)
            # so they don't accumulate and saturate the process table.
            "--init",
            # Drop every ambient capability and block acquiring new ones. Without
            # this, retained caps like CAP_SYS_ADMIN would let generated code
            # remount a read-only workspace mount as read-write from inside.
            "--cap-drop", "all",
            "--security-opt", "no-new-privileges",
            # Container's own rootfs read-only too, not just the workspace
            # bind-mount below -- generated code gets no writable path
            # anywhere except the explicit tmpfs /tmp mount.
            "--read-only",
            # Bind-mount the host tmpfs dir as the container workspace, read-only.
            # Generated code can read its own test/impl files but can't rewrite
            # them mid-run to fake a pass; canonical_hash pulse verification
            # (podman_orchestrator.py) is defense-in-depth on top of this, not
            # the primary control. The host still has full write access to the
            # same directory outside the container's mount view, so send_pulse()
            # can keep clearing/repopulating it between pulses as before.
            "-v", f"{self._host_ws}:{_REMOTE_WS}:z,ro",
            # Container's own /tmp on RAM too
            "--mount", "type=tmpfs,dst=/tmp",
            self._image, "sleep", "infinity",
        ]
        result = subprocess.run(run_cmd, capture_output=True, text=True)
        if result.returncode != 0:
            # subprocess.CalledProcessError's default __str__ omits captured
            # output entirely (just cmd + returncode) -- surface the real
            # podman error instead of leaving callers to guess from a bare
            # "exit status 125".
            raise RuntimeError(
                f"podman run failed (exit {result.returncode}) for {self._name}:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
        self._alive = True

        from acezero.ui.broadcaster import broadcast_event
        from acezero.ui.events import SandboxPostureEvent

        broadcast_event(SandboxPostureEvent(
            pod_name=self._name,
            network_mode="none",
            cap_drop="all",
            no_new_privileges=True,
            rootless=True,
            read_only_root=True,
            ro_mounts=[str(self._host_ws)],
        ))

    def stop(self) -> None:
        subprocess.run(
            ["podman", "rm", "-f", self._name],
            capture_output=True,
        )
        if self._host_ws and self._host_ws.exists():
            shutil.rmtree(self._host_ws, ignore_errors=True)
        self._alive = False

    def is_alive(self) -> bool:
        if not self._alive:
            return False
        result = subprocess.run(
            ["podman", "inspect", self._name, "--format", "{{.State.Status}}"],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0 and "running" in result.stdout

    def _write_workspace(self, files: dict[str, str]) -> None:
        # Clear workspace then write exactly the pulse's files directly to the
        # bind-mounted host path — visible in the container immediately, no copy.
        for existing in self._host_ws.iterdir():
            if existing.is_dir():
                shutil.rmtree(existing)
            else:
                existing.unlink()
        for name, content in files.items():
            # Package-layout pods key files by project-relative path
            # ("acezero/agents/x.py"); refuse anything that could escape the
            # workspace before writing it.
            rel = Path(name)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"refusing pulse file outside the workspace: {name!r}")
            target = self._host_ws / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)

    def _reap_strays(self) -> None:
        """Kill stray processes in this container, preserving init and sleep."""
        subprocess.run(
            ["podman", "exec", self._name, "sh", "-c", _REAP_SCRIPT],
            capture_output=True,
        )

    def send_pulse(self, files: dict[str, str]) -> PulseResult:
        token = secrets.token_hex(16)
        self._write_workspace({**files, "_ace_verdict.py": _VERDICT_PLUGIN.read_text()})

        # cwd on /tmp (writable tmpfs) for validation runners; on the read-only
        # /workspace for RED/GREEN pods. Either way pytest collects from
        # /workspace and the mount stays read-only.
        workdir = "/tmp" if self._writable_workdir else _REMOTE_WS
        pytest_cmd = [
            "podman",
            "exec",
            "--workdir",
            workdir,
            "--env",
            f"PYTHONPATH={_REMOTE_WS}",
            "--env",
            f"ACE_VERDICT_TOKEN={token}",
            self._name,
            "timeout",
            "-k",
            "5",
            str(self._pulse_timeout),
            # -B: don't write __pycache__/.pyc; -p no:cacheprovider: don't
            # write .pytest_cache — the workspace mount is read-only.
            # --showlocals: each failing frame's locals, which the
            # failure digest keeps for GREEN after its E lines
            # (features/pytest_failure_digest.feature part 3).
            "python",
            "-B",
            "-P",
            "-m",
            "pytest",
            _REMOTE_WS,
            "-v",
            "--tb=short",
            "--showlocals",
            f"--timeout={self._test_timeout}",
            "-p",
            "no:cacheprovider",
            "-p",
            "_ace_verdict",
        ]
        self._reap_strays()
        pytest_result = _run_streaming(
            pytest_cmd,
            timeout=self._pulse_timeout + 30,
        )
        check = check_pulse(pytest_result.returncode, pytest_result.stdout, token)

        # Runs AFTER pytest, not before — by the time a
        # HIGH finding aborts the cycle (podman_orchestrator.py's Security
        # gate), the code has already executed once inside the container.
        # This is a commit-time/retry gate, not a pre-execution check; the
        # actual containment is --network none + the read-only workspace
        # mount (start(), above), not Bandit.
        bandit_result = _run_streaming(
            ["podman", "exec", self._name, *_BANDIT_COMMAND],
        )

        # Hash computed from host-side files (same bytes as container via bind mount)
        h_executed = self._compute_workspace_hash(list(files.keys()))

        timed_out = pytest_result.returncode in (124, 137)
        verdict_failed = pytest_result.returncode == 0 and not check.passed

        if verdict_failed:
            stderr = f"verdict check failed: {check.reason}\n" + pytest_result.stderr
        elif timed_out:
            stderr = (
                f"pulse timed out after {self._pulse_timeout}s: "
                "test collection or a test did not finish\n" + pytest_result.stderr
            )
        else:
            stderr = pytest_result.stderr

        return PulseResult(
            exit_code=1 if verdict_failed else pytest_result.returncode,
            stdout=check.stdout,
            stderr=stderr,
            **_parse_bandit(bandit_result.stdout or bandit_result.stderr),
            h_executed=h_executed,
        )

    def trace_functions(
        self, files: dict[str, str], test_ids: list[str], targets: list[str],
    ) -> str:
        """Run test_ids with the call-trace plugin and return pytest's stdout,
        whose ACE-RAN lines name each function in targets that ran
        (features/call_trace.feature, glue). Writes files plus the plugin as
        _ace_calltrace.py, as send_pulse writes its files. No bandit and no
        hash check: the output only guides GREEN's prompt, it is never a
        verdict. "" when it runs out of time or podman fails; never raises.
        """
        try:
            plugin = _CALLTRACE_PLUGIN.read_text()
            self._write_workspace({**files, "_ace_calltrace.py": plugin})
            workdir = "/tmp" if self._writable_workdir else _REMOTE_WS
            self._reap_strays()
            result = _run_streaming(
                [
                    "podman", "exec", "--workdir", workdir,
                    "--env", f"PYTHONPATH={_REMOTE_WS}",
                    "--env", f"ACE_TRACE_ROOT={_REMOTE_WS}",
                    "--env", f"ACE_TRACE_FILES={os.pathsep.join(targets)}",
                    self._name,
                    # Killing `podman exec` on the host would leave pytest
                    # running in the container, so the limit is enforced
                    # inside it; the host-side timeout is only a backstop.
                    "timeout", "-k", "5", str(_TRACE_LIMIT_SECONDS),
                    "python", "-B", "-P", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                    "-p", "_ace_calltrace", f"--timeout={self._test_timeout}",
                    *(f"{_REMOTE_WS}/{test_id}" for test_id in test_ids),
                ],
                timeout=_TRACE_LIMIT_SECONDS + 15,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            return ""
        # 124/137: `timeout` stopped it; 125-127: podman could not run it.
        if result.returncode >= 124:
            return ""
        return result.stdout

    def run_mutants(
        self, files: dict[str, str], test_ids: list[str], module: str, mutants: list[str],
    ) -> list[str] | None:
        """Run test_ids once against each mutant source of `module`, all in
        one `podman exec` (features/mutation_advice.feature, glue): the
        workspace is written once, with acezero/harness/ace_mutate.py as
        _ace_mutate.py and each mutant as _ace_mutants/<n>.txt, and the
        driver runs pytest per mutant with the mutant imported in place of
        the module. One outcome per mutant, in order: "survived", "killed"
        or "error". None when the baseline (the tests against the code as
        it stands) fails, or the session can't run. No bandit and no hash
        check: a mutant swaps an operator or a constant in code that has
        already passed both, and the result is advice, never a verdict.
        Never raises."""
        if not mutants:
            return []
        try:
            self._write_workspace({
                **files,
                "_ace_mutate.py": _MUTATE_DRIVER.read_text(),
                **{f"_ace_mutants/{index}.txt": source for index, source in enumerate(mutants)},
            })
            workdir = "/tmp" if self._writable_workdir else _REMOTE_WS
            limit = _MUTANT_LIMIT_SECONDS * (len(mutants) + 1)
            self._reap_strays()
            result = _run_streaming(
                [
                    "podman", "exec", "--workdir", workdir,
                    "--env", f"PYTHONPATH={_REMOTE_WS}",
                    self._name,
                    "timeout", "-k", "5", str(limit),
                    "python", "-B", "-P", f"{_REMOTE_WS}/_ace_mutate.py", module,
                    str(self._test_timeout), str(_MUTANT_LIMIT_SECONDS),
                    *(f"{_REMOTE_WS}/{test_id}" for test_id in test_ids),
                ],
                timeout=limit + 15,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        return mutant_outcomes(result.stdout, len(mutants))

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _compute_workspace_hash(self, filenames: list[str]) -> str:
        """Read the named files from the host workspace and compute canonical_hash."""
        executed: dict[str, str] = {}
        for name in filenames:
            path = self._host_ws / name
            if path.exists():
                executed[name] = path.read_text()
        return canonical_hash(executed) if executed else ""


def mutant_outcomes(stdout: str, count: int) -> list[str] | None:
    """The outcomes ace_mutate.py printed, one per mutant in order; None
    unless the baseline passed. A mutant with no line (the session ran out
    of time first) is an "error"."""
    lines = [line.split() for line in (stdout or "").splitlines() if line.startswith("ACE-MUTANT ")]
    if ["ACE-MUTANT", "baseline", "passed"] not in lines:
        return None
    seen = {
        int(parts[1]): parts[2]
        for parts in lines
        if len(parts) == 3 and parts[1].isdigit() and parts[2] in ("survived", "killed", "error")
    }
    return [seen.get(index, "error") for index in range(count)]


def _parse_bandit(raw: str) -> dict:
    high = medium = low = 0
    try:
        data = json.loads(raw)
        totals = data.get("metrics", {}).get("_totals", {})
        high = int(totals.get("SEVERITY.HIGH", 0))
        medium = int(totals.get("SEVERITY.MEDIUM", 0))
        low = int(totals.get("SEVERITY.LOW", 0))
    except (json.JSONDecodeError, KeyError, TypeError):
        pass
    return {
        "bandit_output": raw,
        "bandit_high": high,
        "bandit_medium": medium,
        "bandit_low": low,
        "bandit_clean": high == 0,
    }
