# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""IncrementalPlanner's "name | description | test_file | impl_file" line.

The description is the only context RED's test writer gets. It used to be
split on every "|" and each piece stripped, so a description holding a
markdown table lost the spaces around its pipes and its backticks
(features/flow_diagram.feature's component_table: RED pinned
"|Component|Module|Role|" instead of "| Component | Module | Role |").
"""
from acezero.agents.incremental_planner import IncrementalPlanner

_TABLE = '"| Component | Module | Role |\\n| LLM | `(stand-in)` | Checks file \\| one |"'


class _ReplyingLLM:
    provider = "test"
    model = "test"

    def __init__(self, reply):
        self._reply = reply

    def generate(self, prompt, **_kwargs):
        return {"content": self._reply}


def _planner(tmp_path, reply):
    return IncrementalPlanner(_ReplyingLLM(reply), tmp_path / "tests", tmp_path / "src")


def test_scenario_description_keeps_pipes_spacing_and_backticks(tmp_path):
    reply = f"test_table | component_table(components=[]) returns {_TABLE} | tests/test_t.py | src/t.py"

    increment = _planner(tmp_path, reply).next_increment_for_scenario(
        requirement="R", cycle_number=1,
        scenario={"name": "s", "steps": ["Then x"]}, gherkin_context="Feature: R\n",
    )

    assert increment.test_name == "test_table"
    assert increment.description == f"component_table(components=[]) returns {_TABLE}"
    assert increment.test_file.name == "test_t.py"
    assert increment.implementation_file.name == "t.py"


def test_free_description_keeps_pipes_spacing_and_backticks(tmp_path):
    reply = f"**test_table** | `f()` returns {_TABLE} | `tests/test_t.py` | `src/t.py`"

    increment = _planner(tmp_path, reply).next_increment("R", cycle_number=1)

    assert increment.test_name == "test_table"
    assert increment.description == f"`f()` returns {_TABLE}"
    assert increment.test_file.name == "test_t.py"
    assert increment.implementation_file.name == "t.py"


def test_a_line_with_fewer_than_four_fields_is_refused(tmp_path):
    increment = _planner(tmp_path, "test_x | only a description | tests/test_t.py").next_increment_for_scenario(
        requirement="R", cycle_number=1,
        scenario={"name": "s", "steps": ["Then x"]}, gherkin_context="Feature: R\n",
    )

    assert increment is None
