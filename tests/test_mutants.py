# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_line_mutants_price_guard_lists_mutations_in_column_order():
    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert [
        (mutant["line"], mutant["description"])
        for mutant in line_mutants(after, {3})
    ] == [
        (3, "`<=` -> `>`"),
        (3, "`or` -> `and`"),
        (3, "`0` -> `1`"),
        (3, "`not` removed"),
    ]


def test_line_mutants_leave_docstrings_and_none_returns_unchanged():
    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert line_mutants(after, {2}) == []
    assert line_mutants("def f():\n    return None\n", {2}) == []
    assert line_mutants("def f():\n    return\n", {2}) == []


def test_line_mutants_limit_uses_round_robin_category_order():
    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert [
        (mutant["line"], mutant["description"])
        for mutant in line_mutants(after, {3, 6}, limit=4)
    ] == [
        (3, "`<=` -> `>`"),
        (6, "`>=` -> `<`"),
        (3, "`or` -> `and`"),
        (6, "`and` -> `or`"),
    ]


def test_line_mutants_emit_the_whole_module_for_one_comparison_change():
    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert line_mutants(after, {3}, limit=1)[0]["source"] == (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty > 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )


def test_line_mutants_all_sources_parse_for_every_module_line():
    import ast

    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    for mutant in line_mutants(after, set(range(1, 9)), limit=50):
        ast.parse(mutant["source"])


def test_line_mutants_reject_invalid_source_and_nonpositive_limit():
    import pytest

    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert line_mutants("def f(:\n", {1}) == []
    with pytest.raises(ValueError):
        line_mutants(after, {3}, limit=0)


def test_line_mutants_default_result_is_deterministic_for_multiple_lines():
    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert line_mutants(after, {3, 6}) == line_mutants(after, {3, 6})


def test_mutation_report_formats_survivors_and_empty_input():
    from acezero.utils.mutants import mutation_report

    assert mutation_report(
        "acezero/x.py",
        [
            {"line": 3, "description": "`<=` -> `>`"},
            {"line": 8, "description": "return value -> `None`"},
        ],
    ) == (
        "acezero/x.py:3: `<=` -> `>` survived\n"
        "acezero/x.py:8: return value -> `None` survived"
    )
    assert mutation_report("acezero/x.py", []) == ""


def test_changed_lines_marks_new_module_and_no_lines_when_unchanged():
    from acezero.utils.mutants import changed_lines

    AFTER = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert changed_lines("", AFTER) == frozenset(range(1, 9))
    assert changed_lines(AFTER, AFTER) == frozenset()


def test_line_mutants_return_boolean_and_integer_categories_in_round_robin_order():
    from acezero.utils.mutants import line_mutants

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )

    assert [
        (mutant["line"], mutant["description"])
        for mutant in line_mutants(after, {1, 4, 8})
    ] == [
        (1, "`False` -> `True`"),
        (4, "return value -> `None`"),
        (8, "return value -> `None`"),
        (4, "`0` -> `1`"),
    ]


def test_changed_lines_reports_only_the_line_that_changed():
    # Hand-written: the build's three tries at this scenario failed the
    # cognitive trace gate (missing <cognitive_trace> block).
    from acezero.utils.mutants import changed_lines

    after = (
        "def price(qty, member=False):\n"
        '    """Price for qty items."""\n'
        "    if qty <= 0 or not member:\n"
        "        return 0\n"
        "    total = qty * 2\n"
        "    if total >= 100 and member:\n"
        "        total -= 5\n"
        "    return total\n"
    )
    before = after.replace("    if total >= 100 and member:\n", "    if total > 100:\n")

    assert changed_lines(before, after) == frozenset({6})
