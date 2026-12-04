# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Regression: generated code that itself contains a markdown fence string
must be extracted whole.

Reproduced live (in an ace tdd run): a RED test asserted
`assert "```python" in prompt`. Every extractor ended the code block at the
first ``` anywhere in the reply, so the test file was cut mid-string and
RED aborted twice with "unterminated string literal (line 35)". A closing
fence is a line of its own.
"""
import pytest

from acezero.agents.go_language_pod import _extract_code as go_extract_code
from acezero.agents.simulation_pod import _extract_code as sim_extract_code
from acezero.agents.typescript_worker_agent import _extract_code as ts_extract_code
from acezero.agents.worker_agent import _extract_code as python_extract_code
from acezero.utils.code_extraction import extract_code

_PY = 'def test_map_heading(prompt):\n    assert "```python" in prompt\n    assert "```" in prompt\n    assert prompt.endswith("```")'
_GO = 'package pulse\n\nconst Fence = "```go"'
_TS = 'export const fence = "```ts";'


@pytest.mark.parametrize("extract", [extract_code, python_extract_code, sim_extract_code])
def test_python_code_with_fence_literals_is_kept_whole(extract):
    reply = f"Here is the test:\n\n```python\n{_PY}\n```\n\nDone."
    assert extract(reply) == _PY


def test_go_code_with_fence_literal_is_kept_whole():
    assert go_extract_code(f"```go\n{_GO}\n```") == _GO


def test_ts_code_with_fence_literal_is_kept_whole():
    assert ts_extract_code(f"```typescript\n{_TS}\n```") == _TS


def test_closing_fence_may_carry_trailing_whitespace():
    assert extract_code("```python\nx = 1\n```  \n") == "x = 1"
    assert python_extract_code("```python\nx = 1\n```  \n") == "x = 1"
