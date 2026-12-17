# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Apply an LLM's SEARCH/REPLACE blocks to source files.

With --diff-editing, GREEN answers with SEARCH/REPLACE blocks instead of
whole files. This parses them, for one file or several (### FILE:
markers), and applies them. A block can be limited to one definition
(### IN: Class.method) or applied to every match (### ALL). Every failure
becomes an error message precise enough to send back as retry feedback.
When a protected shape is given, the patched code must keep it
(acezero/utils/ast_shape.py). No LLM and no I/O.
"""

from __future__ import annotations

import ast
import difflib
import re
from dataclasses import dataclass
from itertools import accumulate

from acezero.utils.ast_shape import ProtectedShape, diff_protected_shapes, extract_protected_shape

_BLOCK_RE = re.compile(
    r"<<<<<<<\s*SEARCH\s*\r?\n(.*?)(?:\r?\n)?^=======\s*\r?\n(.*?)\r?\n?^>>>>>>>[ \t]*REPLACE",
    re.DOTALL | re.MULTILINE,
)

# multi-file patches prefix each file's SEARCH/REPLACE
# blocks with a "### FILE: <name>" marker line.
_FILE_MARKER_RE = re.compile(r"^[ \t]*###[ \t]*FILE:[ \t]*(\S+)[ \t]*$", re.MULTILINE)
_IN_MARKER_RE = re.compile(
    r"(?:^|\n)[ \t]*###[ \t]*IN:[ \t]*(\S+)[ \t]*\r?\n(?:[ \t]*\r?\n)*$"
)
_ALL_MARKER_RE = re.compile(
    r"(?:^|\n)[ \t]*###[ \t]*ALL[ \t]*\r?\n(?:[ \t]*\r?\n)*$"
)
_IN_ALL_MARKER_RE = re.compile(
    r"(?:^|\n)[ \t]*###[ \t]*IN:[ \t]*(\S+)[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*[ \t]*###[ \t]*ALL[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*$"
    r"|(?:^|\n)[ \t]*###[ \t]*ALL[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*[ \t]*###[ \t]*IN:[ \t]*(\S+)[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*$"
)

_NO_BLOCKS_ERROR = "no SEARCH/REPLACE blocks found in the response"
_NO_FILE_SECTIONS_ERROR = (
    "no '### FILE: <name>' sections with SEARCH/REPLACE blocks found in the response"
)
_PROTECTED_PREFIX = "PROTECTED_SIGNATURE_CHANGED: "


class PatchError(Exception):
    """A SEARCH/REPLACE block failed to parse or apply. Carries enough
    context (which block, what was searched for) that feeding str(exc)
    back to the worker as retry feedback is meaningful on its own."""


@dataclass(frozen=True)
class SearchReplaceBlock:
    """One block: replace `search` with `replace`. `scope` is the dotted
    name from an ### IN: marker, limiting the search to that definition;
    `all_matches` (### ALL) replaces every match instead of requiring
    exactly one."""

    search: str
    replace: str
    scope: str | None = None
    all_matches: bool = False


@dataclass
class PatchResult:
    """`apply_patch`'s outcome: the patched code on success, otherwise
    `error`, worded as feedback for the retry."""

    success: bool
    code: str | None = None
    error: str | None = None
    blocks_applied: int = 0


@dataclass
class MultiFilePatchResult:
    """`apply_multi_file_patch`'s outcome: on success every patched
    file's new content; otherwise `error`, and no file is patched."""

    success: bool
    patched: dict[str, str] | None = None  # filename -> new content, only set on success
    error: str | None = None
    blocks_applied: int = 0


def _fail(error: str) -> MultiFilePatchResult:
    """Uniform failure result for `apply_multi_file_patch`: nothing is patched,
    and `error` is the feedback string for the retry loop."""
    return MultiFilePatchResult(success=False, error=error)


def _expected(files: dict[str, str]) -> str:
    """Comma-separated sorted filenames, for error messages."""
    return ", ".join(sorted(files))


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _basename_matches(name: str, files: dict[str, str]) -> list[str]:
    """Sorted keys of `files` whose basename is `name`."""
    return sorted(f for f in files if _basename(f) == name)


# --- Single-block parsing and application ---------------------------------


def _block_markers(prefix: str) -> tuple[str | None, bool]:
    """Return the scope and all-matches markers immediately before a block."""
    combined_markers = _IN_ALL_MARKER_RE.search(prefix)
    if combined_markers is not None:
        scope = combined_markers.group(1) or combined_markers.group(2)
        return scope, True

    scope_marker = _IN_MARKER_RE.search(prefix)
    all_matches = _ALL_MARKER_RE.search(prefix) is not None
    scope = scope_marker.group(1) if scope_marker is not None else None
    return scope, all_matches


def parse_search_replace_blocks(text: str) -> list[SearchReplaceBlock]:
    """Every `<<<<<<< SEARCH / ======= / >>>>>>> REPLACE` block in `text`,
    in order. Empty when the response contains none -- callers should
    treat that as a patch failure, not silently no-op."""
    blocks: list[SearchReplaceBlock] = []
    for match in _BLOCK_RE.finditer(text):
        # Markers apply only when they immediately precede this block.
        scope, all_matches = _block_markers(text[:match.start()])

        blocks.append(
            SearchReplaceBlock(
                search=match.group(1),
                replace=match.group(2),
                scope=scope,
                all_matches=all_matches,
            )
        )
    return blocks


def apply_search_replace_blocks(
    original: str,
    blocks: list[SearchReplaceBlock],
    *,
    fuzzy_threshold: float = 0.85,
) -> str:
    """Apply `blocks` to `original` in order, each block's replacement
    visible to the next block's search. Raises `PatchError` (never
    silently guesses) when a block's search text is absent, ambiguous
    (matches more than once exactly), or below `fuzzy_threshold` on the
    best fuzzy line-window match.
    """
    if not blocks:
        raise PatchError(_NO_BLOCKS_ERROR)

    text = original
    total = len(blocks)
    for index, block in enumerate(blocks, start=1):
        text = _apply_one_block(text, block, f"block {index}/{total}", fuzzy_threshold)
    return text


def _statement_children(node: ast.AST) -> list[ast.stmt]:
    """Return directly nested statements without traversing expressions."""
    children: list[ast.stmt] = []
    pending = list(reversed(list(ast.iter_child_nodes(node))))
    while pending:
        child = pending.pop()
        if isinstance(child, ast.stmt):
            children.append(child)
        elif not isinstance(child, ast.expr):
            pending.extend(reversed(list(ast.iter_child_nodes(child))))
    return children


def _definition_start_line(node: ast.AST) -> int:
    """Return a definition's earliest decorator line, or its own line."""
    decorators = getattr(node, "decorator_list", ())
    return min((decorator.lineno for decorator in decorators), default=node.lineno)


def _scope_outline(tree: ast.AST) -> str:
    """Format the file's class and function definitions as an outline."""
    outline: list[str] = []
    pending = [
        (child, 0)
        for child in reversed(_statement_children(tree))
    ]

    while pending:
        child, depth = pending.pop()
        is_scope = isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        if is_scope:
            if isinstance(child, ast.ClassDef):
                kind = "class"
            elif isinstance(child, ast.AsyncFunctionDef):
                kind = "async def"
            else:
                kind = "def"
            end_line = child.end_lineno or child.lineno
            outline.append(
                f"{'  ' * depth}{kind} {child.name}  "
                f"(lines {_definition_start_line(child)}-{end_line})\n"
            )
        child_depth = depth + 1 if is_scope else depth
        pending.extend(
            (nested, child_depth)
            for nested in reversed(_statement_children(child))
        )

    return "".join(outline)


def outline(source: str) -> str:
    """Return the class and function definition outline for Python source."""
    try:
        return _scope_outline(ast.parse(source))
    except Exception:
        return ""


def _is_outline_search(source: str, search: str) -> bool:
    """Return whether nonempty SEARCH lines form a contiguous excerpt of the outline."""
    search_lines = search.rstrip("\r\n").splitlines()
    outline_lines = outline(source).splitlines()
    if not search_lines:
        return False

    line_ranges = re.compile(r"\(lines \d+-\d+\)")
    normalized_search = [line_ranges.sub("(lines #)", line) for line in search_lines]
    normalized_outline = [line_ranges.sub("(lines #)", line) for line in outline_lines]
    width = len(normalized_search)
    return any(
        normalized_outline[start:start + width] == normalized_search
        for start in range(len(normalized_outline) - width + 1)
    )


def _scope_ranges(text: str, scope: str, label: str) -> tuple[list[tuple[int, int]], str]:
    """Return character ranges and the full dotted name for the uniquely named AST scope."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise PatchError(
            f"{label}: cannot find {scope}: the file does not parse as Python"
        ) from None

    definitions: list[tuple[ast.AST, tuple[str, ...]]] = []
    pending = [(child, ()) for child in reversed(_statement_children(tree))]
    while pending:
        node, parents = pending.pop()
        names = parents
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names = (*parents, node.name)
            definitions.append((node, names))
        pending.extend(
            (child, names)
            for child in reversed(_statement_children(node))
        )
    matches = [(node, names) for node, names in definitions if ".".join(names) == scope]
    if len(matches) > 1:
        line_numbers = ", ".join(str(_definition_start_line(node)) for node, _ in matches)
        raise PatchError(
            f"{label}: {scope} names {len(matches)} definitions, at lines "
            f"{line_numbers} -- it must name exactly one"
        )
    if not matches:
        scope_parts = tuple(scope.split("."))
        matches = [
            (node, names)
            for node, names in definitions
            if len(names) >= len(scope_parts) and names[-len(scope_parts):] == scope_parts
        ]
        if len(matches) > 1:
            candidates = ", ".join(
                f"{'.'.join(names)} (line {_definition_start_line(node)})"
                for node, names in matches
            )
            raise PatchError(
                f"{label}: {scope} could mean {len(matches)} definitions: "
                f"{candidates} -- give the full name"
            )
    if not matches:
        raise PatchError(
            f"{label}: no def or class {scope} in the file. It has:\n"
            + _scope_outline(tree)
        )

    lines = text.splitlines(keepends=True)
    offsets = [0, *accumulate(len(line) for line in lines)]
    node, names = matches[0]
    full_scope = ".".join(names)
    start_line = _definition_start_line(node)
    end_line = node.end_lineno or node.lineno
    start = offsets[start_line - 1]
    # Include following blank lines in the scope's searchable range.
    blank_end_index = end_line
    while blank_end_index < len(lines):
        line = lines[blank_end_index].rstrip("\r\n")
        if line.strip(" \t"):
            break
        blank_end_index += 1
    end = offsets[blank_end_index]
    return [(start, end)], full_scope


def _positions_in_ranges(text: str, search: str, ranges: list[tuple[int, int]]) -> list[int]:
    """Return exact-match positions that fall wholly inside one of ranges."""
    positions: list[int] = []
    position = 0
    while True:
        position = text.find(search, position)
        if position < 0:
            break
        if any(start <= position and position + len(search) <= end for start, end in ranges):
            positions.append(position)
        position += max(1, len(search))
    return positions


def _apply_scoped_block(
    text: str,
    block: SearchReplaceBlock,
    label: str,
    fuzzy_threshold: float,
) -> str:
    """Apply a block only within its named AST scope."""
    assert block.scope is not None
    ranges, full_scope = _scope_ranges(text, block.scope, label)
    positions = _positions_in_ranges(text, block.search, ranges)
    if len(positions) > 1:
        raise PatchError(
            f"{label}: SEARCH text matches {len(positions)} locations in {full_scope} "
            f"(ambiguous) -- narrow it with more surrounding context so it matches exactly once:\n"
            + _ambiguous_locations(text, block.search, ranges=ranges)
            + "Include a line that only the intended location has, such as its enclosing def line.\n"
            + f"Or, if every match in {full_scope} should change the same way, add a '### ALL' line next to the '### IN' line.\n"
            + block.search
        )
    if positions:
        position = positions[0]
        return text[:position] + block.replace + text[position + len(block.search):]

    indented: list[tuple[int, int, str]] = []
    for range_start, range_end in ranges:
        indented.extend(
            (range_start + start, range_start + end, extra)
            for start, end, extra in _indented_matches(
                text[range_start:range_end], block.search,
            )
        )
    if len(indented) > 1:
        locations = _indented_match_locations(text, indented)
        raise PatchError(
            f"{label}: SEARCH text is not in {full_scope} as written, but matches "
            f"{len(indented)} locations in it once indented (ambiguous) "
            f"-- copy it with the file's indentation and enough context to match once:\n"
            f"{''.join(locations)}{block.search}"
        )
    if indented:
        return _apply_indented_replacements(text, indented, block.replace)

    best_start: int | None = None
    best_end: int | None = None
    best_ratio = 0.0
    for start, end in ranges:
        local_start, local_end, ratio = _best_fuzzy_match(text[start:end], block.search)
        if local_start is not None and ratio > best_ratio:
            best_start = start + local_start
            best_end = start + local_end
            best_ratio = ratio
    start, end, ratio = best_start, best_end, best_ratio
    if start is not None and ratio >= fuzzy_threshold:
        replacement = _shift_fuzzy_replacement(block.search, text[start:end], block.replace)
        replacement = _replacement_with_line_ending(text[start:end], replacement)
        return text[:start] + replacement + text[end:]

    crossing = _ambiguous_locations(text, block.search, ranges=ranges, crossing=True)
    outside = _ambiguous_locations(text, block.search, ranges=ranges, outside=True)
    location_details = []
    if crossing:
        location_details.append(
            f"It starts in {full_scope} but runs on past it and the blank lines after it:\n{crossing}"
        )
    if outside:
        location_details.append(f"It does occur outside {full_scope}:\n{outside}")

    message = (
        f"{label}: SEARCH text not found in {full_scope}, even fuzzily "
        f"(best match ratio {ratio:.2f} < {fuzzy_threshold}). Copy the SEARCH text "
        f"verbatim from the current file. SEARCH was:\n{block.search}"
    )
    if location_details:
        message += "\n" + "\n".join(location_details)
    if _is_outline_search(text, block.search):
        message += (
            "\nThat SEARCH text is the file's outline from the prompt, not lines of "
            "the file: copy the SEARCH text from the module itself."
        )

    raise PatchError(message)

def _indented_matches(text: str, search: str) -> list[tuple[int, int, str]]:
    """Find line windows matching `search` with one common extra indentation prefix."""
    search_lines = search.splitlines()
    text_lines = text.splitlines(keepends=True)
    if not search_lines or len(text_lines) < len(search_lines):
        return []

    offsets = [0, *accumulate(len(line) for line in text_lines)]
    matches: list[tuple[int, int, str]] = []

    def without_ending(line: str) -> str:
        return line.rstrip("\r\n")

    for start in range(len(text_lines) - len(search_lines) + 1):
        candidate_lines = [without_ending(line) for line in text_lines[start:start + len(search_lines)]]
        extra: str | None = None
        for searched, candidate in zip(search_lines, candidate_lines, strict=True):
            searched_body = without_ending(searched)
            if not searched_body.strip(" \t"):
                continue
            searched_indent = searched_body[:len(searched_body) - len(searched_body.lstrip(" \t"))]
            candidate_indent = candidate[:len(candidate) - len(candidate.lstrip(" \t"))]
            if len(candidate_indent) <= len(searched_indent):
                extra = None
                break
            extra = candidate_indent[:len(candidate_indent) - len(searched_indent)]
            break
        if not extra:
            continue

        for searched, candidate in zip(search_lines, candidate_lines, strict=True):
            searched_body = without_ending(searched)
            if not searched_body.strip(" \t"):
                if candidate.strip(" \t"):
                    break
            elif candidate != extra + searched_body:
                break
        else:
            matches.append((offsets[start], offsets[start + len(search_lines)], extra))
    return matches


def _indentation_description(extra: str) -> str:
    """Describe the extra indentation in an ambiguity location."""
    if extra and set(extra) == {" "}:
        count, unit = len(extra), "space"
    elif extra and set(extra) == {"\t"}:
        count, unit = len(extra), "tab"
    else:
        count, unit = len(extra.expandtabs(8)), "space"

    suffix = "" if count == 1 else "s"
    return f"{count} {unit}{suffix}"


def _apply_indented_replacements(
    text: str,
    matches: list[tuple[int, int, str]],
    replacement_text: str,
) -> str:
    """Apply replacements to matches that share a common indentation prefix."""
    extra = matches[0][2]
    for start, end, _ in reversed(matches):
        replacement = "".join(
            (extra if line.strip(" \t\r\n") else "") + line
            for line in replacement_text.splitlines(keepends=True)
        )
        replacement = _replacement_with_line_ending(text[start:end], replacement)
        text = text[:start] + replacement + text[end:]
    return text


def _indented_match_locations(
    text: str,
    matches: list[tuple[int, int, str]],
) -> list[str]:
    """Describe indented matches by line and their enclosing scope."""
    scopes: list[tuple[int, int, tuple[str, ...]]] = []
    scope_info_available = False
    try:
        tree = ast.parse(text)
        scope_info_available = True
        pending = [(child, ()) for child in reversed(_statement_children(tree))]
        while pending:
            node, parents = pending.pop()
            scope_path = parents
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                scope_path = (*parents, node.name)
                scopes.append(
                    (_definition_start_line(node), node.end_lineno or node.lineno, scope_path)
                )
            pending.extend(
                (child, scope_path)
                for child in reversed(_statement_children(node))
            )
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        scopes = []

    locations: list[str] = []
    for start, _, extra in matches:
        line = text.count("\n", 0, start) + 1
        enclosing = [scope for scope in scopes if scope[0] <= line <= scope[1]]
        deepest = max(enclosing, key=lambda scope: len(scope[2]), default=None)
        where = (
            f", in {'.'.join(deepest[2])}"
            if deepest is not None
            else ", at module level" if scope_info_available else ""
        )
        locations.append(
            f"  line {line}{where}, indented {_indentation_description(extra)}\n"
        )
    return locations


def _apply_one_block(
    text: str,
    block: SearchReplaceBlock,
    label: str,
    fuzzy_threshold: float,
) -> str:
    """Return `text` with `block` applied once. Exact unique match wins;
    no exact match falls back to a fuzzy window. Raises `PatchError` on
    ambiguity or no acceptable match."""
    if block.all_matches:
        full_scope: str | None = None
        if block.scope is not None:
            ranges, full_scope = _scope_ranges(text, block.scope, label)
            positions = _positions_in_ranges(text, block.search, ranges)
        else:
            ranges = [(0, len(text))]
            positions = _positions_in_ranges(text, block.search, ranges)

        if positions:
            for position in reversed(positions):
                text = text[:position] + block.replace + text[position + len(block.search):]
            return text

        indented: list[tuple[int, int, str]] = []
        for range_start, range_end in ranges:
            indented.extend(
                (range_start + start, range_start + end, extra)
                for start, end, extra in _indented_matches(
                    text[range_start:range_end], block.search,
                )
            )

        if indented:
            indentations = {extra for _, _, extra in indented}
            if len(indentations) > 1:
                locations = _indented_match_locations(text, indented)
                raise PatchError(
                    f"{label}: SEARCH text after '### ALL' is not in the file as written, but matches once "
                    f"indented at {len(indentations)} different indentations -- '### ALL' changes matches at "
                    f"one indentation only; use one block per indentation:\n"
                    f"{''.join(locations)}{block.search}"
                )

            return _apply_indented_replacements(text, indented, block.replace)

        scope_description = f" in {full_scope}" if full_scope is not None else ""
        raise PatchError(
            f"{label}: SEARCH text after '### ALL' not found exactly{scope_description} ('### ALL' "
            f"never matches fuzzily). Copy the SEARCH text verbatim from the "
            f"current file. SEARCH was:\n{block.search}"
        )

    if block.scope is not None:
        return _apply_scoped_block(text, block, label, fuzzy_threshold)

    count = text.count(block.search)
    if count > 1:
        raise _ambiguous_error(block, label, count, text)
    if count == 1:
        return text.replace(block.search, block.replace, 1)

    indented_matches = _indented_matches(text, block.search)
    if len(indented_matches) > 1:
        locations = _indented_match_locations(text, indented_matches)
        every_location_has_scope = all(", in " in location for location in locations)
        scope_guidance = (
            "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n"
            if every_location_has_scope
            else ""
        )

        raise PatchError(
            f"{label}: SEARCH text is not in the file as written, but matches "
            f"{len(indented_matches)} locations once indented (ambiguous) "
            f"-- copy it with the file's indentation and enough context to match once:\n"
            f"{''.join(locations)}{scope_guidance}{block.search}"
        )
    if indented_matches:
        return _apply_indented_replacements(text, indented_matches, block.replace)

    start, end, ratio = _best_fuzzy_match(text, block.search)
    if start is None or ratio < fuzzy_threshold:
        raise _not_found_error(block, label, ratio, fuzzy_threshold, text)
    replacement = _shift_fuzzy_replacement(block.search, text[start:end], block.replace)
    replacement = _replacement_with_line_ending(text[start:end], replacement)
    return text[:start] + replacement + text[end:]


def _ambiguous_error(block: SearchReplaceBlock, label: str, count: int, text: str) -> PatchError:
    # Where each match is, so a retry can add context that picks out one
    # instead of guessing again.
    locations = _ambiguous_locations(text, block.search)
    guidance = (
        "Include a line that only the intended location has, such as its enclosing def line.\n"
        "Or put '### IN: <name>' (a name from the list above) on the line before <<<<<<< SEARCH to search only inside that def or class.\n"
        "Or, if every match should change the same way, put '### ALL' on the line before <<<<<<< SEARCH instead.\n"
    )
    message = (
        f"{label}: SEARCH text matches {count} locations "
        f"in the file (ambiguous) -- narrow it with more surrounding "
        f"context so it matches exactly once:\n"
        f"{locations}{guidance}{block.search}"
    )
    return PatchError(message)


def _ambiguous_locations(
    text: str,
    search: str,
    *,
    ranges: list[tuple[int, int]] | None = None,
    outside: bool = False,
    crossing: bool = False,
) -> str:
    """Describe exact matches by source line and enclosing scope."""
    scopes: list[tuple[int, int, tuple[str, ...]]] = []

    scope_info_available = True
    try:
        tree = ast.parse(text)
        pending = [(child, ()) for child in reversed(_statement_children(tree))]
        while pending:
            node, parents = pending.pop()
            scope_path = parents
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                scope_path = (*parents, node.name)
                scopes.append((_definition_start_line(node), node.end_lineno or node.lineno, scope_path))
            pending.extend(
                (child, scope_path)
                for child in reversed(_statement_children(node))
            )
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        # A source that cannot be parsed has no reliable scope information.
        scope_info_available = False

    locations: list[str] = []
    position = 0
    while True:
        position = text.find(search, position)
        if position < 0:
            break
        if ranges is not None:
            starts_inside = any(start <= position < end for start, end in ranges)
            wholly_inside = any(
                start <= position and position + len(search) <= end
                for start, end in ranges
            )
            runs_past = any(
                start <= position < end and position + len(search) > end
                for start, end in ranges
            )
            if crossing:
                if not runs_past:
                    position += max(1, len(search))
                    continue
            elif outside:
                if starts_inside:
                    position += max(1, len(search))
                    continue
            elif not wholly_inside:
                position += max(1, len(search))
                continue
        line = text.count("\n", 0, position) + 1
        enclosing_scopes = [
            scope for scope in scopes if scope[0] <= line <= scope[1]
        ]
        deepest_scope = max(
            enclosing_scopes, key=lambda scope: len(scope[2]), default=None
        )
        qualified = deepest_scope[2] if deepest_scope is not None else ()
        if qualified:
            locations.append(f"  line {line}, in {'.'.join(qualified)}\n")
        elif scope_info_available:
            locations.append(f"  line {line}, at module level\n")
        else:
            locations.append(f"  line {line}\n")
        position += max(1, len(search))
    return "".join(locations)


def _not_found_error(
    block: SearchReplaceBlock,
    label: str,
    ratio: float,
    fuzzy_threshold: float,
    source: str,
) -> PatchError:
    message = (
        f"{label}: SEARCH text not found in the current "
        f"file, even fuzzily (best match ratio "
        f"{ratio:.2f} < {fuzzy_threshold}). Copy the SEARCH text "
        f"verbatim from the current file. SEARCH was:\n{block.search}"
    )
    if _is_outline_search(source, block.search):
        message += (
            "\nThat SEARCH text is the file's outline from the prompt, not lines of "
            "the file: copy the SEARCH text from the module itself."
        )
    return PatchError(message)


# --- Python validation ----------------------------------------------------


def _protected_shape_violation(patched: str, protected_shape: ProtectedShape | None) -> str | None:
    """None if `protected_shape` is absent or `patched` preserves every
    symbol it records; otherwise one combined error message naming every
    violation. A `patched` that fails to `ast.parse` is never passed here --
    callers only call this after the existing syntax check succeeds."""
    if protected_shape is None:
        return None
    violations = diff_protected_shapes(protected_shape, extract_protected_shape(patched))
    if not violations:
        return None
    return _PROTECTED_PREFIX + "; ".join(violations)


def _python_error(source: str, protected_shape: ProtectedShape | None) -> str | None:
    """None if `source` parses and preserves `protected_shape`; otherwise the
    error message. Shared by single-file and multi-file validation."""
    try:
        ast.parse(source)
    except SyntaxError as exc:
        return f"patched module has a syntax error: {exc}"
    except (ValueError, RecursionError, MemoryError):
        return "patched module has a syntax error"
    return _protected_shape_violation(source, protected_shape)


# --- Single-file entry point ----------------------------------------------


def apply_patch(
    original: str,
    patch_text: str,
    *,
    validate_python: bool = True,
    fuzzy_threshold: float = 0.85,
    protected_shape: ProtectedShape | None = None,
) -> PatchResult:
    """Parse `patch_text` for SEARCH/REPLACE blocks, apply them to
    `original`, and (by default) reject the result immediately with
    `ast.parse` if it isn't valid Python -- before any sandbox involvement.
    Never raises; failures come back as `PatchResult(success=False, error=...)`.

    `protected_shape`, when given (only for a module pre-seeded by
    `module_contract_scaffold.scaffold_module`), additionally rejects a
    patch that changes or removes any symbol it records -- a method/function
    signature, a dataclass field, a class's bases/decorators, a constant, or
    a type alias. The LLM may still fill in bodies freely and add entirely
    new symbols; this only locks what was already there. A non-abort error
    (same as a syntax-error rejection), so it flows into the normal
    retry-with-feedback loop rather than aborting the cycle.
    """
    try:
        blocks = parse_search_replace_blocks(patch_text)
        patched = apply_search_replace_blocks(original, blocks, fuzzy_threshold=fuzzy_threshold)
    except PatchError as exc:
        return PatchResult(success=False, error=str(exc))

    if validate_python:
        error = _python_error(patched, protected_shape)
        if error is not None:
            return PatchResult(success=False, error=error)

    return PatchResult(success=True, code=patched, blocks_applied=len(blocks))


# --- Multi-file parsing ---------------------------------------------------


def _preamble(patch_text: str) -> str:
    """The text before the first '### FILE:' marker (all of it when there
    is no marker)."""
    marker = _FILE_MARKER_RE.search(patch_text)
    return patch_text if marker is None else patch_text[:marker.start()]


def parse_multi_file_blocks(text: str) -> dict[str, list[SearchReplaceBlock]]:
    """Split `text` on '### FILE: <name>' marker lines and parse each
    section's SEARCH/REPLACE blocks. A filename referenced by more than one
    marker has its sections' blocks concatenated in encounter order (all
    applied to that one file). Empty when no marker is found."""
    markers = list(_FILE_MARKER_RE.finditer(text))
    # Each section runs from its marker's end to the next marker's start
    # (or end of text for the last one).
    section_ends = [*(m.start() for m in markers[1:]), len(text)]

    result: dict[str, list[SearchReplaceBlock]] = {}
    # strict=False: with no markers, section_ends is [len(text)] and the
    # trailing entry must be dropped.
    for marker, end in zip(markers, section_ends, strict=False):
        section = text[marker.end():end]
        result.setdefault(marker.group(1), []).extend(parse_search_replace_blocks(section))
    return result


def _attach_default_file_blocks(
    preamble_blocks: list[SearchReplaceBlock],
    by_file: dict[str, list[SearchReplaceBlock]],
    default_file: str,
) -> dict[str, list[SearchReplaceBlock]]:
    """Unmarked (preamble) blocks belong to `default_file` and are placed
    first so they apply before that file's marked sections. Returns
    `by_file` unchanged when there are none."""
    if not preamble_blocks:
        return by_file
    result = {default_file: preamble_blocks + by_file.get(default_file, [])}
    result.update((k, v) for k, v in by_file.items() if k != default_file)
    return result


def _resolve_target(name: str, files: dict[str, str]) -> str:
    """`name` itself when it is a key of `files`; otherwise the unique key
    whose basename is `name`. Anything else is returned unchanged so the
    unknown-target error still reports it."""
    if name in files:
        return name
    candidates = _basename_matches(name, files)
    return candidates[0] if len(candidates) == 1 else name


def _resolve_basename_markers(
    by_file: dict[str, list[SearchReplaceBlock]],
    files: dict[str, str],
) -> dict[str, list[SearchReplaceBlock]]:
    """Map a '### FILE:' marker that names a file by basename onto the unique
    full key in `files` with that basename. Markers already present in `files`,
    or matching zero or several keys, are left unchanged so the unknown-target
    error still reports them."""
    resolved: dict[str, list[SearchReplaceBlock]] = {}
    for name, blocks in by_file.items():
        resolved.setdefault(_resolve_target(name, files), []).extend(blocks)
    return resolved


def _plan_edits(
    files: dict[str, str],
    patch_text: str,
    default_file: str | None,
) -> tuple[dict[str, list[SearchReplaceBlock]] | None, str | None]:
    """Resolve `patch_text` into per-file block lists. Returns `(by_file, None)`
    on success or `(None, error)` when the patch cannot be routed to the
    target set."""
    preamble_blocks = parse_search_replace_blocks(_preamble(patch_text))

    if default_file is not None and default_file not in files and preamble_blocks:
        return None, _missing_default_file_error(default_file, files)

    by_file = _resolve_basename_markers(parse_multi_file_blocks(patch_text), files)
    if default_file is not None:
        by_file = _attach_default_file_blocks(preamble_blocks, by_file, default_file)
    if not by_file:
        return None, _NO_FILE_SECTIONS_ERROR

    error = _unknown_targets_error(by_file, files)
    if error is not None:
        return None, error
    return by_file, None


# --- Multi-file validation and application --------------------------------


def _ambiguity_detail(name: str, files: dict[str, str]) -> str | None:
    """'<name> is ambiguous, matches: ...' when `name` names several files
    by basename, otherwise None."""
    candidates = _basename_matches(name, files)
    if len(candidates) <= 1:
        return None
    return f"{name} is ambiguous, matches: {', '.join(candidates)}"


def _unknown_targets_error(
    by_file: dict[str, list[SearchReplaceBlock]],
    files: dict[str, str],
) -> str | None:
    """Error naming every referenced file absent from `files`, or None.
    Ambiguous basename markers also list every candidate full key."""
    unknown = sorted(set(by_file) - set(files))
    if not unknown:
        return None

    details = [d for name in unknown if (d := _ambiguity_detail(name, files)) is not None]
    suffix = f"; {'; '.join(details)}" if details else ""
    return (
        f"patch referenced file(s) not in the target set: {', '.join(unknown)} "
        f"(expected one of: {_expected(files)}){suffix}"
    )


def _missing_default_file_error(default_file: str, files: dict[str, str]) -> str:
    """Error for unmarked (preamble) blocks whose `default_file` is not in
    the target set. Returned rather than silently dropping those blocks."""
    return (
        f"default_file {default_file!r} is not in the target set "
        f"(expected one of: {_expected(files)})"
    )


def _apply_all_files(
    files: dict[str, str],
    by_file: dict[str, list[SearchReplaceBlock]],
    fuzzy_threshold: float,
) -> dict[str, str]:
    """Apply every file's blocks and return the full patched mapping.
    Raises `PatchError` prefixed with the failing filename on the first
    file whose blocks do not apply."""
    patched: dict[str, str] = dict(files)
    for filename, blocks in by_file.items():
        try:
            patched[filename] = apply_search_replace_blocks(
                files[filename], blocks, fuzzy_threshold=fuzzy_threshold,
            )
        except PatchError as exc:
            raise PatchError(f"{filename}: {exc}") from exc
    return patched


def _validate_python_files(
    patched: dict[str, str],
    filenames: list[str],
    protected_shapes: dict[str, ProtectedShape] | None,
) -> str | None:
    """First error (prefixed with its filename) among the `.py` files in
    `filenames`, or None when all of them pass."""
    shapes = protected_shapes or {}
    for filename in filenames:
        if not filename.endswith(".py"):
            continue
        error = _python_error(patched[filename], shapes.get(filename))
        if error is not None:
            return f"{filename}: {error}"
    return None


# --- Multi-file entry point -----------------------------------------------


def apply_multi_file_patch(
    files: dict[str, str],
    patch_text: str,
    *,
    validate_python: bool = True,
    fuzzy_threshold: float = 0.85,
    protected_shapes: dict[str, ProtectedShape] | None = None,
    default_file: str | None = None,
) -> MultiFilePatchResult:
    """Coordinated edit across multiple files in one response.

    `files` maps filename -> current content for every file the edit is
    allowed to touch, keyed exactly as the model must reference them in
    '### FILE: <name>' markers. All-or-nothing: if any referenced file's
    blocks fail to apply, or any patched .py file fails to parse, nothing is
    considered patched -- a coordinated edit that only partially lands is
    not a success. Never raises; failures come back as
    MultiFilePatchResult(success=False, error=...).

    `default_file`, when given, receives any SEARCH/REPLACE blocks that
    appear before the first '### FILE:' marker. If `default_file` is not in
    `files` and such unmarked blocks exist, the patch is rejected with an
    error naming `default_file` rather than silently dropping those blocks.
    Prose without any SEARCH/REPLACE blocks never becomes a successful patch.

    `protected_shapes`, when given, maps a subset of `files`' filenames to
    the `ProtectedShape` that filename's pre-seeded scaffold must keep --
    see `apply_patch`'s own `protected_shape` parameter. A filename absent
    from `protected_shapes` is never checked.
    """
    by_file, error = _plan_edits(files, patch_text, default_file)
    if error is not None or by_file is None:
        return _fail(error or _NO_FILE_SECTIONS_ERROR)

    try:
        patched = _apply_all_files(files, by_file, fuzzy_threshold)
    except PatchError as exc:
        return _fail(str(exc))

    if validate_python:
        error = _validate_python_files(patched, list(by_file), protected_shapes)
        if error is not None:
            return _fail(error)

    blocks_applied = sum(len(blocks) for blocks in by_file.values())
    return MultiFilePatchResult(success=True, patched=patched, blocks_applied=blocks_applied)


# --- Fuzzy matching -------------------------------------------------------


def _replacement_with_line_ending(matched: str, replacement: str) -> str:
    """Keep the matched text's trailing line ending when adding a replacement."""
    line_ending = "\r\n" if matched.endswith("\r\n") else "\n" if matched.endswith("\n") else ""
    if replacement and line_ending and not replacement.endswith(("\n", "\r")):
        return replacement + line_ending
    return replacement


def _shift_fuzzy_replacement(search: str, matched: str, replacement: str) -> str:
    """Return a fuzzy replacement shifted by the match's indentation difference."""
    search_lines = search.splitlines()
    matched_lines = matched.splitlines()
    difference = ""
    increase = True

    for searched, candidate in zip(search_lines, matched_lines, strict=False):
        if not searched.strip(" \t") or not candidate.strip(" \t"):
            continue
        search_indent = searched[:len(searched) - len(searched.lstrip(" \t"))]
        matched_indent = candidate[:len(candidate) - len(candidate.lstrip(" \t"))]
        if matched_indent.startswith(search_indent):
            difference = matched_indent[len(search_indent):]
        elif search_indent.startswith(matched_indent):
            difference = search_indent[len(matched_indent):]
            increase = False
        break

    if not difference:
        return replacement

    shifted = []
    for line in replacement.splitlines(keepends=True):
        if not line.strip(" \t\r\n"):
            shifted.append(line)
            continue
        if increase:
            shifted.append(difference + line)
            continue
        indent = line[:len(line) - len(line.lstrip(" \t"))]
        shifted.append(line[len(difference):] if indent.startswith(difference) else line)
    return "".join(shifted)


def _window_ratio(candidate: str, search: str) -> float:
    return difflib.SequenceMatcher(None, candidate, search).ratio()


def _best_fuzzy_match(text: str, search: str) -> tuple[int | None, int | None, float]:
    """Best-matching contiguous line-window of `text` (same line count as
    `search`) by `difflib.SequenceMatcher` ratio, as (char_start, char_end,
    ratio). Ties go to the earliest window. (None, None, 0.0) when
    `text`/`search` is empty, too short, or no window scores above zero."""
    search_lines = search.splitlines()
    text_lines = text.splitlines(keepends=True)
    window = len(search_lines)
    if not window or len(text_lines) < window:
        return None, None, 0.0

    offsets = [0, *accumulate(len(line) for line in text_lines)]

    best_start: int | None = None
    best_ratio = 0.0
    for start in range(len(text_lines) - window + 1):
        candidate = "".join(text_lines[start:start + window]).rstrip("\n")
        ratio = _window_ratio(candidate, search)
        # Strict '>' keeps the earliest window on ties.
        if ratio > best_ratio:
            best_start, best_ratio = start, ratio

    if best_start is None:
        return None, None, 0.0
    return offsets[best_start], offsets[best_start + window], best_ratio
