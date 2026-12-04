# `ace view` shows an archived simulation attempt without running it, and
# runs it on this machine only when asked to explicitly.
#
# Build:
#   ace tdd --feature features/attempt_replay_trust.feature
#     --impl acezero/agents/simulation_replay.py
#     --edit acezero/cli/main.py
#     --test tests/test_attempt_replay_trust.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-12-02 at an earlier commit):
# - SimulationPod archives every GREEN/REFACTOR controller to
#   <impl dir>/attempts/<stem>.py before the import filter and the sandbox
#   run, so attempts the gate rejected are archived too. It writes a
#   sibling <stem>.json (telemetry + invariants) only when the sandbox ran.
# - acezero/agents/simulation_replay.py: resolve_attempt(path, *,
#   scenario_override=None) -> AttemptRecord builds
#   AttemptRecord(controller_path=py_path,
#   controller=load_controller_from_file(py_path), scenario_name=...,
#   telemetry=..., invariants=..., reflection=...).
#   load_controller_from_file exec_module's the file in the calling process
#   and returns its compute_action. render_attempt_video(attempt, ...) calls
#   attempt.controller(...) once per physics step.
# - acezero/cli/main.py: cmd_view(args) calls resolve_attempt, prints the
#   telemetry summary and reflection, and when args.video calls
#   render_attempt_video(attempt, output_path, max_steps=args.max_steps,
#   frame_stride=args.speed). The "view" subparser has --video, --output,
#   --scenario, --max-steps, --speed.
#
# What goes wrong: plain `ace view <attempt>` runs the archived controller's
# top-level code on this machine, with the user's full rights, outside the
# sandbox, even for an attempt the security gate rejected. (Reproduced: a
# controller whose top level writes a file did so during `ace view`, which
# printed only its telemetry summary.)
#
# The video needs PyBullet's renderer on the host, so --video still runs the
# controller here, until rendering moves into the simulation pod. It now
# needs an explicit --trust-attempt. Whether an attempt passed the gate is
# not used: the import filter is a guide, not a barrier, so passing it
# doesn't make code safe to run.
#
# acezero/agents/simulation_replay.py:
#   [R1] AttemptRecord no longer has a controller field. Its fields are
#        controller_path, scenario_name, telemetry, invariants and
#        reflection (default None), in that order. controller is a
#        functools.cached_property returning
#        load_controller_from_file(self.controller_path): the file runs on
#        first access only, and later accesses return the same function.
#   [R2] resolve_attempt never runs the controller file. Everything else it
#        does (FileNotFoundError, .json loading, scenario check, reflection)
#        is unchanged. render_attempt_video is unchanged; it reaches the
#        controller through attempt.controller.
# acezero/cli/main.py:
#   [R3] The "view" subparser gains --trust-attempt (action="store_true",
#        default False), with help "Allow --video to run the archived
#        controller on this machine, outside the sandbox".
#   [R4] When args.video and not args.trust_attempt, cmd_view prints the
#        telemetry and reflection as before, then prints
#        "error: --video replays the archived controller on this machine,
#        outside the sandbox. It is model-written code. Pass --trust-attempt
#        to run it anyway." to stderr and returns 1 without calling
#        render_attempt_video. With args.trust_attempt it renders as today.
#        Without --video, nothing changes, and the controller is never run.
#
# In the scenarios:
# - "a booby-trapped attempt" is tmp_path / "attempts" /
#   "c_cycle1_green_attempt1.py" containing
#     import pathlib
#     pathlib.Path(__file__).with_name("RAN").write_text("ran")
#     def compute_action(observation):
#         return {"vx": 0.0, "vy": 0.0, "vz": 0.0}
#   with no .json sibling; "the marker" is tmp_path / "attempts" / "RAN".
# - "view args" is argparse.Namespace(attempt=<the attempt's path>,
#   video=False, output=None, scenario=None, max_steps=None, speed=1,
#   trust_attempt=False, verbose=False), with the scenario's overrides.
# - "the render double" replaces
#   acezero.agents.simulation_replay.render_attempt_video (monkeypatch.setattr
#   on that module) with a function (attempt, output_path, max_steps=None,
#   frame_stride=1) that appends (attempt.controller_path, output_path) to
#   a list renders and returns output_path. It never touches
#   attempt.controller.

Feature: Archived attempts are shown without being run
  As a person inspecting what a simulation build tried
  I want `ace view` to show an attempt without running its code on my machine
  So that viewing a rejected or hostile attempt can't run it outside the sandbox

  @rule-R1 @rule-R2
  Scenario: Resolving an attempt does not run it
    Given a booby-trapped attempt
    When attempt = resolve_attempt(<its path>)
    Then the marker does not exist
    And attempt.controller_path == <its path>
    And attempt.telemetry is None and attempt.invariants == []

  @rule-R1
  Scenario: The controller runs on first use, once
    Given a booby-trapped attempt and attempt = resolve_attempt(<its path>)
    When first = attempt.controller and the marker is deleted and second = attempt.controller
    Then first is second
    And first({"x": 1.0}) == {"vx": 0.0, "vy": 0.0, "vz": 0.0}
    And the marker does not exist

  @rule-R1
  Scenario: AttemptRecord's fields
    Then [f.name for f in dataclasses.fields(AttemptRecord)] == ["controller_path", "scenario_name", "telemetry", "invariants", "reflection"]

  @rule-R4
  Scenario: Plain ace view does not run the attempt
    Given a booby-trapped attempt
    When rc = cmd_view(view args)
    Then rc == 0
    And the marker does not exist
    And stdout contains "No telemetry recorded for this attempt"

  @rule-R3 @rule-R4
  Scenario: --video without --trust-attempt refuses and runs nothing
    Given a booby-trapped attempt and the render double
    When rc = cmd_view(view args with video=True)
    Then rc == 1
    And renders == []
    And the marker does not exist
    And stderr contains "error: --video replays the archived controller on this machine, outside the sandbox. It is model-written code. Pass --trust-attempt to run it anyway."
    And stdout contains "No telemetry recorded for this attempt"

  @rule-R4
  Scenario: --video with --trust-attempt renders
    Given a booby-trapped attempt and the render double
    When rc = cmd_view(view args with video=True and trust_attempt=True)
    Then rc == 0
    And renders == [(<its path>.resolve(), <its path>.resolve().with_suffix(".mp4"))]

  @rule-R3
  Scenario: The view command accepts --trust-attempt
    When args = _build_parser().parse_args(["view", "a.py", "--video", "--trust-attempt"])
    Then args.trust_attempt is True and args.video is True
    And _build_parser().parse_args(["view", "a.py"]).trust_attempt is False
