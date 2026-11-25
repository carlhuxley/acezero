# Issue #128 pass 2d: in-process listeners on the dashboard broadcaster,
# so the build event log can carry the sandbox's live output lines.
#   ace tdd --feature features/broadcaster_listeners.feature
#     --impl acezero/ui/broadcaster.py
#     --test tests/test_broadcaster_listeners.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-11-19 at an earlier commit): acezero/ui/broadcaster.py's
# broadcast_event(event, project_root=None) returns at once unless
# settings.enable_event_broadcasting is on and .ace/events.sock exists (an
# `ace dashboard` is listening); then it sends json.dumps(asdict(event))
# as one datagram. PodmanRunner's _run_streaming broadcasts an
# ExecutionStreamEvent(phase=current_phase(), status="chunk",
# stdout_chunk=line) for every line pytest and bandit print, on the thread
# that runs the phase, so without a dashboard those lines go nowhere.
#
#   [R1] Two new public functions:
#          def add_listener(listener: Callable[[object], None]) -> None
#          def remove_listener(listener: Callable[[object], None]) -> None
#        Listeners are process-wide, kept in the order added. Adding a
#        listener already present (the same object, compared with "is")
#        does nothing; removing one not present does nothing.
#   [R2] broadcast_event first calls every listener with the event object
#        itself, in the order added, on the calling thread, before the
#        settings check and the socket check: listeners get events with no
#        dashboard and with enable_event_broadcasting off. It iterates
#        over a copy, so a listener that adds or removes listeners does
#        not change this call. A listener that raises is logged with
#        logger.debug(..., exc_info=True) and the rest still run;
#        broadcast_event still never raises.
#   [R3] Unchanged: what is sent to the socket, and when, is as today.
#        With no listeners, broadcast_event behaves exactly as today.
#
# Not in scope: turning events into build events (the cycle runner does,
# features/cycle_events.feature, pass 2d); the dashboard.
#
# Testing strategy: tests/test_broadcaster_listeners.py calls
# broadcast_event with acezero.ui.events.ExecutionStreamEvent(phase="GREEN",
# status="chunk", stdout_chunk="test_a.py::test_a PASSED") and
# project_root=tmp_path (no .ace/events.sock there unless a scenario binds
# one with socket.AF_UNIX, SOCK_DGRAM). Every test removes the listeners
# it added in a finally block, so tests do not leak listeners.

Feature: The broadcaster hands every event to in-process listeners
  As a user watching a build
  I want the sandbox's output lines to reach the build event log
  So that I can watch pytest and bandit run live without the dashboard

  @rule-R1 @rule-R2
  Scenario: Listeners get every event without a dashboard
    Given listeners a and b that append ("a", event) and ("b", event) to one list, added in that order, and a added a second time
    When broadcast_event(event, project_root=tmp_path) is called with no .ace/events.sock under tmp_path
    Then the list is [("a", event), ("b", event)] and both entries hold the same event object
    When remove_listener(a) is called, remove_listener(a) is called again, and broadcast_event(event, project_root=tmp_path) is called
    Then only ("b", event) is added

  @rule-R2
  Scenario: Listeners run even when broadcasting is off, and a raising listener is contained
    Given acezero.config.settings.settings.enable_event_broadcasting set to False with monkeypatch
    And listeners: first raises RuntimeError("bad listener"), second appends the event
    When broadcast_event(event, project_root=tmp_path) is called
    Then it returns None without raising and the second listener got the event
    And a listener that calls remove_listener on itself and on the second listener during the call still lets the second run in that call, but neither runs in the next call

  @rule-R2
  Scenario: Listeners run on the calling thread
    Given a listener that appends threading.get_ident()
    When broadcast_event is called from a threading.Thread that is started and joined
    Then the recorded ident is that thread's ident, not the main thread's

  @rule-R3
  Scenario: The dashboard socket still gets the event
    Given a socket.socket(AF_UNIX, SOCK_DGRAM) bound at tmp_path / ".ace/events.sock" with a 1 second timeout, enable_event_broadcasting set to True with monkeypatch, and one listener added
    When broadcast_event(event, project_root=tmp_path) is called
    Then the socket receives json.dumps(dataclasses.asdict(event)).encode("utf-8") and the listener got the event
