# Built via `ace tdd --impl acezero/core/curator/module.py --edit
# acezero/agents/worker_agent.py` in the package sandbox layout.
#
# Real failure this addresses (ACE-loop wiring, not a prompt fix): building
# tdd_cycle_runner.py, all 6 cycles' RED tests built DeltaBullet without its
# required `section` field. The Reflector diagnosed exactly that every cycle
# and the Curator recorded it every cycle -- in strategies_and_hard_rules /
# troubleshooting. But WorkerAgent's RED (test-writing) prompt reads ONLY the
# "test_assertion_rules" section, and the Curator's synthesis prompt never
# offers that section, so no test-writing lesson could ever reach RED.
# Second defect on the same path: WorkerAgent._get_test_bullets returns the
# learned bullets INSTEAD of _DEFAULT_TEST_RULES, so the first learned test
# lesson would silently drop every built-in test rule.
#
# Real collaborators (import by full path):
#   from acezero.core.curator.module import Curator
#     Curator(playbook_manager, llm_client=<obj with .generate(prompt=..., system_prompt=..., temperature=...) -> {"content": str}>)
#     ._build_synthesis_prompt(reflector_output=..., playbook=..., playbook_stats=..., task_context=None) -> str
#     ._parse_synthesis(content: str, task_context=None) -> (list[DeltaBullet], str)
#   from acezero.agents.worker_agent import WorkerAgent, _DEFAULT_TEST_RULES
#     WorkerAgent(llm_client, playbook_manager=<obj with get_bullets(section) -> list[str]>)
#     ._get_test_bullets() -> list[str]
#   from acezero.storage.schemas import ReflectorOutput, DeltaBullet
#   from acezero.playbook.manager import PlaybookManager   # PlaybookManager(storage_path=str(tmp_path))
#     .get_or_create_playbook("proj") creates sections incl. "test_assertion_rules"

Feature: Test-writing lessons reach the RED phase
  As the ACE learning loop
  I want the Curator to file lessons about writing tests where the test-writing phase reads them
  So that a test-fixture mistake the Reflector diagnosed is not repeated on the next cycle

  Scenario: The synthesis prompt offers test_assertion_rules and says who reads it
    Given a Curator over a real PlaybookManager holding playbook "proj"
    When _build_synthesis_prompt is called with a ReflectorOutput whose root_cause is "test built DeltaBullet without its required section field"
    Then the prompt contains "test_assertion_rules"
    And the prompt says that section is read when writing tests (the RED phase)

  Scenario: A synthesized test_assertion_rules bullet is parsed into that section
    Given a Curator
    When _parse_synthesis is called with a response containing "#### Section: test_assertion_rules" followed by "- Build every pydantic fixture from the real schema's required fields"
    Then it returns one DeltaBullet whose section is "test_assertion_rules"

  Scenario: Learned test rules are added to the built-in defaults, not substituted for them
    Given a WorkerAgent whose playbook_manager.get_bullets("test_assertion_rules") returns ["Build fixtures from the real schema"]
    When _get_test_bullets() is called
    Then the result contains "Build fixtures from the real schema"
    And the result contains every entry of _DEFAULT_TEST_RULES

  Scenario: With no learned test rules the defaults are returned unchanged
    Given a WorkerAgent whose playbook_manager.get_bullets("test_assertion_rules") returns []
    When _get_test_bullets() is called
    Then the result equals _DEFAULT_TEST_RULES

  Scenario: A learned rule identical to a default is not duplicated
    Given a WorkerAgent whose playbook_manager.get_bullets("test_assertion_rules") returns [_DEFAULT_TEST_RULES[0]]
    When _get_test_bullets() is called
    Then _DEFAULT_TEST_RULES[0] appears exactly once in the result
