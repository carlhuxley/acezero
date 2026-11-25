# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""RepoMap: the structural skeleton planners get instead of whole-repo source.

It keeps file paths, imports, class/function signatures and docstrings, and
drops every body. Files are chosen by fanning out over the import graph from
the files a build touches (its seeds), nearest first, under a size budget.
"""
from pathlib import Path

from acezero.utils.repo_map import build_repo_map


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


_STORE = '''"""Order storage."""
import json
from dataclasses import dataclass


@dataclass
class Order:
    """One customer order."""

    order_id: str
    total: float


class OrderStore:
    """Keeps orders in memory.

    Second paragraph that is not needed in a map.
    """

    def __init__(self, path: str) -> None:
        self._path = path
        self._orders = {}

    def add(self, order: Order) -> None:
        """Store an order, replacing any with the same id."""
        self._orders[order.order_id] = order

    def _flush(self):
        with open(self._path, "w") as fh:
            json.dump(list(self._orders), fh)
'''

_REPORT = '''from src.shop.store import Order, OrderStore


def summarize(store: OrderStore,
              limit: int = 10) -> str:
    """Total of the largest orders."""
    running_total = 0
    for order in sorted(store.orders(), key=lambda o: o.total)[:limit]:
        if order.total > 0:
            running_total += order.total
    return f"{running_total:.2f}"
'''

_CLI = '''from src.shop.report import summarize


def main() -> None:
    print(summarize(None))
'''

_UNRELATED = '''def helper():
    """Not reachable from the seeds."""
    return 42
'''


def _project(tmp_path):
    src = tmp_path / "src"
    _write(src, "__init__.py", "")
    _write(src, "shop/__init__.py", "")
    store = _write(src, "shop/store.py", _STORE)
    report = _write(src, "shop/report.py", _REPORT)
    cli = _write(src, "shop/cli.py", _CLI)
    unrelated = _write(src, "misc/unrelated.py", _UNRELATED)
    return src, store, report, cli, unrelated


def test_map_keeps_structure_and_strips_implementation(tmp_path):
    src, store, report, _, _ = _project(tmp_path)
    repo_map = build_repo_map(src, seeds=[report])

    # structure survives
    assert "src/shop/store.py" in repo_map
    assert "import json" in repo_map
    assert "from dataclasses import dataclass" in repo_map
    assert "class OrderStore:" in repo_map
    assert '"""Keeps orders in memory."""' in repo_map
    assert "def __init__(self, path: str) -> None:" in repo_map
    assert "def add(self, order: Order) -> None:" in repo_map
    assert '"""Store an order, replacing any with the same id."""' in repo_map
    assert "@dataclass" in repo_map
    assert "order_id: str" in repo_map

    # implementation is gone
    assert "self._orders[order.order_id] = order" not in repo_map
    assert "self._path = path" not in repo_map
    assert "json.dump" not in repo_map
    assert "with open" not in repo_map
    assert "Second paragraph" not in repo_map
    assert "def _flush" not in repo_map


def test_multi_line_signature_is_kept_whole_and_body_dropped(tmp_path):
    src, _, report, cli, _ = _project(tmp_path)
    repo_map = build_repo_map(src, seeds=[cli])

    assert "def summarize(store: OrderStore,\n              limit: int = 10) -> str:" in repo_map
    assert '"""Total of the largest orders."""' in repo_map
    assert "running_total" not in repo_map
    assert "for order in" not in repo_map
    assert "if order.total" not in repo_map


def test_fans_out_from_the_seeds_over_imports_nearest_first(tmp_path):
    src, store, report, cli, unrelated = _project(tmp_path)
    repo_map = build_repo_map(src, seeds=[cli])

    # cli imports report (depth 1), report imports store (depth 2)
    assert repo_map.index("src/shop/report.py") < repo_map.index("src/shop/store.py")
    assert "src/misc/unrelated.py" not in repo_map


def test_seeds_themselves_are_not_mapped(tmp_path):
    """Seeds go to the planner in full; mapping them too would waste budget."""
    src, _, report, cli, _ = _project(tmp_path)
    repo_map = build_repo_map(src, seeds=[cli])
    assert "src/shop/cli.py" not in repo_map


def test_importers_of_a_seed_come_after_its_dependencies(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    repo_map = build_repo_map(src, seeds=[report])

    # report imports store; cli imports report
    assert repo_map.index("src/shop/store.py") < repo_map.index("src/shop/cli.py")


def test_flat_layout_imports_resolve_too(tmp_path):
    src = tmp_path / "src"
    _write(src, "store.py", _STORE)
    report = _write(src, "report.py", _REPORT.replace("src.shop.store", "store"))
    repo_map = build_repo_map(src, seeds=[report])
    assert "class OrderStore:" in repo_map


def test_budget_stops_the_fan_out(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    full = build_repo_map(src, seeds=[cli])
    report_only = build_repo_map(src, seeds=[cli], budget_chars=full.index("src/shop/store.py") + 5)

    assert "src/shop/report.py" in report_only
    assert "src/shop/store.py" not in report_only


def test_unparseable_file_is_skipped(tmp_path):
    src, _, _, _, _ = _project(tmp_path)
    broken = _write(src, "shop/broken.py", "from src.shop.store import Order\ndef oops(:\n")
    seed = _write(src, "shop/uses_broken.py", "from src.shop.broken import oops\n")
    repo_map = build_repo_map(src, seeds=[seed])
    assert "src/shop/broken.py" not in repo_map
    assert broken.exists()


def test_no_seeds_gives_an_empty_map(tmp_path):
    src, _, _, _, _ = _project(tmp_path)
    assert build_repo_map(src, seeds=[]) == ""


# --- sibling tests: skeletons only, so the planner keeps the repo's testing
# conventions (fixtures, helpers, class layout) without their bodies ---------

def _tests(tmp_path):
    tests = tmp_path / "tests"
    _write(tests, "conftest.py", (
        "import pytest\n\n\n@pytest.fixture\ndef store(tmp_path):\n"
        '    """A store backed by tmp_path."""\n    fixture_body_marker = tmp_path\n    return fixture_body_marker\n'
    ))
    _write(tests, "fakes.py", "class FakeClock:\n    def now(self):\n    " "    fake_body_marker = 0\n        return fake_body_marker\n")
    target = _write(tests, "test_report.py", "from src.shop.report import summarize\n\n\ndef test_summary():\n    target_marker = 1\n")
    _write(tests, "test_store.py", (
        "from src.shop.store import OrderStore\n\n\ndef _make(path):\n    helper_body_marker = path\n\n\n"
        "class TestOrderStore:\n    def test_add(self, store):\n        sibling_body_marker = 1\n"
    ))
    _write(tests, "test_misc.py", "from src.misc.unrelated import helper\n\n\ndef test_helper():\n    misc_marker = 1\n")
    return tests, target


def test_related_sibling_tests_are_mapped_without_bodies(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    tests, target = _tests(tmp_path)
    repo_map = build_repo_map(src, seeds=[report, target], test_root=tests)

    assert "tests/test_store.py" in repo_map
    assert "class TestOrderStore:" in repo_map
    assert "def test_add(self, store):" in repo_map
    assert "def _make(path):" in repo_map  # private helpers are test conventions too
    assert "sibling_body_marker" not in repo_map
    assert "helper_body_marker" not in repo_map


def test_shared_fixtures_and_helpers_come_first(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    tests, target = _tests(tmp_path)
    repo_map = build_repo_map(src, seeds=[report, target], test_root=tests)

    assert "@pytest.fixture" in repo_map
    assert '"""A store backed by tmp_path."""' in repo_map
    assert "class FakeClock:" in repo_map
    assert "fixture_body_marker" not in repo_map
    assert "fake_body_marker" not in repo_map
    assert repo_map.index("tests/conftest.py") < repo_map.index("tests/fakes.py") < repo_map.index("tests/test_store.py")


def test_tests_for_unreached_modules_and_the_seed_test_are_left_out(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    tests, target = _tests(tmp_path)
    repo_map = build_repo_map(src, seeds=[report, target], test_root=tests)

    assert "tests/test_misc.py" not in repo_map
    assert "tests/test_report.py" not in repo_map


def test_tests_keep_a_share_of_the_budget_when_src_would_fill_it(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    tests, target = _tests(tmp_path)
    src_only = build_repo_map(src, seeds=[report, target])
    repo_map = build_repo_map(src, seeds=[report, target], test_root=tests, budget_chars=len(src_only))
    assert "tests/conftest.py" in repo_map


def test_focus_modules_are_mapped_first_and_seed_the_fan_out(tmp_path):
    """Modules a .feature names go in as skeletons (never full source),
    ahead of everything else, and their own imports are fanned out too."""
    src, store, report, cli, unrelated = _project(tmp_path)
    repo_map = build_repo_map(src, seeds=[], focus=[unrelated, report])

    assert repo_map.index("src/misc/unrelated.py") < repo_map.index("src/shop/report.py")
    assert "src/shop/store.py" in repo_map  # report's import
    assert "def summarize(" in repo_map
    assert "running_total" not in repo_map


def test_a_seeds_namesake_test_outranks_other_importers(tmp_path):
    src, store, report, cli, _ = _project(tmp_path)
    tests = tmp_path / "tests"
    _write(tests, "e2e/test_everything.py", "from src.shop.report import summarize\n\n\ndef test_all():\n    pass\n")
    _write(tests, "test_report.py", "from src.shop.report import summarize\n\n\ndef test_summary():\n    pass\n")
    repo_map = build_repo_map(src, seeds=[report], test_root=tests)
    assert repo_map.index("tests/test_report.py") < repo_map.index("tests/e2e/test_everything.py")
