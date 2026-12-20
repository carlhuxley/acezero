# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Extract Python code from LLM responses."""
import ast
import re

_PYTHON_CODE_START = re.compile(
    r"^(import\s|from\s\S+\simport\s|def\s|class\s|async def\s|@\w)", re.MULTILINE
)
_CLOSING_FENCE = re.compile(r"^[ \t]*```[ \t]*\r?$", re.MULTILINE)


def _fence_body(response: str, start: int) -> str:
    """Given the index right after an opening ``` (and before its language
    tag, if any), skip past a bare tag line -- e.g. "python", "code", or
    nothing at all -- and return everything up to the next ```, or to the
    end of the response if the fence is never closed.
    """
    newline = response.find("\n", start)
    if newline != -1:
        tag = response[start:newline].strip()
        if not tag or tag.isidentifier():
            start = newline + 1
    # The closing fence is a line of its own: generated code may contain
    # ``` inside a string (a test asserting a prompt's fence).
    close = _CLOSING_FENCE.search(response, start)
    body = response[start:close.start()] if close else response[start:]
    return body.strip()


def extract_code(response: str) -> str:
    """Strip markdown fences from an LLM response and return bare Python code.

    Prefers a fence explicitly tagged ```python if one exists anywhere,
    even when an untagged or differently-tagged fence appears earlier
    (e.g. a pseudocode sketch before the real answer). A tag other than
    "python" must never leak into the extracted source as a stray first
    line -- reproduced live as ```code producing
    "NameError: name 'code' is not defined" -- and a CRLF-terminated tag
    line must not be missed and leave the original closing ``` embedded
    as a line of "code" further down -- reproduced live as a SyntaxError
    partway through the file. Falls back to scanning for the first line
    that looks like real Python when no fence is present at all, so a
    conversational preamble isn't written into the source file verbatim.
    A reply that is a whole module with no fence is kept whole: dropping
    what comes before the first def or class lost a docstring and its
    constants (features/extract_code_unfenced.feature).
    """
    python_idx = response.find("```python")
    if python_idx != -1:
        return _fence_body(response, python_idx + len("```python"))

    fence_idx = response.find("```")
    if fence_idx != -1:
        return _fence_body(response, fence_idx + 3)

    if _is_whole_module(response):
        return response.strip()

    code_match = _PYTHON_CODE_START.search(response)
    if code_match:
        return response[code_match.start():].strip()

    return response.strip()


def _is_whole_module(response: str) -> bool:
    """True when response parses as Python and opens with code or a module
    docstring, not with a stray expression such as a line of prose."""
    try:
        module = ast.parse(response.strip())
    except SyntaxError:
        return False
    first = module.body[0] if module.body else None
    if not isinstance(first, ast.Expr):
        return True
    return isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
