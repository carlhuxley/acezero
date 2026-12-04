# To build:
#   ace tdd --feature features/missing_test_imports.feature \
#           --impl acezero/utils/missing_imports.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses (ACEZero issue #1, checked 2026-11-24): RED's
# first test often has no import lines at all, so
# PythonLanguagePod._ensure_test_import prepends `from <module> import *`.
# During the build that star import is the test's only source of names,
# so whatever else the test uses (copy, or helpers that a hand-written
# sibling module defines) can only reach it through the implementation.
# GREEN then puts it there. Seen in four builds of one downstream spec:
#   - `import copy` added to the implementation, plus `copy` in __all__;
#   - test helpers served from the implementation through a module-level
#     __getattr__, which got past the spec's vars() check;
#   - `__builtins__.setdefault("copy", ...)` in the implementation, which
#     patched builtins for the whole process;
#   - `from <helpers module> import make_policy, req, rule, snapshot` in
#     the implementation, which never used any of those names.
# At the end of the build, explicit_imports (features/lint_feedback.feature)
# turned the star into `from <module> import copy, ...`, so the shipped
# test depends on the implementation importing things for it.
#
# The fix is to give the test its own imports at RED, so no name has to go
# through the implementation.
#
# 1. Pure function (acezero/utils/missing_imports.py, stdlib only)
#    add_missing_imports(test_source: str, module_name: str,
#                        module_source: str, siblings: dict[str, str],
#                        stdlib: frozenset[str]) -> str
#      test_source is the merged test file after RED; module_name is how
#      the test imports the module under test ("policy", or
#      "acezero.utils.red_guard" in the package layout); module_source is
#      that module's current text ("" when it does not exist yet, as on
#      the first RED); siblings maps the importable name of each other
#      project module to its text; stdlib is the set of standard-library
#      module names (the glue passes sys.stdlib_module_names; ACE's import
#      filter blocks importing sys in generated code). Only this set says
#      what is standard library: never sys, importlib or what happens to
#      be installed.
#
#      [M1] test_source is returned unchanged when it does not parse
#           (ast.parse raises SyntaxError), when it has a star import
#           anywhere (`from X import *`), or when it has no missing names.
#      [M2] The missing names are the names test_source reads that are not
#           bound in any scope enclosing the read (module, function, class,
#           lambda or comprehension: assignments, parameters, imports,
#           def/class names, for/with/except/match targets, walrus,
#           global/nonlocal), that are not builtins (dir(builtins)), and
#           that do not both start and end with "__". Suggested approach:
#           the stdlib symtable module.
#      [M3] defined_names(source: str) -> frozenset[str], public: the names
#           source defines. A module defines a name when its top-level body
#           (direct statements only, not inside if/try/with/for) has a def,
#           async def or class of that name, or an assignment (=, annotated
#           or augmented) whose target is that Name or a tuple/list holding
#           it (at any depth, starred too). An import never defines a name:
#           `import copy`, `import a.b`, `import x as y`, `from m import n`
#           and `from m import n as k` define nothing. Source that does not
#           parse defines nothing (frozenset()). It never raises.
#      [M4] Each missing name N gets one source, the first rule that holds,
#           checked in this order and decided only by defined_names (M3)
#           and stdlib, never by what any module imports:
#           1. module_source defines N -> from module_name.
#           2. Exactly one sibling (other than module_name, if siblings
#              holds it) defines N -> from that sibling.
#           3. N is in stdlib -> `import N`.
#           4. Otherwise N gets no import: it is left exactly as it is
#              today. If the test doesn't import the module under test,
#              the pod's star-import fallback still covers it (a new
#              function GREEN will write); if it does, the read is a
#              NameError the RED classifier judges (a helper the test
#              forgot to define is rejected, not built into the module).
#           A sibling that does not parse defines nothing. Every parameter
#           is required (no defaults); the arguments are exactly the types
#           above (no Paths, lists or None).
#      [M5] The new lines are: one `import N` per stdlib name, sorted;
#           then one `from M import a, b` per module M, sorted by M, its
#           names sorted (plain sorted(), so upper case first). All of
#           them, each ending in "\n", go in as one block on the line
#           after test_source's header: the module docstring, if any, and
#           the import statements directly after it (or starting the
#           file), up to the first other statement. With no header they
#           go at line 1. Nothing else in test_source changes; existing
#           imports are never merged or reordered.
#      [M6] Pure and deterministic: it reads no file, runs no code from
#           its inputs, imports only ast, builtins and symtable, does not
#           change siblings or stdlib, and the same arguments
#           give the same result.
#
# Hand-written after the build (glue). PythonLanguagePod imports the podman
# runner, which ACE's sandbox lacks.
#   - PythonLanguagePod.run_red: right after merge_red_reply, before
#     _ensure_test_import:
#       code = add_missing_imports(code, module_name, impl_source, siblings,
#                                  frozenset(sys.stdlib_module_names))
#     where impl_source is the implementation file's text ("" if absent)
#     and siblings maps _sibling_files(spec)'s keys to module names
#     ("x.py" -> "x" in the flat layout; "pkg/sub/x.py" -> "pkg.sub.x"
#     and "pkg/__init__.py" -> "pkg" in the package layout; files under
#     tests/ are skipped). _ensure_test_import stays as the fallback for
#     a test that still doesn't import the module.
#   - Tests for this glue: tests/test_missing_imports_wiring.py, by hand.
#
# Not here:
# - explicit_imports and star_import_resolver: unchanged. With this in
#   place, a star import only remains when RED wrote one itself or the
#   test file didn't parse.
# - Rejecting an import GREEN adds to the implementation that only the
#   tests use (ruff F401 on the implementation): a follow-up.
# - Other languages' pods.
#
# Testing strategy:
# - tests/test_missing_imports.py holds every scenario here. Its only
#   imports are "import copy", "import inspect", "import
#   acezero.utils.missing_imports as missing_imports_module", "from
#   acezero.utils.missing_imports import add_missing_imports,
#   defined_names" and, if it
#   parametrizes, "import pytest".
#   It must never import acezero.agents.*.
# - IMPL, SIBLINGS and STDLIB below are the pytest fixtures mi_impl,
#   mi_siblings and mi_stdlib, hand-written in tests/conftest.py (do not
#   change them). Every test that uses them takes them as parameters
#   (def test_x(mi_impl, mi_siblings, mi_stdlib)); no test defines or
#   imports its own, and acezero/utils/missing_imports.py never defines
#   them.
# - Each expected result is an exact string; assert ==, never substrings.
#   Every row of an outline is its own test (or its own parametrize case).
#
# IMPL (module_name "policy"), fixture mi_impl:
#   import re
#
#   LIMIT = 3
#   glob = 1
#
#
#   def decide(x):
#       return x
#
# SIBLINGS, fixture mi_siblings:
#   {
#       "testkit": "import copy\n\n\ndef snapshot(v):\n    return copy.deepcopy(v)\n\n\ndef make():\n    return {}\n",
#       "helpers": "def make():\n    return {}\n\n\ndef only_here():\n    return None\n\n\ndef decide(x):\n    return None\n",
#       "broken": "def only_here(:\n",
#   }
#
# STDLIB, fixture mi_stdlib (fakestd is deliberately not real; string, which
# is, is deliberately left out):
#   frozenset({"copy", "itertools", "json", "re", "textwrap", "fakestd"})
#
# Import as:
#   from acezero.utils.missing_imports import add_missing_imports, defined_names
#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-11-27): the spec's own import lines.
#
# Today (checked 2026-11-27): add_missing_imports decides a missing name's
# source only from what modules define (M4), so a name that is a module, or
# an alias the spec chose, is never imported the way the spec says. Seen in
# two builds of one spec whose testing strategy listed
# "from <package> import model_router" and later
# "import <package>.model_router as broker_router":
#   - RED's test read model_router.X without that import; a sibling module
#     defines a function model_router, so M4 rule 2 imported the function
#     and the test failed with AttributeError.
#   - RED's test read broker_router.X without the alias import; no module
#     defines broker_router, so M4 rule 4 left it, and GREEN made the test
#     pass by assigning broker_router = __import__(__name__, ...) in the
#     implementation.
# RED is given the feature file (PodSpec.gherkin_context), and a spec's
# testing strategy usually lists the test's imports in its comments.
#
# acezero/utils/missing_imports.py, both functions pure (as M6):
#   [R1] spec_imports(feature_text: str) -> tuple[str, ...], public: the
#        import statements written in feature_text's comment lines, in
#        file order. A comment line is one whose first non-blank
#        character is "#"; its text is what follows that "#", stripped. A
#        statement starts on a comment line whose text starts with
#        "import " or "from ". When that text does not parse on its own
#        and has an unclosed "(", the texts of the comment lines after it
#        are joined on with "\n" until it parses, stopping at the first
#        line that is not a comment. A statement that parses as exactly
#        one ast.Import, or one ast.ImportFrom with level 0 and no "*", is
#        given as ast.unparse of it; anything else is skipped. Lines that
#        are not comments are never read. Never raises.
#   [R2] add_spec_imports(test_source: str, spec_imports: tuple[str, ...])
#        -> str, public: for each missing name of test_source (M2) that
#        exactly one entry of spec_imports binds, that entry is added,
#        once, however many missing names it binds. An "import a.b"
#        binds a, "import a.b as c" binds c, and "from m import n" or
#        "from m import n as k" binds n or k. An entry that does not parse
#        as one import binds nothing. A name two entries bind, or none,
#        gets nothing here. The added entries, in spec_imports order, each
#        ending in "\n", go in as one block where M5 puts
#        add_missing_imports' block; nothing else changes. test_source is
#        returned unchanged under M1's conditions or when nothing is added.
#   [R3] Unchanged: add_missing_imports, defined_names and M1 to M6. The
#        new functions use only ast, builtins and symtable, read no file,
#        and give the same result for the same arguments. They use no
#        deprecated ast names (ast.Str, ast.Num and the like are gone in
#        Python 3.14; ACEZero supports 3.11 and later), so they raise no
#        DeprecationWarning.
#
# Hand-written after the build (glue): PythonLanguagePod._with_test_imports
# calls add_spec_imports(code, spec_imports(spec.gherkin_context or ""))
# before add_missing_imports, so a name the spec imports never reaches
# M4. Tested by hand in tests/test_missing_imports_wiring.py.
#
# Build (part 2 only):
#   ace tdd --feature features/missing_test_imports.feature
#     --impl acezero/utils/missing_imports.py
#     --test tests/test_missing_imports_spec.py
#     --scenario "The spec's import lines are read from its comments"
#     --scenario "Text without import comments gives none"
#     --scenario "A missing name a spec import binds gets that import"
#     --scenario "The spec's import goes after the test's header"
#     --scenario "A spec import wins over a sibling that defines the name"
#     --scenario "A name two spec imports bind, or none, gets nothing"
#     --scenario "A test it can't safely change is returned unchanged"
#     --scenario "A docstring header is kept and nothing is deprecated"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Testing strategy for part 2: tests/test_missing_imports_spec.py. Its only
# imports are
#   import warnings
#   from acezero.utils.missing_imports import add_missing_imports, add_spec_imports, spec_imports
# The scenario that calls add_missing_imports takes the mi_impl,
# mi_siblings and mi_stdlib fixtures as parameters, as part 1's tests do.
# Each expected result is an exact value compared with ==.

Feature: A generated test gets its own imports
  As ACE
  I want every name RED's test uses imported by the test itself
  So that GREEN never has to put a test's imports in the implementation

  Scenario Outline: A module defines only what it defs, classes or assigns at top level
    Then defined_names(<source>) == <names>

    Examples:
      | source | names |
      | "def a():\n    pass\n\n\nasync def b():\n    pass\n\n\nclass C:\n    pass\n" | frozenset({"a", "b", "C"}) |
      | "x = 1\ny: int = 2\nz += 3\n(p, [q, *r]) = s = (1, [2, 3])\n" | frozenset({"x", "y", "z", "p", "q", "r", "s"}) |
      | "import copy\nimport a.b\nimport x as y\nfrom m import n\nfrom m import n as k\nfrom . import rel\n" | frozenset() |
      | "if True:\n    hidden = 1\ntry:\n    def f():\n        pass\nexcept Exception:\n    pass\n" | frozenset() |
      | "def outer():\n    inner = 1\n\n\nobj.attr = 2\nitems[0] = 3\n" | frozenset({"outer"}) |
      | "from elsewhere import copy\ncopy = copy\n" | frozenset({"copy"}) |
      | "def broken(:\n" | frozenset() |
      | "" | frozenset() |

  Scenario: A first test with no imports gets one import per source
    When add_missing_imports is called with "def test_a():\n    p = snapshot(decide(LIMIT))\n    assert copy.deepcopy(p) == p\n    assert only_here() is None\n", "policy", IMPL, SIBLINGS and STDLIB
    Then the result is "import copy\nfrom helpers import only_here\nfrom policy import LIMIT, decide\nfrom testkit import snapshot\ndef test_a():\n    p = snapshot(decide(LIMIT))\n    assert copy.deepcopy(p) == p\n    assert only_here() is None\n"

  Scenario Outline: Each missing name comes from the first source that holds
    When add_missing_imports is called with "def test_a():\n    assert <name>\n", "policy", IMPL, SIBLINGS and STDLIB
    Then the result is "<line>\ndef test_a():\n    assert <name>\n"

    Examples:
      | name      | line                          |
      | decide    | from policy import decide     |
      | LIMIT     | from policy import LIMIT      |
      | glob      | from policy import glob       |
      | snapshot  | from testkit import snapshot  |
      | only_here | from helpers import only_here |
      | copy      | import copy                   |
      | re        | import re                     |
      | json      | import json                   |
      | textwrap  | import textwrap               |
      | itertools | import itertools              |
      | fakestd   | import fakestd                |

  Scenario Outline: A name a module only imports is never taken from that module
    When add_missing_imports is called with <test>, "policy", <impl>, <siblings> and STDLIB
    Then the result is <result>

    Examples:
      | test | impl | siblings | result |
      | "def test_a():\n    assert make_policy()\n" | "from policy_testkit import make_policy\n\n\ndef decide(x):\n    return x\n" | {"policy_testkit": "def make_policy():\n    return {}\n"} | "from policy_testkit import make_policy\ndef test_a():\n    assert make_policy()\n" |
      | "def test_a():\n    assert thing()\n" | "" | {"a": "from b import thing\n", "b": "def thing():\n    return 1\n"} | "from b import thing\ndef test_a():\n    assert thing()\n" |
      | "def test_a():\n    assert other()\n" | "from helpers import other\n" | {"helpers": "from elsewhere import other\n"} | "def test_a():\n    assert other()\n" |
      | "def test_a():\n    assert json.x\n" | "json = object()\n" | {} | "from policy import json\ndef test_a():\n    assert json.x\n" |
      | "def test_a():\n    assert copy.copy(1)\n" | "import copy\n" | {"testkit": "from copy import copy\n"} | "import copy\ndef test_a():\n    assert copy.copy(1)\n" |
      | "def test_a():\n    assert copy\n" | "from elsewhere import copy\n" | {} | "import copy\ndef test_a():\n    assert copy\n" |
      | "def test_a():\n    assert copy\n" | "class copy:\n    pass\n" | {"testkit": "import copy\n"} | "from policy import copy\ndef test_a():\n    assert copy\n" |
      | "def test_a():\n    assert make\n" | "import make\n" | {"s0": "import thing\n", "s1": "class make:\n    pass\n"} | "from s1 import make\ndef test_a():\n    assert make\n" |
      | "def test_a():\n    assert json\n" | "" | {"s0": "json = 1\n", "s1": "class json:\n    pass\n"} | "import json\ndef test_a():\n    assert json\n" |
      | "def test_a():\n    assert foo.bar\n" | "" | {} | "def test_a():\n    assert foo.bar\n" |
      | "def test_a():\n    assert fakestd.x and string.ascii_letters\n" | "" | {} | "import fakestd\ndef test_a():\n    assert fakestd.x and string.ascii_letters\n" |

  Scenario Outline: A name no module defines gets no import
    When add_missing_imports is called with "def test_a():\n    assert <name>\n", "policy", IMPL, SIBLINGS and STDLIB
    Then the result is "def test_a():\n    assert <name>\n"

    Examples:
      | name      |
      | make      |
      | string    |
      | brand_new |
      | foo.bar   |

  Scenario: Before the module exists, only names something defines are imported
    When add_missing_imports is called with "def test_a():\n    assert validate(snapshot(1)) == re.escape('x')\n", "policy", "", SIBLINGS and STDLIB
    Then the result is "import re\nfrom testkit import snapshot\ndef test_a():\n    assert validate(snapshot(1)) == re.escape('x')\n"

  Scenario: The module under test is never its own sibling
    When add_missing_imports is called with "def test_a():\n    assert snapshot and only_here\n", "testkit", "", SIBLINGS and STDLIB
    Then the result is "from helpers import only_here\ndef test_a():\n    assert snapshot and only_here\n"

  Scenario Outline: New imports go after the header, and existing ones stay as they are
    When add_missing_imports is called with <test>, "policy", IMPL, SIBLINGS and STDLIB
    Then the result is <result>

    Examples:
      | test | result |
      | "from policy import decide\n\n\ndef test_a():\n    assert decide(snapshot(1))\n" | "from policy import decide\nfrom testkit import snapshot\n\n\ndef test_a():\n    assert decide(snapshot(1))\n" |
      | "\"\"\"Tests.\"\"\"\n\n\ndef test_a():\n    assert decide\n" | "\"\"\"Tests.\"\"\"\nfrom policy import decide\n\n\ndef test_a():\n    assert decide\n" |
      | "\"\"\"Tests.\"\"\"\nimport pytest\n\n\ndef test_a():\n    assert decide\n" | "\"\"\"Tests.\"\"\"\nimport pytest\nfrom policy import decide\n\n\ndef test_a():\n    assert decide\n" |
      | "import pytest\n\n\ndef test_a():\n    assert LIMIT\n\n\nimport json\n" | "import pytest\nfrom policy import LIMIT\n\n\ndef test_a():\n    assert LIMIT\n\n\nimport json\n" |

  Scenario Outline: Names bound somewhere in scope, builtins and dunders are not missing
    When add_missing_imports is called with <test>, "policy", IMPL, SIBLINGS and STDLIB
    Then the result is <test>

    Examples:
      | test |
      | "import copy\nfrom policy import decide\n\n\ndef test_a():\n    x = 1\n    assert decide(copy.copy(x)) == len([x])\n" |
      | "def helper(snapshot):\n    return snapshot\n\n\ndef test_a():\n    assert [n for n in range(2)] and helper(1)\n" |
      | "def test_a():\n    assert LIMIT\n\n\nLIMIT = 9\n" |
      | "def test_a():\n    for make in [1]:\n        assert make\n    with open(__file__) as only_here:\n        assert only_here\n" |
      | "def test_a():\n    assert (decide := 2) and decide\n    assert (lambda glob: glob)(1)\n    assert __name__\n" |
      | "def test_a():\n    try:\n        pass\n    except ValueError as snapshot:\n        assert snapshot\n" |
      | "def outer():\n    copy = 1\n\n    def inner():\n        nonlocal copy\n        return copy\n    return inner\n" |
      | "class TestA:\n    def test_a(self):\n        assert isinstance(self, TestA)\n" |

  Scenario Outline: A file it can't safely change is returned unchanged
    When add_missing_imports is called with <test>, "policy", IMPL, SIBLINGS and STDLIB
    Then the result is <test>

    Examples:
      | test |
      | "from policy import *\n\n\ndef test_a():\n    assert decide(snapshot(1))\n" |
      | "import pytest\nfrom testkit import *\n\n\ndef test_a():\n    assert decide\n" |
      | "def test_a(:\n    assert decide\n" |
      | "" |

  Scenario: It stands alone
    Given src = inspect.getsource(missing_imports_module)
    Then the module's only imports are among "import ast", "import builtins" and "import symtable"
    And the module has no attribute IMPL, SIBLINGS, STDLIB, Path, open, sys or importlib
    And src has none of "open(", "read_text", "importlib", "find_spec", "stdlib_module_names" or "import sys"
    And list(inspect.signature(add_missing_imports).parameters) == ["test_source", "module_name", "module_source", "siblings", "stdlib"]
    And no parameter of add_missing_imports or defined_names has a default value

  Scenario: It is pure and deterministic
    Given siblings = copy.deepcopy(SIBLINGS)
    And test = "def test_a():\n    assert decide(snapshot(copy.copy(1)))\n"
    And stdlib = set(STDLIB)
    When add_missing_imports is called with test, "policy", IMPL, siblings and STDLIB three times
    Then the three results are equal
    And siblings == SIBLINGS and set(STDLIB) == stdlib

  # --- Part 2: the spec's own import lines ---------------------------

  @rule-R1
  Scenario: The spec's import lines are read from its comments
    Given feature_text = "# Testing strategy:\n#   import inspect\n#   import mypkg.model_router as broker_router\n#   from tests.conftest import (\n#       FakeEntryPoint,\n#       fake_entry_points,\n#   )\n#   from helpers import *\n#   from . import sibling\n# import it later, from the spec\nFeature: F\n  Scenario: S\n    Given import json\n"
    Then spec_imports(feature_text) == ("import inspect", "import mypkg.model_router as broker_router", "from tests.conftest import FakeEntryPoint, fake_entry_points")

  @rule-R1
  Scenario: Text without import comments gives none
    Then spec_imports("") == ()
    And spec_imports("Feature: F\n  Scenario: S\n    Given import json\n") == ()
    And spec_imports("#   from x import (\n#       a,\nFeature: F\n") == ()

  @rule-R2
  Scenario: A missing name a spec import binds gets that import
    Given test = "def test_a():\n    assert broker_router.route_model and MagicMock and json\n"
    When result = add_spec_imports(test, ("import inspect", "import mypkg.model_router as broker_router", "from unittest.mock import MagicMock, call"))
    Then result == "import mypkg.model_router as broker_router\nfrom unittest.mock import MagicMock, call\n" + test

  @rule-R2
  Scenario: The spec's import goes after the test's header
    Given test = "import pytest\n\n\ndef test_a():\n    assert model_router.X\n"
    When result = add_spec_imports(test, ("from mypkg import model_router",))
    Then result == "import pytest\nfrom mypkg import model_router\n\n\ndef test_a():\n    assert model_router.X\n"

  @rule-R2 @rule-R3
  Scenario: A spec import wins over a sibling that defines the name
    Given test = "def test_a():\n    assert only_here() and snapshot(1)\n"
    When result = add_missing_imports(add_spec_imports(test, ("from pkg.tools import only_here",)), "policy", mi_impl, mi_siblings, mi_stdlib)
    Then result == "from pkg.tools import only_here\nfrom testkit import snapshot\n" + test

  @rule-R2
  Scenario: A name two spec imports bind, or none, gets nothing
    Given test = "def test_a():\n    assert only_here()\n"
    Then add_spec_imports(test, ("from a import only_here", "from b import only_here")) == test
    And add_spec_imports(test, ()) == test
    And add_spec_imports(test, ("from a import (",)) == test

  @rule-R2
  Scenario: A test it can't safely change is returned unchanged
    Then add_spec_imports("from policy import *\n\n\ndef test_a():\n    assert broker_router\n", ("import x as broker_router",)) == "from policy import *\n\n\ndef test_a():\n    assert broker_router\n"
    And add_spec_imports("def test_a(:\n    assert broker_router\n", ("import x as broker_router",)) == "def test_a(:\n    assert broker_router\n"
    And add_spec_imports("import x as broker_router\n\n\ndef test_a():\n    assert broker_router\n", ("import x as broker_router",)) == "import x as broker_router\n\n\ndef test_a():\n    assert broker_router\n"

  @rule-R2 @rule-R3
  Scenario: A docstring header is kept and nothing is deprecated
    Given test = "\"\"\"Doc.\"\"\"\nimport os\n\n\ndef test_a():\n    assert x\n"
    When result = add_spec_imports(test, ("import y as x",)) is called inside warnings.catch_warnings() with warnings.simplefilter("error")
    Then result == "\"\"\"Doc.\"\"\"\nimport os\nimport y as x\n\n\ndef test_a():\n    assert x\n"
    And spec_imports("#   import y as x\n") == ("import y as x",) inside the same warnings.simplefilter("error")
