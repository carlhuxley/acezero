# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
GherkinFeatureBridge — parses a Gherkin .feature file into a FeatureSpec
that PolyglotTDDRunner.run_from_feature() can consume directly.

Keeps parsing simple (no external Gherkin library): reads the Feature: title,
collects Scenario names and their Given/When/Then/And/But steps, attaches
each doc string to the step before it, and expands each Scenario Outline into
one scenario per Examples row.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ScenarioSpec:
    """One Gherkin scenario with its step lines."""

    name: str
    steps: list[str] = field(default_factory=list)


@dataclass
class FeatureSpec:
    """Parsed representation of a Gherkin .feature file."""

    title: str
    scenarios: list[ScenarioSpec] = field(default_factory=list)
    # Other feature-file stems this one must be built after, from a
    # `@depends_on(auth, db)` tag above `Feature:`. Used by `ace tdd` to
    # order a directory of features (topological sort).
    depends_on: list[str] = field(default_factory=list)

    def as_requirement(self) -> str:
        """Return a single string suitable for use as feature_requirement."""
        if not self.scenarios:
            return self.title
        parts = ", ".join(
            f"{s.name} ({len(s.steps)} steps)" for s in self.scenarios
        )
        return f"{self.title}. Scenarios: {parts}"


_STEP_RE = re.compile(r"^(Given|When|Then|And|But)\s", re.IGNORECASE)
_SCENARIO_RE = re.compile(
    r"^Scenario(?:\s+(?:Outline|Template))?:\s*(.+)$", re.IGNORECASE
)
_FEATURE_RE = re.compile(r"^Feature:\s*(.+)$", re.IGNORECASE)
_OUTLINE_RE = re.compile(r"^Scenario\s+(?:Outline|Template):", re.IGNORECASE)
_EXAMPLES_RE = re.compile(r"^(?:Examples|Scenarios):", re.IGNORECASE)
# `@depends_on(auth, db)` — repeatable; contents are feature-file stems.
_DEPENDS_ON_RE = re.compile(r"@depends_on\(([^)]*)\)", re.IGNORECASE)


def _split_table_row(stripped: str) -> list[str]:
    """Split a `| a | b |` table row into trimmed cell values.

    An escaped pipe (backslash followed by a pipe) is part of the cell and is
    unescaped to a plain pipe. Every other backslash sequence, such as a
    backslash followed by n, is kept literally.
    """
    inner = stripped.strip()
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(inner):
        if inner.startswith("\\|", i):
            # Escaped pipe: literal `|` inside the cell.
            buf.append("|")
            i += 2
        elif inner[i] == "|":
            # Unescaped pipe: cell boundary.
            cells.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(inner[i])
            i += 1

    # A trailing unescaped pipe closes the row; otherwise the last cell is open.
    ends_with_separator = inner.endswith("|") and not inner.endswith("\\|")
    if not ends_with_separator:
        cells.append("".join(buf))

    # A leading pipe produces an empty cell before the first real one.
    if inner.startswith("|") and cells:
        cells = cells[1:]
    return [cell.strip() for cell in cells]


def _doc_string_line(line: str, indent: int) -> str:
    """Return a doc string content line with the opening delimiter's indent removed.

    If the line is indented less than the opening delimiter, all of its
    leading whitespace is stripped instead. Escaped delimiters are unescaped.
    """
    if line[:indent].strip() == "":
        content = line[indent:]
    else:
        content = line.lstrip()
    return content.replace('\\"\\"\\"', '"""').replace("\\`\\`\\`", "```")


def _attach_doc_string(scenario: ScenarioSpec | None, doc_lines: list[str]) -> None:
    """Append doc string lines to the scenario's most recent step, if any."""
    if scenario is not None and scenario.steps and doc_lines:
        scenario.steps[-1] = scenario.steps[-1] + "\n" + "\n".join(doc_lines)


def _substitute_placeholders(step: str, row: dict[str, str]) -> str:
    """Replace each `<key>` placeholder in step with its value from row."""
    for key, value in row.items():
        step = step.replace(f"<{key}>", value)
    return step


def _example_row(
    header: list[str],
    cells: list[str],
    outline_name: str,
    line_no: int,
    feature_path: Path,
) -> dict[str, str]:
    """Map an Examples row's cells onto the header, rejecting width mismatches."""
    if len(cells) != len(header):
        raise ValueError(
            f"Examples row in Scenario Outline '{outline_name}' "
            f"has {len(cells)} cells but header has "
            f"{len(header)} at line {line_no} of {feature_path}"
        )
    return dict(zip(header, cells, strict=True))


def _expand_scenario(
    scenario: ScenarioSpec,
    is_outline: bool,
    rows: list[dict[str, str]],
) -> list[ScenarioSpec]:
    """Expand a Scenario Outline into one ScenarioSpec per Examples row."""
    if not is_outline or not rows:
        return [scenario]
    expanded: list[ScenarioSpec] = []
    for index, row in enumerate(rows, 1):
        steps = [_substitute_placeholders(step, row) for step in scenario.steps]
        expanded.append(
            ScenarioSpec(name=f"{scenario.name} [example {index}]", steps=steps)
        )
    return expanded


def _parse_depends_on(lines: list[str]) -> list[str]:
    """Collect `@depends_on(...)` stems from the tag lines above `Feature:`.

    Order-preserving, de-duplicated. Tags after `Feature:` are ignored — a
    feature's build-order dependencies belong at the top of the file.
    """
    seen: dict[str, None] = {}
    for line in lines:
        stripped = line.strip()
        if _FEATURE_RE.match(stripped):
            break
        for match in _DEPENDS_ON_RE.finditer(stripped):
            for name in match.group(1).split(","):
                name = name.strip()
                if name:
                    seen.setdefault(name, None)
    return list(seen)


def parse_depends_on(feature_path: Path) -> list[str]:
    """Read only the `@depends_on(...)` stems from a .feature file (no full parse)."""
    lines = Path(feature_path).read_text(encoding="utf-8").splitlines()
    return _parse_depends_on(lines)


class GherkinFeatureBridge:
    """Parses a Gherkin .feature file into a FeatureSpec."""

    @staticmethod
    def parse(feature_path: Path) -> FeatureSpec:
        """
        Parse feature_path and return a FeatureSpec.

        Raises:
            ValueError: if no Feature: line is found.
        """
        lines = Path(feature_path).read_text(encoding="utf-8").splitlines()

        title: str | None = None
        scenarios: list[ScenarioSpec] = []
        current: ScenarioSpec | None = None
        is_outline = False
        in_examples = False
        header: list[str] | None = None
        rows: list[dict[str, str]] = []
        in_doc = False
        doc_delim = ""
        doc_indent = 0
        doc_start = 0
        doc_lines: list[str] = []

        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()

            if in_doc:
                if stripped == doc_delim:
                    _attach_doc_string(current, doc_lines)
                    in_doc = False
                    doc_lines = []
                    continue
                doc_lines.append(_doc_string_line(line, doc_indent))
                continue

            if stripped.startswith('"""') or stripped.startswith("```"):
                in_doc = True
                doc_delim = stripped[:3]
                doc_indent = len(line) - len(line.lstrip())
                doc_start = line_no
                doc_lines = []
                continue

            m = _FEATURE_RE.match(stripped)
            if m:
                title = m.group(1).strip()
                continue

            m = _SCENARIO_RE.match(stripped)
            if m:
                if current is not None:
                    scenarios.extend(_expand_scenario(current, is_outline, rows))
                current = ScenarioSpec(name=m.group(1).strip())
                is_outline = bool(_OUTLINE_RE.match(stripped))
                in_examples = False
                header = None
                rows = []
                continue

            if current is not None and is_outline and _EXAMPLES_RE.match(stripped):
                in_examples = True
                header = None
                continue

            if in_examples and stripped.startswith("|"):
                cells = _split_table_row(stripped)
                if header is None:
                    header = cells
                else:
                    outline_name = current.name if current is not None else "?"
                    rows.append(
                        _example_row(
                            header, cells, outline_name, line_no, feature_path
                        )
                    )
                continue

            if current is not None and _STEP_RE.match(stripped):
                current.steps.append(stripped)

        if in_doc:
            raise ValueError(
                f"Unterminated doc string opened with {doc_delim} "
                f"at line {doc_start} of {feature_path}"
            )

        if current is not None:
            scenarios.extend(_expand_scenario(current, is_outline, rows))

        if title is None:
            raise ValueError(
                f"No 'Feature:' line found in {feature_path}"
            )

        return FeatureSpec(
            title=title,
            scenarios=scenarios,
            depends_on=_parse_depends_on(lines),
        )
