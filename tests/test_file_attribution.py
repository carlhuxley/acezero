# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/file_attribution.feature: IMPLEMENTATION_GENERATED names the
files GREEN changed ("files") and the scenario it built ("test_id")."""

from pathlib import Path

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.audit.schemas import AuditEventType
from tests.test_tdd_cycle_runner import ControlledPod, _SpyAuditClient


class WritingPod(ControlledPod):
    """RED fails, so GREEN runs; GREEN writes the given files, then passes."""

    def __init__(self, writes: dict[Path, str]):
        super().__init__()
        self._writes = writes

    def run_green(self, spec, escalate=False):
        for path, text in self._writes.items():
            path.write_text(text)
        return PhaseResult(passed=True, output="1 passed", error=None)


def _spec(tmp_path, extra=(), **kwargs):
    return PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=kwargs.pop("cycle_number", 1),
        extra_target_files=[tmp_path / name for name in extra],
        **kwargs,
    )


def _events(spec, writes):
    audit = _SpyAuditClient()
    TDDCycleRunner(WritingPod(writes), audit_client=audit).run(spec)
    return audit.events


def _payload(events, event_type):
    (payload,) = [e["payload"] for e in events if e["event_type"] == event_type]
    return payload


def _generated(spec, writes):
    return _payload(_events(spec, writes), AuditEventType.IMPLEMENTATION_GENERATED)


def test_changed_files_are_recorded_in_target_order(tmp_path):
    add, util, new = tmp_path / "add.py", tmp_path / "util.py", tmp_path / "new.py"
    add.write_text("old\n")
    util.write_text("same\n")
    spec = _spec(tmp_path, extra=("util.py", "new.py"))

    payload = _generated(spec, {new: "created\n", add: "new\n"})

    assert payload["files"] == [str(add), str(new)]


def test_a_change_to_an_extra_target_only_names_that_file(tmp_path):
    add, util = tmp_path / "add.py", tmp_path / "util.py"
    add.write_text("same\n")
    util.write_text("old\n")

    payload = _generated(_spec(tmp_path, extra=("util.py",)), {util: "new\n"})

    assert payload["files"] == [str(util)]
    assert payload["file"] == str(add)


def test_green_that_writes_nothing_records_no_files(tmp_path):
    (tmp_path / "add.py").write_text("same\n")

    assert _generated(_spec(tmp_path), {})["files"] == []


def test_rewriting_an_unchanged_text_is_not_a_change(tmp_path):
    add = tmp_path / "add.py"
    add.write_text("same\n")

    assert _generated(_spec(tmp_path), {add: "same\n"})["files"] == []


def test_the_test_file_is_never_recorded(tmp_path):
    add, test = tmp_path / "add.py", tmp_path / "test_add.py"
    test.write_text("def test_x(): pass\n")
    spec = _spec(tmp_path, extra=("test_add.py",))

    payload = _generated(spec, {test: "def test_y(): pass\n", add: "new\n"})

    assert payload["files"] == [str(add)]


def test_the_event_names_its_scenario_as_cycle_completed_does(tmp_path):
    spec = _spec(tmp_path, scenario_name="Adds two numbers")

    events = _events(spec, {})

    generated = _payload(events, AuditEventType.IMPLEMENTATION_GENERATED)
    completed = _payload(events, AuditEventType.CYCLE_COMPLETED)
    assert generated["test_id"] == "test_add.py::Adds two numbers"
    assert generated["test_id"] == completed["test_id"]


def test_without_a_scenario_name_test_id_uses_the_requirement(tmp_path):
    payload = _generated(_spec(tmp_path), {})

    assert payload["test_id"] == "test_add.py::add two numbers"


def test_todays_payload_keys_are_kept_on_every_cycle(tmp_path):
    add = tmp_path / "add.py"

    payload = _generated(_spec(tmp_path, cycle_number=3), {add: "new\n"})

    assert payload == {
        "file": str(add),
        "cycle": 3,
        "files": [str(add)],
        "test_id": "test_add.py::add two numbers",
    }
