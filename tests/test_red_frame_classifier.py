# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#91: frame-based fallback for the RED gate.

The anchored pattern rules in red_failure_classifier.py only recognise a few
known construction errors. A test can also break in its own setup in ways
they don't list (a NameError in a helper, a KeyError building fixture data),
and GREEN can never fix that by changing the implementation. When no pattern
matches, the classifier reads the --tb=short frames: a failure whose
traceback never enters the target, whose message doesn't name it, and whose
failing test line comes before the test's first use of the target is a setup
defect. Anything it can't place is still a valid RED.

The outputs below are real `pytest -v --tb=short` output (the format
podman_runner uses) for TEST_SOURCE, trimmed to the failing test's section.
"""

from acezero.agents.red_failure_classifier import classify_red_failure

TARGET_SOURCE = (
    "class Cart:\n"
    "    def __init__(self, items):\n"
    "        self.items = items\n"
    "\n"
    "    def total(self):\n"
    "        return sum(i.qty for i in self.items)\n"
)

TEST_SOURCE = (
    "from cart import Cart\n"                      # 1
    "\n"                                           # 2
    "\n"                                           # 3
    "def _setup():\n"                              # 4
    "    return undefined_thing + 1\n"             # 5
    "\n"                                           # 6
    "\n"                                           # 7
    "def test_nameerror_in_setup():\n"             # 8
    "    x = _setup()\n"                           # 9
    "    assert Cart([x]).total() == 1\n"          # 10
    "\n"                                           # 11
    "\n"                                           # 12
    "def test_keyerror_after_target():\n"          # 13
    "    summary = Cart([]).summary_dict()\n"      # 14
    "    assert summary['total'] == 0\n"           # 15
    "\n"                                           # 16
    "\n"                                           # 17
    "def test_target_raises():\n"                  # 18
    "    Cart([1]).total()\n"                      # 19
    "\n"                                           # 20
    "\n"                                           # 21
    "def test_value_error_names_target():\n"       # 22
    "    data = parse('Cart needs items')\n"       # 23
    "    assert Cart(data).items\n"                # 24
)

_KW = {"test_file": "test_cart.py", "target_file": "cart.py", "test_source": TEST_SOURCE}


def _section(name: str, body: str) -> str:
    return f"{'_' * 27} {name} {'_' * 27}\n{body}"


NAMEERROR_IN_SETUP = _section("test_nameerror_in_setup", (
    "test_cart.py:9: in test_nameerror_in_setup\n"
    "    x = _setup()\n"
    "        ^^^^^^^^\n"
    "test_cart.py:5: in _setup\n"
    "    return undefined_thing + 1\n"
    "           ^^^^^^^^^^^^^^^\n"
    "E   NameError: name 'undefined_thing' is not defined\n"
))


class TestSetupDefectsAreRejected:
    def test_nameerror_in_a_helper_before_the_target_is_used(self):
        verdict = classify_red_failure(
            NAMEERROR_IN_SETUP, "test_nameerror_in_setup", TARGET_SOURCE, **_KW,
        )
        assert verdict.valid is False
        assert "NameError" in verdict.reason
        assert "test_nameerror_in_setup" in verdict.reason
        assert "line 9" in verdict.reason

    def test_error_in_a_fixture_that_never_touches_the_target(self):
        source = (
            "import pytest\n"
            "from cart import Cart\n"
            "\n"
            "@pytest.fixture\n"
            "def items():\n"
            "    return load_items()\n"
            "\n"
            "def test_total(items):\n"
            "    assert Cart(items).total() == 3\n"
        )
        output = (
            "_________________ ERROR at setup of test_total _________________\n"
            "test_cart.py:6: in items\n"
            "    return load_items()\n"
            "           ^^^^^^^^^^^^\n"
            "E   NameError: name 'load_items' is not defined\n"
        )
        verdict = classify_red_failure(
            output, "test_total", TARGET_SOURCE,
            test_file="test_cart.py", target_file="cart.py", test_source=source,
        )
        assert verdict.valid is False
        assert "NameError" in verdict.reason


class TestValidRedsAreKept:
    def test_failure_after_the_target_returned(self):
        # The target was called on line 14 and returned the wrong shape; the
        # KeyError on line 15 is the target's missing behaviour, not setup.
        output = _section("test_keyerror_after_target", (
            "test_cart.py:15: in test_keyerror_after_target\n"
            "    assert summary['total'] == 0\n"
            "E   KeyError: 'total'\n"
        ))
        verdict = classify_red_failure(
            output, "test_keyerror_after_target", TARGET_SOURCE, **_KW,
        )
        assert verdict.valid is True

    def test_traceback_that_enters_the_target(self):
        output = _section("test_target_raises", (
            "test_cart.py:19: in test_target_raises\n"
            "    Cart([1]).total()\n"
            "cart.py:6: in total\n"
            "    return sum(i.qty for i in self.items)\n"
            "E   TypeError: 'int' object has no attribute 'qty'\n"
        ))
        verdict = classify_red_failure(output, "test_target_raises", TARGET_SOURCE, **_KW)
        assert verdict.valid is True

    def test_exception_that_names_the_target(self):
        output = _section("test_value_error_names_target", (
            "test_cart.py:23: in test_value_error_names_target\n"
            "    data = parse('Cart needs items')\n"
            "E   NameError: name 'parse' is not defined; did you mean Cart?\n"
        ))
        verdict = classify_red_failure(
            output, "test_value_error_names_target", TARGET_SOURCE, **_KW,
        )
        assert verdict.valid is True

    def test_assertion_failure(self):
        output = _section("test_nameerror_in_setup", (
            "test_cart.py:9: in test_nameerror_in_setup\n"
            "    x = _setup()\n"
            "E   AssertionError: assert 0 == 1\n"
        ))
        verdict = classify_red_failure(
            output, "test_nameerror_in_setup", TARGET_SOURCE, **_KW,
        )
        assert verdict.valid is True

    def test_bare_assert_line_is_not_read_past(self):
        # Older pytest prints "E   assert ..." with no exception type; a
        # later diff line must not be taken for the exception.
        output = _section("test_nameerror_in_setup", (
            "test_cart.py:9: in test_nameerror_in_setup\n"
            "    x = _setup()\n"
            "E   assert 0 == 1\n"
            "E   KeyError: not really the exception\n"
        ))
        verdict = classify_red_failure(
            output, "test_nameerror_in_setup", TARGET_SOURCE, **_KW,
        )
        assert verdict.valid is True

    def test_pytest_raises_that_did_not_raise(self):
        output = _section("test_nameerror_in_setup", (
            "test_cart.py:9: in test_nameerror_in_setup\n"
            "    x = _setup()\n"
            "E   Failed: DID NOT RAISE <class 'ValueError'>\n"
        ))
        verdict = classify_red_failure(
            output, "test_nameerror_in_setup", TARGET_SOURCE, **_KW,
        )
        assert verdict.valid is True

    def test_test_that_never_references_the_target_is_not_judged(self):
        source = "def test_x():\n    y = undefined_name\n"
        output = _section("test_x", (
            "test_cart.py:2: in test_x\n"
            "    y = undefined_name\n"
            "E   NameError: name 'undefined_name' is not defined\n"
        ))
        verdict = classify_red_failure(
            output, "test_x", TARGET_SOURCE,
            test_file="test_cart.py", target_file="cart.py", test_source=source,
        )
        assert verdict.valid is True

    def test_fixture_that_calls_the_target(self):
        source = (
            "import pytest\n"
            "from cart import Cart\n"
            "\n"
            "@pytest.fixture\n"
            "def cart():\n"
            "    return Cart(load())\n"
            "\n"
            "def test_total(cart):\n"
            "    assert cart.total() == 3\n"
        )
        output = (
            "_________________ ERROR at setup of test_total _________________\n"
            "test_cart.py:6: in cart\n"
            "    return Cart(load())\n"
            "E   NameError: name 'load' is not defined\n"
        )
        verdict = classify_red_failure(
            output, "test_total", TARGET_SOURCE,
            test_file="test_cart.py", target_file="cart.py", test_source=source,
        )
        assert verdict.valid is True

    def test_only_the_tests_own_section_is_read(self):
        # A later test's setup NameError must not reject this test.
        output = _section("test_target_raises", (
            "test_cart.py:19: in test_target_raises\n"
            "    Cart([1]).total()\n"
            "E   AssertionError: assert 0 == 1\n"
        )) + NAMEERROR_IN_SETUP
        verdict = classify_red_failure(output, "test_target_raises", TARGET_SOURCE, **_KW)
        assert verdict.valid is True

    def test_pattern_rules_only_read_the_tests_own_section(self):
        # Before #91 the pattern rules read to the end of the output, so a
        # later test's construction error rejected this valid RED.
        output = _section("test_target_raises", (
            "test_cart.py:19: in test_target_raises\n"
            "    Cart([1]).total()\n"
            "E   AssertionError: assert 0 == 1\n"
        )) + _section("test_other", (
            "test_cart.py:30: in test_other\n"
            "    Item(sku='a')\n"
            "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for Item\n"
        ))
        verdict = classify_red_failure(output, "test_target_raises", TARGET_SOURCE)
        assert verdict.valid is True

    def test_frame_check_needs_the_file_names(self):
        # The pre-#91 call shape: no file names, so frames can't be placed.
        verdict = classify_red_failure(
            NAMEERROR_IN_SETUP, "test_nameerror_in_setup", TARGET_SOURCE,
        )
        assert verdict.valid is True
