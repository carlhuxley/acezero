# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
RepoMap - a structural skeleton of the code a build touches, for planners.

Planners used to get whole-directory source dumps (IncrementalPlanner pasted
every tests/test_*.py, ~414k tokens on this repo). A RepoMap keeps only file
paths, imports, class and function signatures, dataclass/annotated fields and
first-paragraph docstrings; every body is dropped.

Which files: `focus` modules first (e.g. ones a .feature names), then a
fan-out over the import graph from the seeds (the files the caller sends in
full) and focus modules, nearest dependency first, then the modules that
import a seed, until the budget is spent. Modules nothing reaches are left
out. With a test_root, related test files are mapped too (conftest.py, then
helper modules, then tests importing a seed, then tests importing anything
else mapped), on a reserved share of the budget, so the planner keeps the
repo's testing conventions without their bodies.
"""
from __future__ import annotations

import ast
from collections import deque
from pathlib import Path

# ~8k tokens at ~4 chars/token
REPO_MAP_BUDGET_CHARS = 32_000
# Kept for test skeletons so src/ can't crowd them out; unused, it goes to src/.
TEST_MAP_SHARE_CHARS = 12_000

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_INDENT = "    "


class _Module:
    def __init__(self, path: Path, tree: ast.Module, source: str) -> None:
        self.path = path
        self.tree = tree
        self.lines = source.splitlines()
        self.source = source


class _Index:
    """Every parseable .py under src_root, addressable by dotted name in both
    layouts: relative to src_root (flat, `store`) and to its parent
    (package, `src.store`)."""

    def __init__(self, src_root: Path) -> None:
        self.src_root = src_root
        self.by_name: dict[str, Path] = {}
        self.modules: dict[Path, _Module] = {}
        for path in sorted(src_root.rglob("*.py")):
            path = path.resolve()
            parts = list(path.relative_to(src_root.resolve()).with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts = parts[:-1]
            if parts:
                self.by_name.setdefault(".".join(parts), path)
            self.by_name.setdefault(".".join([src_root.name, *parts]), path)

    def module(self, path: Path) -> _Module | None:
        path = path.resolve()
        if path not in self.modules:
            try:
                source = path.read_text(encoding="utf-8")
                self.modules[path] = _Module(path, ast.parse(source), source)
            except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
                return None
        return self.modules[path]

    def imports_of(self, path: Path) -> list[Path]:
        """Project files `path` imports, in source order."""
        module = self.module(path)
        if module is None:
            return []
        found: list[Path] = []
        for name in _imported_names(module.tree, self._package_of(path)):
            target = self.by_name.get(name)
            if target is not None and target != path.resolve() and target not in found:
                found.append(target)
        return found

    def _package_of(self, path: Path) -> list[str]:
        try:
            parts = list(path.resolve().relative_to(self.src_root.resolve().parent).parts)
        except ValueError:
            return []
        return parts[:-1]


def _imported_names(tree: ast.Module, package: list[str]) -> list[str]:
    """Dotted names a module imports, with `from pkg import mod` also tried as
    `pkg.mod` and relative imports resolved against `package`."""
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)] if node.level > 1 else package
                module = ".".join([*base, *([node.module] if node.module else [])])
            else:
                module = node.module or ""
            if module:
                names.append(module)
            names.extend(f"{module}.{alias.name}" if module else alias.name for alias in node.names)
    return names


def resolve_modules(src_root: Path, dotted_names: list[str]) -> list[Path]:
    """Project files for dotted module names (either layout); unknown names dropped."""
    index = _Index(src_root)
    found: list[Path] = []
    for name in dotted_names:
        path = index.by_name.get(name)
        if path is not None and path not in found:
            found.append(path)
    return found


def build_repo_map(
    src_root: Path,
    seeds: list[Path],
    budget_chars: int = REPO_MAP_BUDGET_CHARS,
    *,
    focus: list[Path] = (),
    test_root: Path | None = None,
) -> str:
    """Skeletons of `focus` and of the modules reachable from `seeds` and
    `focus`, nearest first, within `budget_chars`. Seeds themselves are not
    mapped (the caller sends them in full); a module that doesn't fit is
    skipped and smaller later ones may still be added."""
    src_root = Path(src_root)
    index = _Index(src_root)
    seed_set = {Path(s).resolve() for s in seeds}
    focus_paths = [p for p in dict.fromkeys(Path(f).resolve() for f in focus) if p not in seed_set]
    if not seed_set and not focus_paths:
        return ""

    src_paths = focus_paths + [
        p for p in _fan_out(index, seed_set | set(focus_paths), seed_set) if p not in focus_paths
    ]
    test_paths = _related_tests(index, Path(test_root), seed_set, set(src_paths)) if test_root else []
    reserved = min(TEST_MAP_SHARE_CHARS, budget_chars // 2) if test_paths else 0

    src_blocks = _fill(index, src_paths, src_root, budget_chars - reserved, private=False)
    used = sum(len(b) + 2 for b in src_blocks)
    test_blocks = _fill(index, test_paths, src_root, budget_chars - used, private=True)
    return "\n\n".join(src_blocks + test_blocks)


def _fill(index: _Index, paths: list[Path], src_root: Path, budget: int, *, private: bool) -> list[str]:
    blocks: list[str] = []
    used = 0
    for path in paths:
        module = index.module(path)
        if module is None:
            continue
        block = _render(module, src_root, private=private)
        if used + len(block) + 2 > budget:
            continue
        blocks.append(block)
        used += len(block) + 2
    return blocks


def _related_tests(index: _Index, test_root: Path, seeds: set[Path], mapped: set[Path]) -> list[Path]:
    """Test-tree files worth a skeleton, most useful first: conftest.py,
    helper modules, tests importing a seed, tests importing a mapped module."""
    conftests, helpers, direct, indirect = [], [], [], []
    for path in sorted(p.resolve() for p in test_root.rglob("*.py")):
        if path in seeds:
            continue
        if path.name == "conftest.py":
            conftests.append(path)
        elif not path.name.startswith("test_"):
            if path.name != "__init__.py":
                helpers.append(path)
        else:
            imports = set(index.imports_of(path))
            if imports & seeds:
                direct.append(path)
            elif imports & mapped:
                indirect.append(path)
    # Within a tier, a seed's namesake (test_<stem>*.py) first: it holds the
    # conventions closest to what the planner is about to write.
    stems = {p.stem for p in seeds if not p.name.startswith("test_")}

    def namesake_first(path: Path) -> tuple[bool, str]:
        return (not any(path.stem.startswith(f"test_{stem}") for stem in stems), str(path))

    return conftests + helpers + sorted(direct, key=namesake_first) + sorted(indirect, key=namesake_first)


def _fan_out(index: _Index, roots: set[Path], seeds: set[Path]) -> list[Path]:
    """Breadth-first over imports from `roots`, then direct importers of a seed."""
    order: list[Path] = []
    seen = set(roots)
    queue = deque(sorted(roots))
    while queue:
        for dep in index.imports_of(queue.popleft()):
            if dep not in seen:
                seen.add(dep)
                order.append(dep)
                queue.append(dep)
    for path in sorted(set(index.by_name.values())):
        if path not in seen and seeds & set(index.imports_of(path)):
            seen.add(path)
            order.append(path)
    return order


# --- rendering ---------------------------------------------------------------

def _render(module: _Module, src_root: Path, *, private: bool = False) -> str:
    try:
        shown = module.path.relative_to(src_root.resolve().parent)
    except ValueError:
        shown = module.path
    out = [f"# {shown.as_posix()}"]
    for node in module.tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.append(ast.unparse(node))
    for node in module.tree.body:
        if _is_shown(node, private):
            out.extend(_definition(module, node, private))
    return "\n".join(out)


def _is_shown(node: ast.AST, private: bool) -> bool:
    if not isinstance(node, _DEFINITIONS):
        return False
    if private:
        return True
    return not node.name.startswith("_") or (node.name.startswith("__") and node.name.endswith("__"))


def _definition(module: _Module, node: ast.AST, private: bool = False) -> list[str]:
    indent = " " * node.col_offset
    out = [f"{indent}@{ast.get_source_segment(module.source, dec)}" for dec in node.decorator_list]
    out.extend(_header(module, node))
    doc = _first_paragraph(ast.get_docstring(node))
    if doc:
        out.append(f'{indent}{_INDENT}"""{doc}"""')
    if isinstance(node, ast.ClassDef):
        for child in node.body:
            if isinstance(child, ast.AnnAssign):
                out.append(f"{indent}{_INDENT}{ast.unparse(child)}")
            elif _is_shown(child, private):
                out.extend(_definition(module, child, private))
    elif not doc:
        out.append(f"{indent}{_INDENT}...")
    return out


def _header(module: _Module, node: ast.AST) -> list[str]:
    """The def/class line(s) verbatim, so multi-line signatures stay whole."""
    first = node.body[0]
    body_start = min([first.lineno, *(d.lineno for d in getattr(first, "decorator_list", []))])
    if body_start > node.lineno:
        return [line.rstrip() for line in module.lines[node.lineno - 1 : body_start - 1]]
    # one-liner (`def f(): return 1`): rebuild the header from the AST
    indent = " " * node.col_offset
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in [*node.bases, *node.keywords])
        return [f"{indent}class {node.name}{f'({bases})' if bases else ''}:"]
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return [f"{indent}{prefix} {node.name}({ast.unparse(node.args)}){returns}:"]


def _first_paragraph(doc: str | None) -> str:
    if not doc:
        return ""
    paragraph = doc.strip().split("\n\n", 1)[0]
    return " ".join(line.strip() for line in paragraph.splitlines())
