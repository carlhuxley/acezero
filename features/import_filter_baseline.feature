# Built via:
#   ace tdd --feature features/import_filter_baseline.feature \
#           --impl acezero/agents/import_filter.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: the audit_db_isolation build (`--edit
# tests/conftest.py`). conftest.py already did `import shutil` for
# podman_available(), a human-written line. The filter rejects any
# candidate that imports a blocklisted module, so the model rewrote
# podman_available() to walk $PATH by hand -- an out-of-scope change to a
# function every test shares -- just to drop the import. In the same build
# it read the environment through `pathlib.os.environ` instead of
# `import os`: a blocked module reached by attribute, which the filter
# does not see at all (`pathlib.os.system(...)` passes today too).
#
# The filter is advisory -- the container is the security boundary (see
# ImportFilter.check's docstring) -- so it should judge what the model
# ADDED, not what a human already wrote, and it should not reward
# reaching a blocked module through another module.
#
# Three changes to acezero/agents/import_filter.py, all pure (no file I/O):
#   1. ImportFilter.check(code: str, baseline: str | None = None) -> None.
#      When baseline is given, a blocklisted root module that baseline
#      already imports (any `import X`, `import X.y`, `import X as z`,
#      `from X... import ...` form, at any depth) is allowed in code.
#      Roots baseline does not import are still rejected. baseline=None
#      behaves exactly as today. An unparseable baseline counts as
#      importing nothing; it never raises. Blocked builtin calls
#      (eval/exec) and dynamic imports are never grandfathered.
#   2. An attribute access whose attribute name is a blocklisted root,
#      on any expression (e.g. `pathlib.os`, `x.subprocess`), raises
#      ForbiddenImportError naming it -- unless that root is grandfathered
#      by baseline. Message: f"Forbidden module access: .{attr}".
#   3. `os` is allowed for its safe attributes only (policy option B,
#      chosen 2026-10-28). What os adds over pathlib (which is already
#      allowed) is process control, so reading config stays possible and
#      process control stays blocked. The allowlist is the module constant
#        SAFE_OS_ATTRS = frozenset({"environ", "getenv", "path", "sep",
#                                   "pathsep", "linesep", "fspath", "PathLike"})
#      - `import os`, `import os as o` and `import os.path` are allowed when
#        every load of the bound name (os, o) in code is `<name>.<attr>`
#        with attr in SAFE_OS_ATTRS. Any other attribute raises
#        f"Forbidden os attribute: os.{attr}"; any bare use of the name
#        (passed as a value, getattr(os, ...)) raises
#        "Forbidden os usage: bare reference to os". An import with no uses
#        is allowed.
#      - `from os import a, b` is allowed when every name is in
#        SAFE_OS_ATTRS; otherwise f"Forbidden import: from os import {name}".
#        `from os import *` is rejected.
#      - `from os.path import ...` is allowed (os.path is path functions).
#      - Dynamic imports of os (__import__("os"), importlib.import_module)
#        stay rejected: their uses can't be tracked.
#      - A baseline that imports os lifts these limits entirely (change 1).
#      - Attribute access through another module (`pathlib.os.environ`)
#        stays rejected by change 2, with its message unchanged; the
#        allowed route is `import os` directly.
#
# Existing tests that guard this build (tests/test_import_filter.py,
# tests/test_hazardous_m2_forbidden_import.py, tests/test_simulation_pod.py)
# were already changed by hand to use a disallowed os attribute
# (os.system, os.listdir), so they reject under both the old and new
# policy and must keep passing unchanged.
#
# Out of scope (follow-up): PythonLanguagePod passing each file's
# on-disk source as baseline (impl, --edit files, test file) at its four
# _import_filter.check call sites, and the worker prompt's
# _SANDBOX_IMPORT_RULE (acezero/agents/worker_agent.py) saying existing imports
# may stay and naming SAFE_OS_ATTRS as allowed. Until that prompt changes,
# the model is still told os is blocked, so it won't use the new allowance.
#
# Import as: from acezero.agents.import_filter import SAFE_OS_ATTRS, ForbiddenImportError, ImportFilter

Feature: Import filter judges only what the model added
  As the Python language pod
  I want blocked imports a human already wrote to stay allowed
  So that the model never rewrites working code just to dodge the filter

  Background:
    Given f = ImportFilter()

  Scenario: An import the baseline already has is allowed
    Given baseline "import shutil\n\ndef podman_available():\n    return shutil.which('podman') is not None\n"
    When f.check("import shutil\nimport pytest\n\nx = shutil.which('podman')\n", baseline=baseline) is called
    Then no exception is raised

  Scenario: A blocked import the baseline does not have is still rejected
    Given baseline "import shutil\n"
    When f.check("import shutil\nimport subprocess\n", baseline=baseline) is called
    Then ForbiddenImportError is raised mentioning "subprocess"

  Scenario Outline: Any import form in the baseline grandfathers the root module
    Given baseline "<baseline>"
    When f.check("import subprocess\nfrom subprocess import run\n", baseline=baseline) is called
    Then no exception is raised

    Examples:
      | baseline                           |
      | import subprocess                  |
      | import subprocess as sp            |
      | from subprocess import PIPE        |
      | def f():\n    import subprocess\n  |

  Scenario: Without a baseline the filter behaves as before
    When f.check("import shutil") is called
    Then ForbiddenImportError is raised mentioning "shutil"

  Scenario: An unparseable baseline grandfathers nothing
    Given baseline "def broken(:\n"
    When f.check("import shutil\n", baseline=baseline) is called
    Then ForbiddenImportError is raised mentioning "shutil"

  Scenario: Blocked builtin calls are never grandfathered
    Given baseline "x = eval('1')\n"
    When f.check("x = eval('1')\n", baseline=baseline) is called
    Then ForbiddenImportError is raised mentioning "eval"

  Scenario: Reaching a blocked module through another module is rejected
    When f.check("import pathlib\n\nvalue = pathlib.os.environ.get('X')\n") is called
    Then ForbiddenImportError is raised with message "Forbidden module access: .os"

  Scenario: Attribute access is rejected for every blocklisted root
    When f.check("import json\n\njson.subprocess.run(['ls'])\n") is called
    Then ForbiddenImportError is raised mentioning "subprocess"

  Scenario: Attribute access to a grandfathered root is allowed
    Given baseline "import os\n"
    When f.check("import pathlib\n\nvalue = pathlib.os.system('x')\n", baseline=baseline) is called
    Then no exception is raised

  Scenario: Attribute names that are not blocklisted roots are unaffected
    When f.check("import pathlib\n\np = pathlib.Path('.').parent.name\n") is called
    Then no exception is raised

  Scenario Outline: Safe os attributes are allowed without a baseline
    When f.check("<code>") is called
    Then no exception is raised

    Examples:
      | code                                                      |
      | import os\nurl = os.environ.get('AUDIT_DATABASE_URL')     |
      | import os\nos.environ['X'] = '1'                          |
      | import os\nhome = os.getenv('HOME', '')                   |
      | import os.path\np = os.path.join('a', 'b')                |
      | import os as o\nparts = 'a:b'.split(o.pathsep)            |
      | import os\np = os.fspath(x)                               |
      | import os                                                 |

  Scenario Outline: Other os attributes are rejected
    When f.check("<code>") is called
    Then ForbiddenImportError is raised with message "<message>"

    Examples:
      | code                                    | message                            |
      | import os\nos.system('ls')              | Forbidden os attribute: os.system  |
      | import os\nos.popen('ls')               | Forbidden os attribute: os.popen   |
      | import os\nos.listdir('.')              | Forbidden os attribute: os.listdir |
      | import os as o\no.kill(1, 9)            | Forbidden os attribute: os.kill    |
      | import os\nos.environ.get('X')\nos.fork() | Forbidden os attribute: os.fork |

  Scenario: A bare reference to os is rejected
    When f.check("import os\nfn = getattr(os, 'sys' + 'tem')\n") is called
    Then ForbiddenImportError is raised with message "Forbidden os usage: bare reference to os"

  Scenario Outline: from os imports are limited to safe names
    When f.check("<code>") is called
    Then <outcome>

    Examples:
      | code                               | outcome                                                                |
      | from os import environ, getenv     | no exception is raised                                                 |
      | from os.path import join, dirname  | no exception is raised                                                 |
      | from os import system              | ForbiddenImportError is raised with message "Forbidden import: from os import system" |
      | from os import environ, execv      | ForbiddenImportError is raised with message "Forbidden import: from os import execv"  |
      | from os import *                   | ForbiddenImportError is raised mentioning "os"                         |

  Scenario: Dynamic imports of os stay rejected
    When f.check("mod = __import__('os')\nmod.environ.get('X')\n") is called
    Then ForbiddenImportError is raised mentioning "os"

  Scenario: A baseline that imports os lifts the attribute limits
    Given baseline "import os\n\ndef run():\n    os.system('ls')\n"
    When f.check("import os\n\ndef run():\n    os.system('ls')\n    os.listdir('.')\n", baseline=baseline) is called
    Then no exception is raised

  Scenario: SAFE_OS_ATTRS is the exported allowlist
    When SAFE_OS_ATTRS is imported from acezero.agents.import_filter
    Then it equals frozenset({"environ", "getenv", "path", "sep", "pathsep", "linesep", "fspath", "PathLike"})
