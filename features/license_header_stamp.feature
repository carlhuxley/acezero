# Built 2026-11-09 via `ace tdd --feature features/license_header_stamp.feature
#   --impl acezero/utils/license_header.py --edit acezero/cli/config.py
#   --edit acezero/cli/main.py --model openrouter/openai/gpt-6-luna-pro`
#   (11/12 scenarios; [R6]'s "The end of a build stamps the files it
#   created" failed on PATCH_APPLY_FAILED, though the wiring it needed came
#   in with [R7]/[R8]: test written by hand), then part 3 by hand. Review
#   fixed: a code line containing "coding=" (e.g. encoding="utf-8") counted
#   as an encoding line; and the build's tests passed file text as
#   snapshot_files values, so _finish_build_files had grown a str-to-Path
#   conversion real calls never need: removed, tests rewritten with Paths.
#
# Every new Python file `ace tdd` writes gets the project's licence header.
#
# Today (checked 2026-11-07): this repository requires the two SPDX lines
# at the top of every Python file in acezero/ and tests/
# (tests/test_license_headers.py), and the ACEZero export refuses a file
# without them (its "licence headers" check). ACE writes new
# files without them. Every new file from today's builds lacked the header:
# acezero/utils/build_cost.py, tests/test_build_cost.py,
# tests/test_build_cost_wiring.py, tests/test_main.py and
# tests/test_cognitive_trace_spec_rules.py. Each was stamped by hand
# (with a one-off script); the last was missed and made the
# export refuse the sync. The header is the project's, not ACE's, so it
# comes from the project's config; a project without one is unchanged.
#
# Only files a build creates are stamped, and files whose header the build
# removed. A file that already lacked a header before the build is the
# project's to change, not ACE's. Only .py files: other languages' comment
# syntax differs, and the TypeScript and Go pods are not covered.
#
# 1. acezero/utils/license_header.py (pure, stdlib only)
#    validate_header(lines) -> list[str]
#      [R1] [] when lines is a non-empty list or tuple of str, each a single
#           line starting "#". Otherwise one message per problem, in this
#           order: "license_header must be a list of strings" (and nothing
#           else) when it is not a list or tuple of str; "license_header is
#           empty"; then for each bad line, by 1-based number N:
#           "license_header line N must be one line" when it contains "\n",
#           else "license_header line N must start with '#'".
#    has_header(source, header) -> bool
#      [R2] True when the first len(header) lines of source, after any
#           leading shebang ("#!") or encoding ("# ... coding:" or
#           "coding=") lines, equal header's lines, each compared with
#           trailing whitespace removed. A source shorter than that is
#           False.
#    stamp(source, header) -> str
#      [R3] source unchanged when has_header(source, header). Otherwise the
#           leading shebang and encoding lines, then the header lines each
#           ending "\n", then, when the rest of source is not blank, one
#           blank line and the rest. A blank source gives just the header
#           lines. stamp(stamp(s, h), h) == stamp(s, h).
#    should_stamp(path, before, after, header) -> bool
#      [R4] True only when path (a str) ends ".py", after is a str, not
#           has_header(after, header), and either before is None (the build
#           created the file) or has_header(before, header) (the build
#           removed the header). False for an existing file that already
#           lacked it, for a deleted file (after None) and for other file
#           types.
#
# 2. Wiring, built with --edit
#    acezero/cli/config.py, ProjectConfig
#      [R5] license_header: list[str] | None, from .ace/config.yaml's
#           license_header; None when the key is missing or null. A value
#           that validate_header rejects raises ValueError("license_header:
#           " + "; ".join(errors)) when the config is loaded, as
#           model_ladder's problems do.
#    acezero/cli/main.py, _finish_build_files(config, build_paths,
#    snapshot_files, before=None)
#      [R6] before is {snapshot key: text or None}, the files as they were
#           when the build started (ace tdd's existing `before` dict, which
#           ace tdd now passes). When config.license_header is set, first,
#           before the test-import cleanup and ruff, every snapshot file
#           for which should_stamp(key, before.get(key), its current text,
#           header) is True is rewritten with stamp(). This happens even
#           when the project has no ruff (the function may still return
#           None afterwards).
#      [R7] When config.license_header is None, or before is None, nothing
#           is stamped and the function behaves exactly as today.
#      [R8] When N > 0 files were stamped it prints
#           "  Licence header: stamped N file(s)" before any lint output.
#
# 3. By hand: .ace/config.yaml in this repository gains
#      license_header:
#        - "# SPDX-FileCopyrightText: 2025 Carl Huxley"
#        - "# SPDX-License-Identifier: Apache-2.0"
#    and a stamping script may reuse stamp().
#
# Testing strategy: part 1 with plain strings. Part 2: ProjectConfig.load
# on a temporary project's .ace/config.yaml, as tests/test_cli_config*.py
# do; _finish_build_files called directly with a SimpleNamespace or
# ProjectConfig, real files in tmp_path, and ruff off (tests/conftest.py's
# no_ruff_unless_asked makes the project's ruff None), as
# tests/test_lint_feedback_wiring.py does. Neither needs acezero.cli.factory.

Feature: New Python files from a build carry the project's licence header
  As the maintainer of a project with a required licence header
  I want every Python file ACE creates to be stamped with it
  So that a build never produces a file the project's own checks refuse

  @rule-R1
  Scenario: A valid header has no problems
    When validate_header(["# SPDX-FileCopyrightText: 2025 X", "# SPDX-License-Identifier: Apache-2.0"]) is called
    Then the result is []

  @rule-R1
  Scenario: Every header problem is reported in order
    When validate_header is called with "# x", with [], and with ["# ok", "no hash", "# two\nlines"]
    Then the first result is ["license_header must be a list of strings"]
    And the second is ["license_header is empty"]
    And the third is ["license_header line 2 must start with '#'", "license_header line 3 must be one line"]

  @rule-R1
  Scenario: A list with a non-string is not a list of strings
    When validate_header(["# ok", 3]) is called
    Then the result is ["license_header must be a list of strings"]

  @rule-R2
  Scenario: The header is found after a shebang and an encoding line
    Given header ["# A", "# B"]
    When has_header is called on "#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n# A  \n# B\nx = 1\n"
    Then it is true
    And has_header("# A\nx = 1\n", header) is false, and has_header("# A\n", header) is false

  @rule-R3
  Scenario: Stamping puts the header after the preamble with one blank line
    Given header ["# A", "# B"]
    When stamp is called on "#!/usr/bin/env python\nimport os\n"
    Then the result is "#!/usr/bin/env python\n# A\n# B\n\nimport os\n"

  @rule-R3
  Scenario: Stamping is idempotent and a blank file gets just the header
    Given header ["# A", "# B"]
    When stamp is applied twice to "x = 1\n", and once to "  \n"
    Then the first result is "# A\n# B\n\nx = 1\n" both times
    And the second is "# A\n# B\n"

  @rule-R4
  Scenario: Only new files and files that lost the header are stamped
    Given header ["# A", "# B"]
    Then should_stamp("acezero/new.py", None, "x = 1\n", header) is true
    And should_stamp("acezero/kept.py", "# A\n# B\n\nx = 1\n", "x = 2\n", header) is true
    And should_stamp("acezero/theirs.py", "x = 1\n", "x = 2\n", header) is false
    And should_stamp("acezero/done.py", None, "# A\n# B\n\nx = 1\n", header) is false
    And should_stamp("acezero/gone.py", "x = 1\n", None, header) is false
    And should_stamp("web/app.ts", None, "let x = 1\n", header) is false

  @rule-R5
  Scenario: The header is read from the project config
    Given a project whose .ace/config.yaml has license_header ["# A", "# B"], and another with no license_header
    When ProjectConfig is loaded for each
    Then the first has license_header ["# A", "# B"] and the second None

  @rule-R5
  Scenario: A bad header in the config is refused when it is loaded
    Given a project whose .ace/config.yaml has license_header ["no hash"]
    When ProjectConfig is loaded
    Then it raises ValueError "license_header: license_header line 1 must start with '#'"

  @rule-R6
  Scenario: The end of a build stamps the files it created, even without ruff
    Given a project config with license_header ["# A", "# B"] and no ruff
    And snapshot files "src/new.py" (created by the build, now "x = 1\n") and "src/theirs.py" (before "y = 1\n", now "y = 2\n")
    When _finish_build_files is called with before {"src/new.py": None, "src/theirs.py": "y = 1\n"}
    Then src/new.py is "# A\n# B\n\nx = 1\n" and src/theirs.py is still "y = 2\n"

  @rule-R7
  Scenario: Without a configured header nothing is stamped
    Given a project config with no license_header, and the same files
    When _finish_build_files is called with that before
    Then src/new.py is still "x = 1\n"
    And with license_header set but before None, src/new.py is also left as "x = 1\n"

  @rule-R8
  Scenario: The number of stamped files is printed
    Given a project config with license_header ["# A", "# B"] and two files the build created
    When _finish_build_files is called
    Then stdout contains "  Licence header: stamped 2 file(s)"
    And when no file needs stamping, stdout has no "Licence header" line
