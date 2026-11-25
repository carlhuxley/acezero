# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for src/utils/build_paths.py (features/build_paths.feature).

Pure functions only: ACE's sandbox runs this whole file every GREEN and
cannot import src.cli.factory, so the CLI tests (`ace tdd --test`) live in
tests/test_build_paths_wiring.py.
"""

from pathlib import Path

import pytest

from acezero.utils.build_paths import impl_refusal, namesakes, test_file_for

TESTS = Path("tests")
FEATURE = Path("features/api_idempotency.feature")


class RecordingExists:
    """exists fake: the paths in present exist; every call is recorded."""

    def __init__(self, *present):
        self.present = {Path(p) for p in present}
        self.calls = []

    def __call__(self, path):
        self.calls.append(path)
        return path in self.present


@pytest.mark.parametrize(
    ("impl", "present", "test_file", "result"),
    [
        ("src/idempotency.py", [], "tests/test_x.py", "tests/test_x.py"),
        ("src/idempotency.py", [], None, "tests/test_idempotency.py"),
        ("src/idempotency.py", ["tests/test_api_idempotency.py"], None, "tests/test_api_idempotency.py"),
        ("src/idempotency.py", ["tests/test_idempotency.py"], None, "tests/test_api_idempotency.py"),
        (
            "src/idempotency.py",
            ["tests/test_idempotency.py", "tests/test_api_idempotency.py"],
            None,
            "tests/test_api_idempotency.py",
        ),
        (None, [], None, "tests/test_api_idempotency.py"),
        ("src/api_idempotency.py", [], None, "tests/test_api_idempotency.py"),
    ],
)
def test_the_first_rule_that_applies_chooses_the_test_file(impl, present, test_file, result):
    chosen = test_file_for(
        TESTS,
        FEATURE,
        Path(impl) if impl else None,
        test_file=Path(test_file) if test_file else None,
        exists=RecordingExists(*present),
    )

    assert chosen == Path(result)


def test_an_explicit_test_file_never_looks_at_the_disk():
    exists = RecordingExists()

    chosen = test_file_for(
        TESTS, Path("features/w.feature"), Path("src/m.py"),
        test_file=Path("tests/test_y.py"), exists=exists,
    )

    assert chosen == Path("tests/test_y.py")
    assert exists.calls == []


def test_each_candidate_is_checked_at_most_once():
    exists = RecordingExists()

    test_file_for(TESTS, FEATURE, Path("src/idempotency.py"), exists=exists)

    assert exists.calls == [Path("tests/test_api_idempotency.py"), Path("tests/test_idempotency.py")]


# Hand-written: equal stems name one candidate, so it is checked once.
def test_equal_stems_check_their_one_candidate_once():
    exists = RecordingExists()

    test_file_for(TESTS, FEATURE, Path("src/api_idempotency.py"), exists=exists)

    assert exists.calls == [Path("tests/test_api_idempotency.py")]


def test_exists_defaults_to_the_real_file_system(tmp_path):
    (tmp_path / "test_w.py").write_text("")

    assert test_file_for(tmp_path, Path("features/w.feature"), Path("src/m.py")) == tmp_path / "test_w.py"
    assert test_file_for(tmp_path, Path("features/v.feature"), Path("src/m.py")) == tmp_path / "test_m.py"


def test_test_file_for_is_not_collected_as_a_test():
    assert test_file_for.__test__ is False


def test_existing_feature_file_is_preserved_without_an_implementation():
    feature_test = Path("tests/test_widget.py")
    exists = RecordingExists(feature_test)

    chosen = test_file_for(
        TESTS,
        Path("features/widget.feature"),
        exists=exists,
    )

    assert chosen == feature_test
    assert exists.calls == [feature_test]


def test_namesakes_finds_matching_module_elsewhere():
    assert namesakes(
        Path("src/learn/curation_directive.py"),
        [Path("src/utils/curation_directive.py"), Path("src/learn/other.py")],
    ) == [Path("src/utils/curation_directive.py")]


def test_namesakes_excludes_the_implementation_itself():
    assert namesakes(
        Path("src/learn/curation_directive.py"),
        [Path("src/learn/curation_directive.py"), Path("src/learn/other.py")],
    ) == []


def test_namesakes_returns_empty_for_no_module_files():
    assert namesakes(Path("src/learn/curation_directive.py"), []) == []


def test_namesakes_sorts_multiple_matches_by_path():
    assert namesakes(
        Path("src/x.py"),
        [Path("src/b/x.py"), Path("src/a/x.py"), Path("src/a/y.py")],
    ) == [Path("src/a/x.py"), Path("src/b/x.py")]


def test_impl_refusal_names_a_module_at_another_source_path():
    result = impl_refusal(
        Path("/p/src/learn/curation_directive.py"),
        [
            Path("/p/src/utils/curation_directive.py"),
            Path("/p/src/learn/other.py"),
        ],
        Path("/p"),
    )

    assert result == (
        "error: --impl src/learn/curation_directive.py does not exist, "
        "but a module of that name does: src/utils/curation_directive.py; "
        "pass that path, or add --new-module to create it anyway"
    )


def test_impl_refusal_lists_multiple_namesakes_in_sorted_order():
    result = impl_refusal(
        Path("/p/src/x.py"),
        [Path("/p/src/b/x.py"), Path("/p/src/a/x.py")],
        Path("/p"),
    )

    assert result == (
        "error: --impl src/x.py does not exist, but a module of that name does: "
        "src/a/x.py, src/b/x.py; pass that path, or add --new-module to create it anyway"
    )


def test_impl_refusal_keeps_external_impl_path_absolute():
    result = impl_refusal(
        Path("/elsewhere/x.py"),
        [Path("/p/src/x.py")],
        Path("/p"),
    )

    assert result == (
        "error: --impl /elsewhere/x.py does not exist, but a module of that name does: "
        "src/x.py; pass that path, or add --new-module to create it anyway"
    )


def test_impl_refusal_returns_none_when_modules_have_no_matching_name():
    assert impl_refusal(
        Path("/p/src/learn/curation_directive.py"),
        [Path("/p/src/utils/other.py")],
        Path("/p"),
    ) is None


def test_impl_refusal_returns_none_when_module_file_list_is_empty():
    assert impl_refusal(
        Path("/p/src/learn/curation_directive.py"),
        [],
        Path("/p"),
    ) is None


# --- Hand-written: cases outside the spec's examples ---


def test_a_namesake_shares_the_file_name_not_just_the_stem():
    assert namesakes(Path("src/x.py"), [Path("src/a/x.txt"), Path("src/b/x.py")]) == [Path("src/b/x.py")]


def test_a_namesake_outside_the_project_is_shown_as_its_own_path():
    assert impl_refusal(Path("/p/src/x.py"), [Path("/elsewhere/x.py")], Path("/p")) == (
        "error: --impl src/x.py does not exist, but a module of that name does: "
        "/elsewhere/x.py; pass that path, or add --new-module to create it anyway"
    )


def test_impl_refusal_never_reads_the_disk(tmp_path):
    # impl_file exists here; the caller, not impl_refusal, skips existing files.
    (tmp_path / "src").mkdir()
    impl = tmp_path / "src" / "x.py"
    impl.write_text("")

    assert impl_refusal(impl, [tmp_path / "lib" / "x.py"], tmp_path) is not None


def test_built_state_tracer_reuses_its_module_named_test_file():
    exists = RecordingExists(Path("tests/test_state_checkpoints.py"))

    chosen = test_file_for(
        Path("tests"),
        Path("features/state_tracer.feature"),
        Path("src/utils/state_checkpoints.py"),
        built_before=True,
        exists=exists,
    )

    assert chosen == Path("tests/test_state_checkpoints.py")
    assert exists.calls == [Path("tests/test_state_tracer.py")]


def test_unbuilt_state_tracer_checks_both_candidates_and_uses_feature_named_file():
    exists = RecordingExists(Path("tests/test_state_checkpoints.py"))

    chosen = test_file_for(
        Path("tests"),
        Path("features/state_tracer.feature"),
        Path("src/utils/state_checkpoints.py"),
        built_before=False,
        exists=exists,
    )

    assert chosen == Path("tests/test_state_tracer.py")
    assert exists.calls == [
        Path("tests/test_state_tracer.py"),
        Path("tests/test_state_checkpoints.py"),
    ]


def test_built_state_tracer_prefers_existing_feature_file_when_both_candidates_exist():
    exists = RecordingExists(
        Path("tests/test_state_tracer.py"),
        Path("tests/test_state_checkpoints.py"),
    )

    chosen = test_file_for(
        Path("tests"),
        Path("features/state_tracer.feature"),
        Path("src/utils/state_checkpoints.py"),
        built_before=True,
        exists=exists,
    )

    assert chosen == Path("tests/test_state_tracer.py")
    assert exists.calls == [Path("tests/test_state_tracer.py")]


def test_built_state_tracer_uses_module_test_path_when_no_files_exist():
    exists = RecordingExists()

    chosen = test_file_for(
        test_dir=Path("tests"),
        feature_path=Path("features/state_tracer.feature"),
        impl_file=Path("src/utils/state_checkpoints.py"),
        built_before=True,
        exists=exists,
    )

    assert chosen == Path("tests/test_state_checkpoints.py")
    assert exists.calls == [Path("tests/test_state_tracer.py")]


def test_built_state_tracer_without_impl_uses_feature_named_path():
    exists = RecordingExists(Path("tests/test_state_checkpoints.py"))

    chosen = test_file_for(
        test_dir=Path("tests"),
        feature_path=Path("features/state_tracer.feature"),
        impl_file=None,
        built_before=True,
        exists=exists,
    )

    assert chosen == Path("tests/test_state_tracer.py")
    assert exists.calls == [Path("tests/test_state_tracer.py")]


def test_state_tracer_defaults_built_before_to_false():
    exists = RecordingExists(Path("tests/test_state_checkpoints.py"))

    chosen = test_file_for(
        test_dir=Path("tests"),
        feature_path=Path("features/state_tracer.feature"),
        impl_file=Path("src/utils/state_checkpoints.py"),
        exists=exists,
    )

    assert chosen == Path("tests/test_state_tracer.py")
    assert exists.calls == [
        Path("tests/test_state_tracer.py"),
        Path("tests/test_state_checkpoints.py"),
    ]
