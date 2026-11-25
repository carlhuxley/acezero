# Built via:
#   ace tdd --feature features/state_tracer.feature \
#           --impl acezero/utils/state_checkpoints.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# A test can assert the real local state of the code under test at named
# checkpoints, instead of a model guessing what the state was.
#
# Today (checked 2026-11-01): a test sees only a function's return value
# and side effects. A state transition in the middle of a function (a
# counter after an append, a flag after a lock) can only be asserted by
# exposing it, so a model writing GREEN can claim one that never happens.
#
# Checkpoints are comments in the code under test:
#     queue_length = len(q)  # state: enqueued
#     # state: locked
#     return queue_length
# A trailing comment checks the state after its line runs (queue_length is
# set). A comment on its own line checks the state before the next line of
# code runs, which is the state after the line above it. A comment with no
# code after it in the function checks the state as the function returns.
# Line numbers are never used, so GREEN and REFACTOR edits do not move a
# checkpoint.
#
# 1. Pure functions (acezero/utils/state_checkpoints.py, stdlib only: ast,
#    io, re, textwrap, tokenize; never sys, which ACE's import filter
#    blocks)
#    find_checkpoints(source, first_lineno) -> dict
#      source is one function's source (inspect.getsource; it may be
#      indented, as a method's is), first_lineno the file line its first
#      line is on. Returns {label: (when, line)}, in source order, where
#      line is a file line number and when is:
#        "after"   a "# state: <label>" comment after code on the same
#                  line; line is that line.
#        "before"  the comment alone on its line; line is the next line
#                  that holds code (not a blank or comment-only line).
#        "return"  the comment alone, with no code after it in the
#                  function; line is the comment's own line.
#      Only COMMENT tokens count (tokenize), so "# state: x" inside a
#      string is not a checkpoint. The comment is "#", optional spaces,
#      "state:", optional spaces, then the label, then nothing but spaces.
#      A label is a Python identifier. Raises ValueError, with these exact
#      messages:
#        "duplicate checkpoint 'x' on lines 5 and 9"
#        "invalid checkpoint label 'my-label' on line 5"   (any text after
#                  "state:" that is not one identifier, including none:
#                  "invalid checkpoint label '' on line 5")
#    check_state(label, expected, local_vars) -> dict
#      expected is {name: value}; local_vars is a mapping (frame.f_locals).
#      Reads ONLY the names in expected, in expected's order, each with
#      `name in local_vars` then local_vars[name]; never iterates,
#      copies or calls len() on local_vars. Returns {name: value} for
#      exactly those names when each equals (==) its expected value.
#      Otherwise raises AssertionError for the first name that differs,
#      with exactly:
#        "Checkpoint 'lock_check': expected is_locked=True, actual is_locked=False"
#      or, for a name that is not set:
#        "Checkpoint 'lock_check': expected is_locked=True, but is_locked is not set"
#      Values are written with repr(): expected payload_hash='abc'.
#
# Hand-written after the build (glue). ACE cannot import sys.
#   - acezero/utils/state_tracer.py, StateTracer:
#       expect(func, checkpoints): checkpoints is {label: {name: value}}.
#         func is unwrapped (inspect.unwrap); its checkpoints come from
#         find_checkpoints(inspect.getsource(func), its first line). A
#         label func does not have raises ValueError
#         "no checkpoint 'x' in enqueue". expect may be called for
#         several functions; the first call saves sys.gettrace() and
#         installs the tracer with sys.settrace.
#       The global trace function returns a local one only for frames
#       whose code is an expected function's, and None for every other
#       frame, so no other code is traced line by line. The local one
#       checks each checkpoint every time it is reached (a loop checks it
#       on each pass) with check_state(label, expected, frame.f_locals),
#       keeping the returned dict as observed[label]. Its AssertionError
#       propagates from the traced line, which halts the function there;
#       CPython then removes the trace function.
#       Only the thread that called expect is traced.
#   - tests/conftest.py, fixture trace_state: yields a StateTracer. At
#     teardown it always restores the saved trace function (so coverage's
#     tracer resumes), then, if the test did not already fail on a
#     checkpoint, fails with "Checkpoint 'x' was never reached" for the
#     first expected label never checked. It writes no files.
#   - Tests for this glue: tests/test_state_tracer_fixture.py, by hand:
#     a matching checkpoint passes and leaves sys.gettrace() as it was;
#     a diverging one raises the exact AssertionError from inside the
#     function, so the code after it never runs; an unreached checkpoint
#     fails at teardown; observed holds only the requested names.
#
# Not here:
# - Generated tests using trace_state, or the RED/GREEN prompts telling
#   the model about it: a later spec, once the fixture exists.
# - Target projects (sample-backend): the fixture lives in this repo's
#   tests/conftest.py. Sharing it is a later step.
# - Memory: CPython 3.12 builds the whole frame.f_locals dict when it is
#   read. check_state reads only the requested names from it and keeps no
#   reference to it.
# - Generators, coroutines and threads other than the test's.
#
# Testing strategy:
# - tests/test_state_checkpoints.py holds every scenario here and imports
#   only acezero.utils.state_checkpoints, with one plain from-import. It never
#   imports sys or calls sys.settrace.
# - Function sources are string constants written in the test file. Line
#   numbers in the results follow from first_lineno and the string.
# - "Reads only the names in expected" is checked with a Mapping subclass
#   that records every method called on it.
# - Assert exact results and exact error messages
#   (pytest.raises(..., match=f"^{re.escape(msg)}$")).
#
# Import as:
#   from acezero.utils.state_checkpoints import check_state, find_checkpoints

Feature: Named state checkpoints
  As ACE
  I want tests to assert a function's real local state at named comment checkpoints
  So that a state transition is proved by running the code, not claimed by the model

  Scenario Outline: A checkpoint is found where its comment says
    When find_checkpoints is called with <source> and first_lineno 10
    Then the result is <result>

    Examples:
      | source                                                                                         | result |
      | "def enqueue(q, item):\n    q.append(item)\n    queue_length = len(q)  # state: enqueued\n    return queue_length\n" | {"enqueued": ("after", 12)} |
      | "def enqueue(q, item):\n    q.append(item)\n    # state: appended\n\n    return len(q)\n"     | {"appended": ("before", 14)} |
      | "def enqueue(q, item):\n    q.append(item)\n    # state: done\n"                               | {"done": ("return", 12)} |
      | "def enqueue(q, item):\n    q.append(item)  #state:appended\n    n = len(q)  # state: counted\n    return n\n" | {"appended": ("after", 11), "counted": ("after", 12)} |
      | "def enqueue(q, item):\n    q.append(item)  # just a comment\n    return len(q)\n"            | {} |

  Scenario: An indented method's source is read as it is
    When find_checkpoints is called with "    def push(self, item):\n        self.items.append(item)  # state: pushed\n" and first_lineno 30
    Then the result is {"pushed": ("after", 31)}

  Scenario: A checkpoint inside a string is not a checkpoint
    When find_checkpoints is called with "def f():\n    s = \"# state: fake\"\n    return s  # state: real\n" and first_lineno 1
    Then the result is {"real": ("after", 3)}

  Scenario Outline: A bad checkpoint is refused
    When find_checkpoints is called with <source> and first_lineno 1
    Then ValueError is raised with exactly <message>

    Examples:
      | source                                                                              | message |
      | "def f():\n    a = 1  # state: same\n    b = 2\n    c = 3  # state: same\n"       | "duplicate checkpoint 'same' on lines 2 and 4" |
      | "def f():\n    a = 1  # state: my-label\n"                                        | "invalid checkpoint label 'my-label' on line 2" |
      | "def f():\n    a = 1  # state: two words\n"                                       | "invalid checkpoint label 'two words' on line 2" |
      | "def f():\n    a = 1  # state:\n"                                                 | "invalid checkpoint label '' on line 2" |

  Scenario: The state matches the checkpoint
    When check_state is called with "enqueued", {"queue_length": 2} and local_vars {"queue_length": 2, "q": [1, 2], "item": 2}
    Then the result is {"queue_length": 2}

  Scenario Outline: A local that diverges halts with an exact message
    When check_state is called with "lock_check", <expected> and local_vars <local_vars>
    Then AssertionError is raised with exactly <message>

    Examples:
      | expected                               | local_vars                          | message |
      | {"is_locked": True}                    | {"is_locked": False}                | "Checkpoint 'lock_check': expected is_locked=True, actual is_locked=False" |
      | {"is_locked": True}                    | {"other": 1}                        | "Checkpoint 'lock_check': expected is_locked=True, but is_locked is not set" |
      | {"owner": "abc"}                       | {"owner": "abd"}                    | "Checkpoint 'lock_check': expected owner='abc', actual owner='abd'" |
      | {"is_locked": True, "owner": "abc"}    | {"is_locked": False, "owner": "x"}  | "Checkpoint 'lock_check': expected is_locked=True, actual is_locked=False" |

  Scenario: Only the requested variables are read
    Given local_vars is a recording mapping holding 50 names, among them payload_hash = "abc"
    When check_state is called with "processing", {"payload_hash": "abc"} and that mapping
    Then the result is {"payload_hash": "abc"}
    And the only calls recorded on the mapping are __contains__("payload_hash") and __getitem__("payload_hash"), in that order
