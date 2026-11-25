# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#83: `ace tdd` hands RED the real shapes of the project modules it touches."""
from pathlib import Path
from unittest.mock import MagicMock

from acezero.cli.factory import TDDRunHandle

SCHEMAS = "from pydantic import BaseModel\n\nclass DeltaBullet(BaseModel):\n    content: str\n    section: str\n"
TARGET = (
    "import json\n"
    "from acezero.storage.schemas import DeltaBullet\n\n"
    "class Runner:\n"
    "    def __init__(self, pod, *, playbook_id: str):\n"
    "        self.pod = pod\n"
)


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _handle(root: Path, *, package_layout=True, edit_files=()) -> TDDRunHandle:
    return TDDRunHandle(
        runner=MagicMock(), orchestrator=MagicMock(),
        test_dir=root / "tests", src_dir=root / "src",
        project_root=root, edit_files=tuple(edit_files), package_layout=package_layout,
    )


def test_package_layout_includes_target_and_its_local_imports(tmp_path):
    _write(tmp_path, "acezero/storage/schemas.py", SCHEMAS)
    impl = _write(tmp_path, "acezero/agents/runner.py", TARGET)
    ctx = _handle(tmp_path).collaborator_context("", impl)
    assert ctx is not None
    assert "acezero.storage.schemas" in ctx
    assert "section: str" in ctx
    assert "acezero.agents.runner" in ctx
    assert "playbook_id: str" in ctx
    assert "self.pod = pod" not in ctx


def test_modules_named_only_in_the_feature_text_are_included(tmp_path):
    _write(tmp_path, "acezero/storage/schemas.py", SCHEMAS)
    impl = tmp_path / "acezero/agents/new_module.py"  # not built yet
    ctx = _handle(tmp_path).collaborator_context(
        "# Real collaborators:\n#   from acezero.storage.schemas import DeltaBullet\n", impl
    )
    assert ctx is not None and "section: str" in ctx


def test_edit_files_are_included(tmp_path):
    impl = _write(tmp_path, "src/a.py", "X = 1\n")
    edit = _write(tmp_path, "acezero/core/gate.py", "class Gate:\n    def __init__(self, mode: str):\n        pass\n")
    ctx = _handle(tmp_path, edit_files=[edit]).collaborator_context("", impl)
    assert ctx is not None and "def __init__(self, mode: str):" in ctx


def test_flat_layout_resolves_against_src_dir(tmp_path):
    _write(tmp_path, "src/schemas.py", SCHEMAS)
    impl = _write(tmp_path, "src/runner.py", "from schemas import DeltaBullet\n\nclass R:\n    pass\n")
    ctx = _handle(tmp_path, package_layout=False).collaborator_context("", impl)
    assert ctx is not None
    assert "section: str" in ctx


def test_none_when_nothing_resolves(tmp_path):
    impl = tmp_path / "src/missing.py"
    assert _handle(tmp_path).collaborator_context("import json\n", impl) is None


def test_budget_keeps_feature_named_modules_over_incidental_imports(tmp_path, monkeypatch):
    import acezero.cli.factory as factory

    _write(tmp_path, "acezero/storage/schemas.py", SCHEMAS)
    big = "class Noise:\n" + "".join(f"    f{i}: int = {i}\n" for i in range(400))
    _write(tmp_path, "acezero/ui/events.py", big)
    impl = _write(tmp_path, "acezero/agents/runner.py", "from acezero.ui.events import Noise\n\nclass R:\n    pass\n")
    monkeypatch.setattr(factory, "_COLLABORATOR_CONTEXT_BUDGET", 2_000)
    ctx = _handle(tmp_path).collaborator_context("#   from acezero.storage.schemas import DeltaBullet\n", impl)
    assert ctx is not None
    assert "section: str" in ctx
    assert "acezero.ui.events" not in ctx


def test_collaborator_context_includes_target_test_helpers_after_real_api(tmp_path):
    impl = _write(tmp_path, "acezero/utils/widget.py", "class Widget: pass\n")
    _write(
        tmp_path,
        "tests/test_widget.py",
        "import pytest\n"
        "from acezero.utils.widget import Widget\n\n\n"
        "def make_widget(size=1):\n"
        "    return Widget(size=size)\n\n\n"
        "@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n\n\n"
        "def test_size(widget):\n"
        "    assert widget.size == 1\n",
    )

    ctx = _handle(tmp_path).collaborator_context("", impl)

    setup_heading = "Setup code from existing tests of the modules this build touches."
    api_heading = "Real API of the project modules this build touches"
    assert ctx is not None
    assert setup_heading in ctx
    assert "# tests/test_widget.py" in ctx
    assert "def make_widget(size=1):" in ctx
    assert ctx.index(setup_heading) > ctx.index(api_heading)


def test_collaborator_context_orders_target_tests_before_edit_file_tests(tmp_path):
    widget_path = _write(tmp_path, "acezero/utils/widget.py", "class Widget: pass\n")
    gadget_path = _write(tmp_path, "acezero/utils/gadget.py", "class Gadget: pass\n")
    _write(
        tmp_path,
        "tests/test_widget.py",
        "import pytest\n"
        "from acezero.utils.widget import Widget\n\n\n"
        "def make_widget(size=1):\n"
        "    return Widget(size=size)\n\n\n"
        "@pytest.fixture\n"
        "def widget():\n"
        "    return make_widget()\n\n\n"
        "def test_size(widget):\n"
        "    assert widget.size == 1\n",
    )
    _write(
        tmp_path,
        "tests/test_gadget.py",
        "from acezero.utils.gadget import Gadget\n\n\n"
        "def make_gadget():\n"
        "    return Gadget()\n",
    )

    ctx = _handle(tmp_path, edit_files=[gadget_path]).collaborator_context("", widget_path)

    assert ctx is not None
    assert ctx.index("# tests/test_widget.py") < ctx.index("# tests/test_gadget.py")


def test_collaborator_context_without_touched_module_tests_has_no_setup_block(tmp_path):
    impl = _write(tmp_path, "acezero/utils/widget.py", "class Widget: pass\n")
    (tmp_path / "tests").mkdir()

    ctx = _handle(tmp_path).collaborator_context("", impl)

    assert ctx is not None
    assert "Setup code from existing tests" not in ctx
    assert ctx.startswith("Real API of the project modules this build touches")
