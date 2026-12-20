# Moved 2026-12-20, by hand: the rule now lives in
# acezero/utils/code_extraction.extract_code, the one Python extractor;
# worker_agent and simulation_pod import it as _extract_code, and
# contracts/module_tdd_builder.py (ace project) uses it too.
#
# Built 2026-12-18 (against worker_agent) with:
#   ace tdd --feature features/extract_code_unfenced.feature \
#           --impl acezero/agents/worker_agent.py \
#           --test tests/test_extract_code_unfenced.py
# (--test is needed: worker_agent.py has been built before.)
#
# _extract_code turns a model's whole-file reply into the module's source.
# A reply in a code fence is read from inside the fence. A reply with no
# fence is taken to start with conversational text, and everything before
# the first line that starts with import, from, def, class, async def or @
# is dropped.
#
# A model that replies with the bare module, no fence and no prose, loses
# the module's docstring and every top-level statement before the first
# def or class: constants, registries, logger = ... lines. Found on
# 2026-12-18 by `ace interview` (long-reply-1): gpt-6-luna-pro sent a
# correct 433-line module unfenced, ACE dropped its docstring and
# `CONVERTERS = {}`, and the module failed at import with NameError. Every
# whole-file GREEN or REFACTOR whose model skips the fence hits this.
#
# Rules (acezero/agents/worker_agent.py, _extract_code):
#   [R1] A reply with no code fence whose whole text, stripped, parses as
#        Python and does not start with a bare expression (other than a
#        string, the module docstring) is returned whole, stripped.
#   [R2] Otherwise an unfenced reply keeps today's rule: everything
#        before the first line starting with import, from, def, class,
#        async def or @ is dropped. A reply whose first line is one word
#        ("Sure") followed by code parses as Python, but starts with a bare
#        expression, so R2 applies to it.
#   [R3] A reply with a code fence is read from the fence as before; R1
#        applies only when there is no fence at all.
#
# How the steps map onto the code:
#   from acezero.agents.worker_agent import _extract_code
#   "MODULE" is the module-level constant
#     '"""Units."""\n\nCONVERTERS = {}\n\n\ndef register(function):\n    CONVERTERS[function.__name__] = function\n    return function\n'
#   of the test file.
#
# Pinned text: tests/test_extract_code_inner_fence.py tests fenced replies
# only; they keep passing (R3).
#
# Testing strategy: tests/test_extract_code_unfenced.py, plain strings, no
# model.

Feature: An unfenced whole-file reply keeps its top-level statements

  @rule-R1
  Scenario: A bare module keeps its docstring and constants
    Then _extract_code(MODULE) == MODULE.strip()

  @rule-R1
  Scenario: A bare module starting with a comment keeps it
    Then _extract_code("# units.py\n" + MODULE) == ("# units.py\n" + MODULE).strip()

  @rule-R2
  Scenario: A prose preamble is still dropped
    Then _extract_code("Here is the module:\n\ndef register(function):\n    return function\n") == "def register(function):\n    return function"

  @rule-R2
  Scenario: A one-word preamble is dropped even though it parses
    Then _extract_code("Sure\n\nimport os\n\nX = os.sep\n") == "import os\n\nX = os.sep"

  @rule-R3
  Scenario: A fenced reply is read from its fence
    Then _extract_code("Here it is:\n```python\nX = 1\n```\nDone.") == "X = 1"
