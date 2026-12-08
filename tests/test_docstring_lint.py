# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_docstring_lint_codes_match_the_complete_ruff_selection():
    import acezero.utils.lint_feedback as lint_feedback

    assert hasattr(lint_feedback, "DOCSTRING_CODES")
    assert lint_feedback.DOCSTRING_CODES == (
        "D100", "D101", "D102", "D103", "D104", "D105", "D106", "D107"
    )


def test_touched_lines_marks_an_appended_method():
    import acezero.utils.lint_feedback as lint_feedback

    assert hasattr(lint_feedback, "touched_lines")
    assert lint_feedback.touched_lines(
        before='class A:\n    """A."""\n\n    def old(self):\n        return 1\n',
        after='class A:\n    """A."""\n\n    def old(self):\n        return 1\n\n    def new(self):\n        return 2\n',
    ) == {6, 7, 8}


def test_touched_lines_marks_definition_when_its_docstring_is_removed():
    import acezero.utils.lint_feedback as lint_feedback

    assert hasattr(lint_feedback, "touched_lines")
    assert lint_feedback.touched_lines(
        before='def f():\n    """Doc."""\n    return 1\n',
        after='def f():\n    return 1\n',
    ) == {1}


def test_touched_lines_marks_line_when_module_docstring_is_removed():
    import acezero.utils.lint_feedback as lint_feedback

    assert lint_feedback.touched_lines(
        before='"""Mod."""\nX = 1\n',
        after='X = 1\n',
    ) == {1}


def test_touched_lines_returns_empty_for_identical_function_source():
    import acezero.utils.lint_feedback as lint_feedback

    assert lint_feedback.touched_lines(
        before="def f():\n    return 1\n",
        after="def f():\n    return 1\n",
    ) == set()


def test_touched_lines_marks_each_line_in_a_new_file():
    import acezero.utils.lint_feedback as lint_feedback

    assert lint_feedback.touched_lines(before="", after="a = 1\nb = 2\n") == {1, 2}


def test_new_file_keeps_only_docstring_findings_in_input_order():
    import acezero.utils.lint_feedback as lint_feedback

    findings = [
        {
            "path": "m.py",
            "line": 3,
            "col": 1,
            "code": "E501",
            "message": "Line too long (99 > 88)",
            "fixable": False,
        },
        {
            "path": "m.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        },
        {
            "path": "m.py",
            "line": 7,
            "col": 1,
            "code": "D102",
            "message": "Missing docstring in public method",
            "fixable": False,
        },
    ]

    assert lint_feedback.new_docstring_findings(
        findings, before=None, after="x = 1\n"
    ) == [
        {
            "path": "m.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        },
        {
            "path": "m.py",
            "line": 7,
            "col": 1,
            "code": "D102",
            "message": "Missing docstring in public method",
            "fixable": False,
        },
    ]


def test_existing_file_reports_only_docstring_findings_on_touched_lines():
    import acezero.utils.lint_feedback as lint_feedback

    findings = [
        {
            "path": "m.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        },
        {
            "path": "m.py",
            "line": 4,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        },
        {
            "path": "m.py",
            "line": 4,
            "col": 1,
            "code": "E501",
            "message": "Line too long (99 > 88)",
            "fixable": False,
        },
    ]

    assert lint_feedback.new_docstring_findings(
        findings,
        before="def old():\n    return 1\n",
        after="def old():\n    return 2\n\ndef new():\n    return 3\n",
    ) == [
        {
            "path": "m.py",
            "line": 4,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]


def test_docstring_removed_by_build_is_reported_at_definition_line():
    import acezero.utils.lint_feedback as lint_feedback

    findings = [
        {
            "path": "m.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]

    assert lint_feedback.new_docstring_findings(
        findings,
        before='def f():\n    """Doc."""\n    return 1\n',
        after="def f():\n    return 1\n",
    ) == [
        {
            "path": "m.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]


def test_untouched_function_with_missing_docstring_produces_no_new_findings():
    import acezero.utils.lint_feedback as lint_feedback

    findings = [
        {
            "path": "m.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]

    assert lint_feedback.new_docstring_findings(
        findings,
        before="def f():\n    return 1\n",
        after="def f():\n    return 1\n",
    ) == []
