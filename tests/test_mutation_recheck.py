# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_recheck_plan_finds_survivor_on_moved_line():
    from acezero.utils.mutants import recheck_plan

    plan = recheck_plan(
        "X = 1\n\n\ndef f(a, b):\n    return a == b\n",
        [
            {
                "line": 2,
                "description": "`==` -> `!=`",
                "text": "    return a == b",
            }
        ],
    )

    assert plan[0]["line"] == 5
    assert plan[0]["source"] == "X = 1\n\n\ndef f(a, b):\n    return a != b\n"
    assert plan[0]["description"] == "`==` -> `!=`"
    assert plan[0]["text"] == "    return a == b"


def test_recheck_plan_breaks_equal_distance_ties_with_lower_line():
    from acezero.utils.mutants import recheck_plan

    result = recheck_plan(
        "def f(a, b):\n"
        "    return a == b\n"
        "\n"
        "\n"
        "def g(a, b):\n"
        "    return a == b\n",
        [
            {
                "line": 4,
                "description": "`==` -> `!=`",
                "text": "return a == b",
            }
        ],
    )

    assert result[0]["line"] == 2


def test_recheck_plan_assigns_distinct_mutants_to_duplicate_survivors():
    from acezero.utils.mutants import recheck_plan

    result = recheck_plan(
        "def h(x):\n"
        "    return x > 0 and x < 9 and x != 5\n",
        [
            {
                "line": 2,
                "description": "`and` -> `or`",
                "text": "return x > 0 and x < 9 and x != 5",
            },
            {
                "line": 2,
                "description": "`and` -> `or`",
                "text": "return x > 0 and x < 9 and x != 5",
            },
        ],
    )

    assert len(result) == 2
    assert result[0]["source"] != result[1]["source"]
    assert result[0]["line"] == 2 and result[1]["line"] == 2


def test_recheck_plan_returns_none_for_rewritten_identity_line():
    from acezero.utils.mutants import recheck_plan

    result = recheck_plan(
        "def f(a, b):\n    return a is b\n",
        [
            {
                "line": 2,
                "description": "`==` -> `!=`",
                "text": "return a == b",
            }
        ],
    )

    assert result[0]["line"] is None
    assert result[0]["source"] is None


def test_recheck_plan_returns_empty_list_when_there_are_no_survivors():
    from acezero.utils.mutants import recheck_plan

    assert recheck_plan("X = 1\n", []) == []


def test_recheck_plan_uses_the_nearest_of_two_lines_with_the_same_text():
    from acezero.utils.mutants import recheck_plan

    result = recheck_plan(
        "def f(a, b):\n    return a == b\n\n\ndef g(a, b):\n    return a == b\n",
        [{"line": 5, "description": "`==` -> `!=`", "text": "return a == b"}],
    )

    assert result[0]["line"] == 6


def test_recheck_plan_has_nothing_to_run_when_no_mutant_has_the_description():
    from acezero.utils.mutants import recheck_plan

    result = recheck_plan(
        "def f(a, b):\n    return a == b\n",
        [{"line": 2, "description": "`<` -> `>=`", "text": "return a == b"}],
    )

    assert result[0]["source"] is None
