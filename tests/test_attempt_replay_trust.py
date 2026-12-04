# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_resolving_booby_trapped_attempt_does_not_execute_controller(tmp_path):
    from acezero.agents.simulation_replay import resolve_attempt

    attempts_dir = tmp_path / "attempts"
    attempts_dir.mkdir(parents=True)
    attempt_path = attempts_dir / "c_cycle1_green_attempt1.py"
    attempt_path.write_text(
        "import pathlib\n"
        "pathlib.Path(__file__).with_name(\"RAN\").write_text(\"ran\")\n"
        "def compute_action(observation):\n"
        "    return {\"vx\": 0.0, \"vy\": 0.0, \"vz\": 0.0}\n"
    )

    attempt = resolve_attempt(attempt_path)

    assert not (attempts_dir / "RAN").exists()
    assert attempt.controller_path == attempt_path
    assert attempt.telemetry is None
    assert attempt.invariants == []


def test_attempt_controller_is_cached_across_accesses_after_marker_deletion(tmp_path):
    from acezero.agents.simulation_replay import resolve_attempt

    attempts_dir = tmp_path / "attempts"
    attempts_dir.mkdir()
    attempt_path = attempts_dir / "c_cycle1_green_attempt1.py"
    attempt_path.write_text(
        "import pathlib\n"
        "pathlib.Path(__file__).with_name(\"RAN\").write_text(\"ran\")\n"
        "def compute_action(observation):\n"
        "    return {\"vx\": 0.0, \"vy\": 0.0, \"vz\": 0.0}\n"
    )
    marker = attempts_dir / "RAN"
    attempt = resolve_attempt(attempt_path)

    first = attempt.controller
    marker.unlink()
    second = attempt.controller

    assert first is second
    assert first({"x": 1.0}) == {"vx": 0.0, "vy": 0.0, "vz": 0.0}
    assert not marker.exists()


def test_attempt_record_fields_match_replay_contract():
    import dataclasses

    from acezero.agents.simulation_replay import AttemptRecord

    assert [f.name for f in dataclasses.fields(AttemptRecord)] == [
        "controller_path", "scenario_name", "telemetry", "invariants", "reflection"
    ]


def test_plain_view_does_not_execute_archived_controller_without_telemetry(tmp_path, capsys):
    import argparse

    from acezero.cli.main import cmd_view

    attempts_dir = tmp_path / "attempts"
    attempts_dir.mkdir()
    attempt_path = attempts_dir / "c_cycle1_green_attempt1.py"
    attempt_path.write_text(
        "import pathlib\n"
        "pathlib.Path(__file__).with_name(\"RAN\").write_text(\"ran\")\n"
        "def compute_action(observation):\n"
        "    return {\"vx\": 0.0, \"vy\": 0.0, \"vz\": 0.0}\n"
    )

    args = argparse.Namespace(
        attempt=attempt_path,
        video=False,
        output=None,
        scenario=None,
        max_steps=None,
        speed=1,
        trust_attempt=False,
        verbose=False,
    )
    rc = cmd_view(args)

    assert rc == 0
    assert not (attempts_dir / "RAN").exists()
    assert "No telemetry recorded for this attempt" in capsys.readouterr().out


def test_video_without_trust_refuses_booby_trapped_attempt_and_skips_render(tmp_path, monkeypatch, capsys):
    import argparse

    import acezero.agents.simulation_replay as replay
    from acezero.cli.main import cmd_view

    attempts_dir = tmp_path / "attempts"
    attempts_dir.mkdir(parents=True)
    attempt_path = attempts_dir / "c_cycle1_green_attempt1.py"
    attempt_path.write_text(
        "import pathlib\n"
        "pathlib.Path(__file__).with_name(\"RAN\").write_text(\"ran\")\n"
        "def compute_action(observation):\n"
        "    return {\"vx\": 0.0, \"vy\": 0.0, \"vz\": 0.0}\n"
    )
    marker = attempts_dir / "RAN"
    renders = []

    def render_double(attempt, output_path, max_steps=None, frame_stride=1):
        renders.append((attempt.controller_path, output_path))
        return output_path

    monkeypatch.setattr(replay, "render_attempt_video", render_double)
    args = argparse.Namespace(
        attempt=attempt_path,
        video=True,
        output=None,
        scenario=None,
        max_steps=None,
        speed=1,
        trust_attempt=False,
        verbose=False,
    )

    rc = cmd_view(args)
    captured = capsys.readouterr()

    assert rc == 1
    assert renders == []
    assert not marker.exists()
    assert (
        "error: --video replays the archived controller on this machine, outside the sandbox. "
        "It is model-written code. Pass --trust-attempt to run it anyway."
    ) in captured.err
    assert "No telemetry recorded for this attempt" in captured.out


def test_trusted_video_view_renders_attempt_to_default_mp4_path(tmp_path, monkeypatch):
    import argparse

    import acezero.agents.simulation_replay as replay
    from acezero.cli.main import cmd_view

    attempts_dir = tmp_path / "attempts"
    attempts_dir.mkdir(parents=True)
    attempt_path = attempts_dir / "c_cycle1_green_attempt1.py"
    attempt_path.write_text(
        "import pathlib\n"
        "pathlib.Path(__file__).with_name(\"RAN\").write_text(\"ran\")\n"
        "def compute_action(observation):\n"
        "    return {\"vx\": 0.0, \"vy\": 0.0, \"vz\": 0.0}\n"
    )
    renders = []

    def render_double(attempt, output_path, max_steps=None, frame_stride=1):
        renders.append((attempt.controller_path, output_path))
        return output_path

    monkeypatch.setattr(replay, "render_attempt_video", render_double)
    args = argparse.Namespace(
        attempt=attempt_path,
        video=True,
        output=None,
        scenario=None,
        max_steps=None,
        speed=1,
        trust_attempt=True,
        verbose=False,
    )

    rc = cmd_view(args)

    assert rc == 0
    assert len(renders) == 1
    assert renders[0] == (
        attempt_path.resolve(),
        attempt_path.resolve().with_suffix(".mp4"),
    )


def test_view_parser_trust_attempt_flag_defaults_to_false():
    from acezero.cli.main import _build_parser

    trusted_args = _build_parser().parse_args(
        ["view", "a.py", "--video", "--trust-attempt"]
    )
    plain_args = _build_parser().parse_args(["view", "a.py"])

    assert trusted_args.trust_attempt is True
    assert trusted_args.video is True
    assert plain_args.trust_attempt is False
