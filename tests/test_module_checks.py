# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import sys

import pytest


def test_reports_undefined_argparse_and_run_in_main():
    from acezero.utils.module_checks import module_check_failures

    source = """def main(argv=None):
    parser = argparse.ArgumentParser()
    args = parser.parse_args(argv)
    return run(args)
"""
    assert module_check_failures(source) == [
        "undefined name 'argparse' at line 2: import it or define it",
        "undefined name 'run' at line 4: import it or define it",
    ]


def test_names_bound_by_module_constructs_are_not_reported():
    from acezero.utils.module_checks import module_check_failures

    source = """import os.path
import json as j
from datetime import datetime, timezone as tz
from typing import TYPE_CHECKING

LIMIT: int = 3
count = 0
count += 1
first, (second, third) = 1, (2, 3)


class Job:
    kind = "daily"


async def fetch(url, /, *parts, timeout=1, **options):
    return url, parts, timeout, options


def run(jobs):
    global count
    total = 0

    def inner():
        nonlocal total
        total += 1

    for job in jobs:
        inner()
    with open(os.path.join("a", "b")) as handle:
        text = handle.read()
    try:
        data = j.loads(text)
    except ValueError as error:
        data = str(error)
    squares = [n * n for n in range(LIMIT) if (half := n // 2)]
    scale = lambda value, factor=2: value * factor
    match data:
        case [head, *rest]:
            pass
        case {"k": value, **others}:
            pass
        case Job(kind=kind) as matched:
            pass
    stale = 1
    del stale
    return datetime.now(tz.utc), Job, fetch, squares, half, scale, head, rest, value, others, kind, matched, TYPE_CHECKING
"""

    assert module_check_failures(source) == []


def test_builtin_and_module_attribute_references_are_not_reported():
    from acezero.utils.module_checks import module_check_failures

    source = """def where():
    print(len(__file__), __name__, __doc__, __builtins__, __annotations__, __path__, __cached__)
    raise ValueError(sorted({1}))
"""
    assert module_check_failures(source) == []


def test_module_level_binding_in_one_function_satisfies_use_in_another():
    from acezero.utils.module_checks import module_check_failures

    source = """def setup():
    helper = 1
    return helper


def use():
    return helper
"""
    assert module_check_failures(source) == []


def test_star_import_suppresses_undefined_names_in_main():
    from acezero.utils.module_checks import module_check_failures

    source = "from schedule_loader import *\n\n\ndef main():\n    return load_schedule(argparse)\n"
    assert module_check_failures(source) == []


def test_entry_main_block_forms_are_recognized():
    from acezero.utils.module_checks import module_check_failures

    source = "import sys\n\n\ndef main(argv):\n    return 0"
    assert module_check_failures(source, entry=True) == [
        'no if __name__ == "__main__": block: running this module as a script must call main and exit with its status'
    ]

    for block in (
        'if __name__ == "__main__":\n    raise SystemExit(main(sys.argv[1:]))',
        "if '__main__' == __name__:\n    main(sys.argv[1:])",
        "if __name__ == '__main__':\n    pass",
    ):
        assert module_check_failures(source + "\n\n" + block, entry=True) == []


def test_nested_main_guard_does_not_count_as_entry_block():
    from acezero.utils.module_checks import module_check_failures

    source = 'def main():\n    if __name__ == "__main__":\n        return 1\n    return 0'
    assert module_check_failures(source, entry=True) == [
        'no if __name__ == "__main__": block: running this module as a script must call main and exit with its status'
    ]


def test_clean_main_module_is_not_checked_as_an_entry():
    from acezero.utils.module_checks import module_check_failures

    source = "def main():\n    return 0"
    assert module_check_failures(source) == []
    assert module_check_failures(source, entry=False) == []


def test_syntax_error_is_the_only_entry_module_finding():
    import ast

    from acezero.utils.module_checks import module_check_failures

    source = "def main(:\n    return argparse\n"
    try:
        ast.parse(source)
    except SyntaxError as exc:
        expected = f"syntax error at line {exc.lineno}: {exc.msg}"
    else:
        raise AssertionError("ast.parse(source) should raise SyntaxError")

    assert module_check_failures(source, entry=True) == [expected]


def test_undefined_names_are_reported_once_in_line_then_name_order():
    from acezero.utils.module_checks import module_check_failures

    assert module_check_failures(
        "def main():\n"
        "    b = zeta + alpha\n"
        "    c = alpha + zeta\n"
        "    return beta\n",
        entry=True,
    ) == [
        "undefined name 'alpha' at line 2: import it or define it",
        "undefined name 'zeta' at line 2: import it or define it",
        "undefined name 'beta' at line 4: import it or define it",
        'no if __name__ == "__main__": block: running this module as a script must call main and exit with its status',
    ]


@pytest.mark.skipif(sys.version_info < (3, 12), reason="PEP 695 syntax needs Python 3.12")
def test_type_parameters_count_as_bound():
    # Added in review: PEP 695 type parameters bind names too.
    from acezero.utils.module_checks import module_check_failures

    assert module_check_failures("def first[T](items: list[T]) -> T:\n    return items[0]\n") == []
