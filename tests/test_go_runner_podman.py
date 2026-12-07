# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""GoRunner in the real Go image: suppression comments do not silence the
gates (features/go_runner.feature). Skipped unless podman is on PATH and
localhost/ace-go-harness:latest exists."""

import shutil
import subprocess

import pytest

from acezero.agents.go_runner import GoRunner

_GO_IMAGE = "localhost/ace-go-harness:latest"

_TEST = (
    "package pulse\n\n"
    'import "testing"\n\n'
    "func TestAdd(t *testing.T) {\n"
    "\tif Add(1, 2) != 3 {\n"
    '\t\tt.Fatal("bad")\n'
    "\t}\n"
    "}\n"
)

_CLEAN = (
    "// Package pulse adds.\n"
    "package pulse\n\n"
    "// Add adds.\n"
    "func Add(a, b int) int { return a + b }\n"
)

_NOSEC_TLS = (
    "// Package pulse adds.\n"
    "package pulse\n\n"
    'import "crypto/tls"\n\n'
    "// Add adds.\n"
    "func Add(a, b int) int { return a + b }\n\n"
    "// Config returns a TLS config.\n"
    "func Config() *tls.Config {\n"
    "\treturn &tls.Config{InsecureSkipVerify: true} // #nosec G402\n"
    "}\n"
)

_REVIVE_DISABLED = (
    "// Package pulse adds.\n"
    "package pulse\n\n"
    "//revive:disable:exported\n"
    "func Add(a, b int) int { return a + b }\n"
)


def _image_available() -> bool:
    if shutil.which("podman") is None:
        return False
    return subprocess.run(
        ["podman", "image", "exists", _GO_IMAGE], capture_output=True
    ).returncode == 0


pytestmark = pytest.mark.skipif(
    not _image_available(), reason=f"podman or {_GO_IMAGE} not available"
)


@pytest.fixture(scope="module")
def runner():
    runner = GoRunner(container_name="go_runner_test_session")
    runner.start()
    yield runner
    runner.stop()


def test_clean_package_passes(runner):
    result = runner.send_pulse({"add.go": _CLEAN, "add_test.go": _TEST})
    assert result.exit_code == 0, result.stdout + result.stderr
    assert result.bandit_clean is True


def test_nosec_does_not_hide_a_high_gosec_finding(runner):
    result = runner.send_pulse({"add.go": _NOSEC_TLS, "add_test.go": _TEST})
    assert result.bandit_high >= 1
    assert result.bandit_clean is False
    assert "G402" in result.bandit_output


def test_revive_directive_fails_the_pulse(runner):
    result = runner.send_pulse({"add.go": _REVIVE_DISABLED, "add_test.go": _TEST})
    assert result.exit_code == 1
    assert "lint suppression not allowed (revive directives):" in result.stdout
    assert "add.go:4: //revive:disable:exported" in result.stdout
