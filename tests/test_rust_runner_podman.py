# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""RustRunner in the real Rust image (features/rust_runner.feature,
"Checked by hand, not built"). Skipped unless podman is on PATH and
localhost/ace-rust-harness:latest exists (`ace setup --rust`)."""

import shutil
import subprocess

import pytest

from acezero.agents.rust_runner import RUST_IMAGE, RustRunner

_WIDGET = "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
_WIDGET_TEST = "use pulse::add;\n#[test]\nfn adds() { assert_eq!(add(2, 3), 5); }\n"
_EMPTY_TEST = "#[test]\nfn t() {}\n"


def _image_available() -> bool:
    if shutil.which("podman") is None:
        return False
    return subprocess.run(
        ["podman", "image", "exists", RUST_IMAGE], capture_output=True
    ).returncode == 0


pytestmark = pytest.mark.skipif(
    not _image_available(), reason=f"podman or {RUST_IMAGE} not available"
)


@pytest.fixture(scope="module")
def runner():
    runner = RustRunner(container_name="rust_runner_test_session")
    runner.start()
    yield runner
    runner.stop()


def test_clean_crate_passes_and_is_formatted(runner):
    result = runner.send_pulse({"widget.rs": _WIDGET, "widget_test.rs": _WIDGET_TEST})
    assert result.exit_code == 0, result.stdout + result.stderr
    assert result.bandit_high == 0
    assert result.formatted_files["widget.rs"] == (
        "pub fn add(a: i32, b: i32) -> i32 {\n    a + b\n}\n"
    )


def test_failing_assertion_fails_the_pulse(runner):
    failing = "use pulse::add;\n#[test]\nfn adds() { assert_eq!(add(2, 2), 5); }\n"
    result = runner.send_pulse({"widget.rs": _WIDGET, "widget_test.rs": failing})
    assert result.exit_code == 1
    assert "FAILED" in result.stdout


def test_unsafe_code_fails_the_security_gate(runner):
    result = runner.send_pulse({
        "widget.rs": "pub fn d(p: *const i32) -> i32 { unsafe { *p } }\n",
        "widget_test.rs": _EMPTY_TEST,
    })
    assert result.exit_code == 1
    assert result.bandit_high >= 1
    assert result.bandit_clean is False


def test_clippy_lint_fails_the_pulse(runner):
    result = runner.send_pulse({
        "widget.rs": "pub fn n(v: &Vec<i32>) -> usize { v.len() }\n",
        "widget_test.rs": _EMPTY_TEST,
    })
    assert result.exit_code == 1
    assert "clippy::ptr_arg" in result.stdout
    assert result.bandit_clean is True


def test_allow_attribute_cannot_silence_clippy(runner):
    result = runner.send_pulse({
        "widget.rs": "#[allow(clippy::ptr_arg)]\npub fn n(v: &Vec<i32>) -> usize { v.len() }\n",
        "widget_test.rs": _EMPTY_TEST,
    })
    assert result.exit_code == 1
    assert "lint suppression not allowed" in result.stdout
    assert "clippy failed (lint)" not in result.stdout  # clippy itself was silenced


def test_allow_unsafe_code_cannot_lift_the_forbid(runner):
    result = runner.send_pulse({
        "widget.rs": (
            "#[allow(unsafe_code)]\n"
            "pub unsafe fn d(p: *const i32) -> i32 { unsafe { *p } }\n"
        ),
        "widget_test.rs": _EMPTY_TEST,
    })
    assert result.exit_code == 1
    assert result.bandit_high >= 1
