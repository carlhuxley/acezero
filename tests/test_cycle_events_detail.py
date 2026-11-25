# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.agents.tdd_cycle_runner import TDDCycleRunner


def test_r4_event_paths_use_project_relative_paths_only_with_project_root(tmp_path):
    test_file = tmp_path / "tests/test_add.py"
    implementation_file = tmp_path / "src/add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.parent.mkdir(parents=True, exist_ok=True)

    original = "def add(a, b):\n    return 0\n"
    updated = "def add(a, b):\n    return a + b\n"
    implementation_file.write_text(original)

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
        scenario_name="Adds",
    )

    class Pod:
        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            spec.implementation_file.write_text(updated)
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self, project_root=None):
            if project_root is not None:
                self.project_root = project_root
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )

    rooted_log = EventLog(project_root=tmp_path)
    TDDCycleRunner(Pod(), event_log=rooted_log).run(spec)

    rooted_diff = next(
        event
        for event in rooted_log.events
        if event["kind"] == "code_diff" and event["phase"] == "GREEN"
    )
    assert rooted_diff["data"]["path"] == "src/add.py"
    assert rooted_diff["data"]["diff"].startswith(
        "--- a/src/add.py\n+++ b/src/add.py\n"
    )
    rooted_file_keys = {"tests/test_add.py", "src/add.py"}
    rooted_phase_ends = [
        event for event in rooted_log.events if event["kind"] == "phase_end"
    ]
    assert rooted_phase_ends
    assert all(set(event["data"]["files"]) == rooted_file_keys for event in rooted_phase_ends)

    implementation_file.write_text(original)
    unrooted_log = EventLog()
    TDDCycleRunner(Pod(), event_log=unrooted_log).run(spec)

    unrooted_diff = next(
        event
        for event in unrooted_log.events
        if event["kind"] == "code_diff" and event["phase"] == "GREEN"
    )
    assert unrooted_diff["data"]["path"] == str(tmp_path / "src/add.py")
    unrooted_file_keys = {
        str(tmp_path / "tests/test_add.py"),
        str(tmp_path / "src/add.py"),
    }
    unrooted_phase_ends = [
        event for event in unrooted_log.events if event["kind"] == "phase_end"
    ]
    assert unrooted_phase_ends
    assert all(
        set(event["data"]["files"]) == unrooted_file_keys
        for event in unrooted_phase_ends
    )


def test_r11_phase_end_calls_are_scoped_to_each_phase_attempt(tmp_path):
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )

    class Pod:
        def __init__(self):
            self.usage = []
            self.green_attempt = 0

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_attempt += 1
            if self.green_attempt == 1:
                self.usage.append(
                    TokenUsage(
                        cycle_number=2,
                        input_tokens=100,
                        output_tokens=20,
                        actual_model="m-actual",
                        requested_model="m-req",
                        cost_usd=0.01,
                    )
                )
                return PhaseResult(passed=False, output="1 failed")

            self.usage.append(
                TokenUsage(
                    cycle_number=2,
                    input_tokens=200,
                    output_tokens=30,
                    actual_model=None,
                    requested_model="m-esc",
                    cost_usd=None,
                )
            )
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return self.usage

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )

    log = EventLog()
    TDDCycleRunner(Pod(), event_log=log).run(spec)

    green_ends = [
        event
        for event in log.events
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    ]
    assert len(green_ends) == 2
    assert green_ends[0]["data"]["calls"] == [
        {
            "model": "m-actual",
            "input_tokens": 100,
            "output_tokens": 20,
            "cost_usd": 0.01,
        }
    ]
    assert green_ends[1]["data"]["calls"] == [
        {
            "model": "m-esc",
            "input_tokens": 200,
            "output_tokens": 30,
            "cost_usd": None,
        }
    ]

    red_ends = [
        event
        for event in log.events
        if event["kind"] == "phase_end" and event["phase"] == "RED"
    ]
    refactor_ends = [
        event
        for event in log.events
        if event["kind"] == "phase_end" and event["phase"] == "REFACTOR"
    ]
    assert len(red_ends) == 1
    assert red_ends[0]["data"]["calls"] == []
    assert len(refactor_ends) == 1
    assert refactor_ends[0]["data"]["calls"] == []


def test_r12_green_retrieved_bullet_ids_are_emitted_only_when_present(tmp_path):
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )

    class Pod:
        def __init__(self, retrieved_bullet_ids):
            self.retrieved_bullet_ids = retrieved_bullet_ids

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            return PhaseResult(
                passed=True,
                output="1 passed",
                retrieved_bullet_ids=self.retrieved_bullet_ids,
            )

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )

    log = EventLog()
    result = TDDCycleRunner(
        Pod(["ctx-1", "ctx-2"]), event_log=log
    ).run(spec)

    assert result.success
    assert result.green_attempts == 1
    green_end_index = next(
        index
        for index, event in enumerate(log.events)
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    )
    assert log.events[green_end_index + 1] == {
        "kind": "bullets_retrieved",
        "scenario": "Adds",
        "cycle": 2,
        "phase": "GREEN",
        "data": {"attempt": 1, "ids": ["ctx-1", "ctx-2"]},
    }

    no_bullets_log = EventLog()
    TDDCycleRunner(Pod(None), event_log=no_bullets_log).run(spec)
    assert not any(
        event["kind"] == "bullets_retrieved" for event in no_bullets_log.events
    )


def test_r13_unwritten_green_code_is_not_kept_but_written_code_is(tmp_path):
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    original = "def add(a, b):\n    return 0\n"
    subtraction = "def add(a, b):\n    return a - b\n"
    addition = "def add(a, b):\n    return a + b\n"
    spec.implementation_file.write_text(original)

    class Pod:
        def __init__(self):
            self.green_attempt = 0
            self.last_phase_files = {}

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_attempt += 1
            self.last_phase_files = {spec.implementation_file: subtraction}
            if self.green_attempt == 1:
                return PhaseResult(passed=False, output="1 failed")
            spec.implementation_file.write_text(addition)
            self.last_phase_files = {spec.implementation_file: addition}
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )

    log = EventLog()
    result = TDDCycleRunner(Pod(), event_log=log).run(spec)

    assert result.success
    green_ends = [
        index
        for index, event in enumerate(log.events)
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    ]
    assert len(green_ends) == 2

    first_diff = log.events[green_ends[0] + 1]
    assert first_diff["kind"] == "code_diff"
    assert first_diff["data"]["kept"] is False
    assert "+    return a - b\n" in first_diff["data"]["diff"]

    second_diff = log.events[green_ends[1] + 1]
    assert second_diff["kind"] == "code_diff"
    assert second_diff["data"]["kept"] is True
    assert "+    return a + b\n" in second_diff["data"]["diff"]
    assert not any(
        event["kind"] == "code_diff"
        and event["phase"] == "GREEN"
        and event["data"]["kept"] is False
        for event in log.events[green_ends[1] + 1 :]
    )
    assert spec.implementation_file.read_text() == addition

    class OnDiskOnlyPod:
        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            spec.implementation_file.write_text(addition)
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    disk_only_spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "other_test_add.py",
        implementation_file=tmp_path / "other_add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    disk_only_spec.implementation_file.write_text(original)
    disk_only_log = EventLog()
    TDDCycleRunner(OnDiskOnlyPod(), event_log=disk_only_log).run(disk_only_spec)

    disk_diffs = [
        event for event in disk_only_log.events if event["kind"] == "code_diff"
    ]
    assert len(disk_diffs) == 1
    assert disk_diffs[0]["data"]["kept"] is True
    assert "+    return a + b\n" in disk_diffs[0]["data"]["diff"]
    assert disk_only_spec.implementation_file.read_text() == addition


def test_r14_learned_bullets_are_logged_before_no_logger_return(tmp_path):
    from acezero.agents.tdd_cycle_runner import CycleResult
    from acezero.storage.schemas import DeltaBullet

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )

    log = EventLog()
    runner = TDDCycleRunner(object(), event_log=log, playbook_id="pb")
    phase_result = PhaseResult(passed=True, output="")
    result = CycleResult(
        success=True,
        feature_requirement=spec.feature_requirement,
        red_result=phase_result,
        green_result=phase_result,
        refactor_result=None,
        green_attempts=1,
        token_usage=[],
        learned_bullets=[
            DeltaBullet(section="s1", content="c1"),
            DeltaBullet(section="s2", content="c2"),
        ],
    )

    runner._log(spec, result)

    assert len(log.events) == 2
    assert log.events == [
        {
            "kind": "bullet_learned",
            "scenario": "Adds",
            "cycle": 2,
            "phase": "LEARN",
            "data": {"section": "s1", "content": "c1", "playbook_id": "pb"},
        },
        {
            "kind": "bullet_learned",
            "scenario": "Adds",
            "cycle": 2,
            "phase": "LEARN",
            "data": {"section": "s2", "content": "c2", "playbook_id": "pb"},
        },
    ]

    events_before_empty_result = list(log.events)
    empty_result = CycleResult(
        success=True,
        feature_requirement=spec.feature_requirement,
        red_result=phase_result,
        green_result=phase_result,
        refactor_result=None,
        green_attempts=1,
        token_usage=[],
    )
    runner._log(spec, empty_result)
    assert log.events == events_before_empty_result


def test_r17_cycle_completed_payload_paths_follow_event_log_project_root(tmp_path):
    from unittest.mock import MagicMock

    from acezero.audit.schemas import AuditEventType
    from acezero.utils.build_cost import cycle_cost

    test_file = tmp_path / "tests/test_add.py"
    implementation_file = tmp_path / "src/add.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    updated = "def add(a, b):\n    return a + b\n"

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=2,
        scenario_name="Adds",
        extra_target_files=[tmp_path / "src/util.py"],
    )

    class Pod:
        def __init__(self):
            self.green_attempt = 0

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_attempt += 1
            if self.green_attempt == 1:
                return PhaseResult(passed=False, output="AssertionError: expected 3 got 0")
            spec.implementation_file.write_text(updated)
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.project_root = tmp_path

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            pass

    def completed_payload(audit):
        payloads = [
            call.kwargs["payload"]
            for call in audit.emit_simple.call_args_list
            if call.kwargs.get("event_type") == AuditEventType.CYCLE_COMPLETED
        ]
        assert len(payloads) == 1
        return payloads[0]

    rooted_audit = MagicMock()
    TDDCycleRunner(Pod(), event_log=EventLog(), audit_client=rooted_audit).run(spec)
    rooted_payload = completed_payload(rooted_audit)

    implementation_file.unlink()
    unrooted_audit = MagicMock()
    TDDCycleRunner(Pod(), event_log=None, audit_client=unrooted_audit).run(spec)
    unrooted_payload = completed_payload(unrooted_audit)

    assert rooted_payload["implementation"] == "src/add.py"
    assert rooted_payload["edit_files"] == ["src/util.py"]
    assert rooted_payload["test_file"] == "tests/test_add.py"
    assert unrooted_payload["implementation"] == str(tmp_path / "src/add.py")
    assert unrooted_payload["edit_files"] == [str(tmp_path / "src/util.py")]
    assert unrooted_payload["test_file"] == str(tmp_path / "tests/test_add.py")

    path_keys = {"implementation", "edit_files", "test_file"}
    elapsed_key = "elapsed_seconds"
    assert {
        key: value
        for key, value in rooted_payload.items()
        if key not in path_keys | {elapsed_key}
    } == {
        key: value
        for key, value in unrooted_payload.items()
        if key not in path_keys | {elapsed_key}
    }

    retained_keys = {
        "cycle",
        "success",
        "already_satisfied",
        "bullets_learned",
        "elapsed_seconds",
        "task_type",
        "green_attempts",
        "retrieved_bullet_ids",
        "attributed",
        "test_id",
        "attempt_errors",
    }
    retained_keys.update(cycle_cost([]))
    assert retained_keys <= rooted_payload.keys()
    assert retained_keys <= unrooted_payload.keys()


def test_r15_audit_records_are_logged_in_order_and_audit_failures_do_not_break_cycle(
    tmp_path,
):
    from acezero.audit.schemas import AuditEventType

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    implementation = "def add(a, b):\n    return a + b\n"

    class Pod:
        def __init__(self):
            self.green_attempt = 0

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_attempt += 1
            if self.green_attempt == 1:
                return PhaseResult(
                    passed=False, output="AssertionError: expected 3 got 0"
                )
            spec.implementation_file.write_text(implementation)
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )

    class AuditClient:
        def __init__(self, raises=False):
            self.calls = []
            self.raises = raises

        def emit_simple(self, *, event_type, actor_id, payload, playbook_id):
            if self.raises:
                raise RuntimeError("audit unavailable")
            self.calls.append(
                {
                    "event_type": event_type,
                    "actor_id": actor_id,
                    "payload": payload,
                    "playbook_id": playbook_id,
                }
            )

    log = EventLog()
    audit = AuditClient()
    result = TDDCycleRunner(
        Pod(), event_log=log, audit_client=audit
    ).run(spec)

    assert result.success
    assert result.green_attempts == 2
    record_events = [
        event for event in log.events if event["kind"] == "record_written"
    ]
    assert len(record_events) == 3
    assert [event["data"] for event in record_events] == [
        {"store": "audit", "event_type": "test_generated"},
        {"store": "audit", "event_type": "implementation_generated"},
        {"store": "audit", "event_type": "cycle_completed"},
    ]
    assert all(
        event["scenario"] == "Adds"
        and event["cycle"] == 2
        and event["phase"] is None
        for event in record_events
    )

    red_end = next(
        index
        for index, event in enumerate(log.events)
        if event["kind"] == "phase_end" and event["phase"] == "RED"
    )
    test_generated = next(
        index
        for index, event in enumerate(log.events)
        if event["kind"] == "record_written"
        and event["data"]["event_type"] == "test_generated"
    )
    first_green_start = next(
        index
        for index, event in enumerate(log.events)
        if event["kind"] == "phase_start" and event["phase"] == "GREEN"
    )
    assert red_end < test_generated < first_green_start
    assert log.events[-1] is record_events[-1]
    assert record_events[-1]["data"]["event_type"] == "cycle_completed"

    direct_log = EventLog()
    direct_audit = AuditClient()
    direct_runner = TDDCycleRunner(
        Pod(), event_log=direct_log, audit_client=direct_audit
    )
    direct_runner._emit(AuditEventType.TEST_GENERATED, {})
    direct_records = [
        event for event in direct_log.events if event["kind"] == "record_written"
    ]
    assert len(direct_records) == 1
    assert direct_records[0]["scenario"] is None
    assert direct_records[0]["cycle"] is None

    failing_log = EventLog()
    failing_audit = AuditClient(raises=True)
    failing_result = TDDCycleRunner(
        Pod(), event_log=failing_log, audit_client=failing_audit
    ).run(spec)
    assert failing_result.success
    assert not any(event["kind"] == "record_written" for event in failing_log.events)
