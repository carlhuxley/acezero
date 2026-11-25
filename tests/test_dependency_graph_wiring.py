# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""dependency_graph glue (features/dependency_graph.feature, "Hand-written
after the build"): collaborator_context adds the target's callers, from a
live scan, after what it rendered before and within the same budget."""

from pathlib import Path
from unittest.mock import MagicMock

import acezero.cli.factory as factory
from acezero.cli.factory import TDDRunHandle

HEADING = "Modules that import src/svc.py (their uses must keep working):"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _handle(root: Path, *, package_layout: bool) -> TDDRunHandle:
    return TDDRunHandle(
        runner=MagicMock(), orchestrator=MagicMock(), test_dir=root / "tests",
        src_dir=root / "src", project_root=root, package_layout=package_layout,
    )


def test_a_package_layout_target_shows_its_callers(tmp_path):
    _write(tmp_path, "src/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", "def charge(amount: int) -> int:\n    return amount\n")
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n: int) -> int:\n    return charge(n)\n")
    _write(tmp_path, "src/other.py", "def unrelated() -> None:\n    pass\n")

    ctx = _handle(tmp_path, package_layout=True).collaborator_context("", svc)

    assert HEADING in ctx
    callers = ctx.split(HEADING, 1)[1]
    assert "src.api" in callers and "def pay(n: int) -> int" in callers
    assert "unrelated" not in ctx


def test_a_flat_layout_target_shows_its_callers(tmp_path):
    # A flat-layout project's style: `from svc import charge`, run with PYTHONPATH=src.
    svc = _write(tmp_path, "src/svc.py", "def charge(amount: int) -> int:\n    return amount\n")
    _write(tmp_path, "src/api.py", "from svc import charge\n\n\ndef pay(n: int) -> int:\n    return charge(n)\n")

    ctx = _handle(tmp_path, package_layout=False).collaborator_context("", svc)

    assert HEADING in ctx and "def pay(n: int) -> int" in ctx.split(HEADING, 1)[1]


def test_a_caller_already_shown_as_a_collaborator_is_not_repeated(tmp_path):
    # svc imports api and api imports svc: api is already in the first block.
    _write(tmp_path, "src/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", "from src.api import pay\n\n\ndef charge(amount: int) -> int:\n    return amount\n")
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n: int) -> int:\n    return charge(n)\n")

    ctx = _handle(tmp_path, package_layout=True).collaborator_context("", svc)

    assert HEADING not in ctx
    assert ctx.count("def pay(n: int) -> int") == 1


def test_callers_are_dropped_first_when_the_budget_is_full(tmp_path, monkeypatch):
    _write(tmp_path, "src/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", "def charge(amount: int) -> int:\n    return amount\n")
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n: int) -> int:\n    return charge(n)\n")
    monkeypatch.setattr(factory, "_COLLABORATOR_CONTEXT_BUDGET", 10)

    ctx = _handle(tmp_path, package_layout=True).collaborator_context("", svc)

    assert "def charge(amount: int) -> int" in ctx
    assert HEADING not in ctx


def test_a_target_nothing_imports_renders_as_before(tmp_path):
    _write(tmp_path, "src/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", "def charge(amount: int) -> int:\n    return amount\n")

    ctx = _handle(tmp_path, package_layout=True).collaborator_context("", svc)

    assert ctx.startswith("Real API of the project modules this build touches")
    assert "Modules that import" not in ctx


def test_a_target_not_written_yet_has_no_callers_to_show(tmp_path):
    # An import of a file that does not exist resolves to nothing, so the
    # scan has no edge to it (the spec: an unwritten target gives itself).
    _write(tmp_path, "src/__init__.py", "")
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n: int) -> int:\n    return charge(n)\n")

    ctx = _handle(tmp_path, package_layout=True).collaborator_context("", tmp_path / "src" / "svc.py")

    assert ctx is None or HEADING not in ctx
