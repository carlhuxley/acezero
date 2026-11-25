# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_listener_registration_is_identity_deduplicated_and_removal_is_idempotent(tmp_path):
    from acezero.ui import broadcaster
    from acezero.ui.events import ExecutionStreamEvent

    event = ExecutionStreamEvent(
        phase="GREEN",
        status="chunk",
        stdout_chunk="test_a.py::test_a PASSED",
    )
    calls = []

    def a(received_event):
        calls.append(("a", received_event))

    def b(received_event):
        calls.append(("b", received_event))

    try:
        broadcaster.add_listener(a)
        broadcaster.add_listener(b)
        broadcaster.add_listener(a)

        broadcaster.broadcast_event(event, project_root=tmp_path)

        assert calls == [("a", event), ("b", event)]
        assert calls[0][1] is event and calls[1][1] is event

        broadcaster.remove_listener(a)
        broadcaster.remove_listener(a)
        broadcaster.broadcast_event(event, project_root=tmp_path)

        assert calls == [("a", event), ("b", event), ("b", event)]
        assert all(received_event is event for _, received_event in calls)
    finally:
        remove_listener = getattr(broadcaster, "remove_listener", None)
        if remove_listener is not None:
            remove_listener(a)
            remove_listener(b)


def test_disabled_broadcast_contains_errors_and_defers_listener_removal(tmp_path, monkeypatch):
    from acezero.config.settings import settings
    from acezero.ui import broadcaster
    from acezero.ui.events import ExecutionStreamEvent

    monkeypatch.setattr(settings, "enable_event_broadcasting", False)
    event = ExecutionStreamEvent(
        phase="GREEN",
        status="chunk",
        stdout_chunk="test_a.py::test_a PASSED",
    )
    raising_calls = []
    removing_calls = []
    second_calls = []

    def raising_listener(received_event):
        raising_calls.append(received_event)
        raise RuntimeError("bad listener")

    def second_listener(received_event):
        second_calls.append(received_event)

    def removing_listener(received_event):
        removing_calls.append(received_event)
        broadcaster.remove_listener(removing_listener)
        broadcaster.remove_listener(second_listener)

    try:
        broadcaster.add_listener(raising_listener)
        broadcaster.add_listener(removing_listener)
        broadcaster.add_listener(second_listener)

        assert broadcaster.broadcast_event(event, project_root=tmp_path) is None
        assert raising_calls == [event]
        assert removing_calls == [event]
        assert second_calls == [event]

        assert broadcaster.broadcast_event(event, project_root=tmp_path) is None
        assert len(raising_calls) == 2
        assert removing_calls == [event]
        assert second_calls == [event]
    finally:
        broadcaster.remove_listener(raising_listener)
        broadcaster.remove_listener(removing_listener)
        broadcaster.remove_listener(second_listener)


def test_listener_runs_on_the_broadcasting_worker_thread(tmp_path):
    import threading

    from acezero.ui import broadcaster
    from acezero.ui.events import ExecutionStreamEvent

    recorded_idents = []
    main_ident = threading.get_ident()

    def listener(event):
        recorded_idents.append(threading.get_ident())

    event = ExecutionStreamEvent(
        phase="GREEN",
        status="chunk",
        stdout_chunk="test_a.py::test_a PASSED",
    )

    try:
        broadcaster.add_listener(listener)
        worker = threading.Thread(
            target=broadcaster.broadcast_event,
            args=(event,),
            kwargs={"project_root": tmp_path},
        )
        worker.start()
        worker.join()

        assert recorded_idents == [worker.ident]
        assert recorded_idents[0] != main_ident
    finally:
        broadcaster.remove_listener(listener)


def test_dashboard_socket_broadcast_preserves_event_and_notifies_listener(tmp_path, monkeypatch):
    import dataclasses
    import json

    from acezero.config.settings import settings
    from acezero.ui import broadcaster
    from acezero.ui.events import ExecutionStreamEvent

    socket_path = tmp_path / ".ace" / "events.sock"
    socket_path.parent.mkdir(parents=True, exist_ok=True)
    receiver = broadcaster.socket.socket(
        broadcaster.socket.AF_UNIX, broadcaster.socket.SOCK_DGRAM
    )
    receiver.bind(str(socket_path))
    receiver.settimeout(1.0)
    monkeypatch.setattr(settings, "enable_event_broadcasting", True)

    event = ExecutionStreamEvent(
        phase="GREEN",
        status="chunk",
        stdout_chunk="test_a.py::test_a PASSED",
    )
    received_events = []

    def listener(received_event):
        received_events.append(received_event)

    try:
        broadcaster.add_listener(listener)
        broadcaster.broadcast_event(event, project_root=tmp_path)

        assert receiver.recv(65536) == json.dumps(dataclasses.asdict(event)).encode(
            "utf-8"
        )
        assert received_events == [event]
        assert received_events[0] is event
    finally:
        broadcaster.remove_listener(listener)
        receiver.close()
