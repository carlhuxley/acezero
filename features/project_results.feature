# Issue #118, step 1 of splitting acezero/cli/project_builder.py (see
# the project builder's behaviour spec, rule "Public results and
# status values"). Build in two passes:
#   Pass 1, the new module ([R1]-[R5]):
#   ace tdd --feature features/project_results.feature
#     --impl acezero/cli/project_results.py
#     --test tests/test_project_results.py
#     --scenario "ModuleStatus has the four status values"
#     --scenario "A ModuleOutcome has defaults and serializes its status as a string"
#     --scenario "A build succeeds only when every module is built or skipped"
#     --scenario "A failed assembly fails the build, an assembly not run does not"
#     --scenario "The payload lists the modules and the overall success"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2, project_builder.py uses it ([R6]):
#   ace tdd --feature features/project_results.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_project_results_wiring.py
#     --scenario "project_builder uses the result types of project_results"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 5 of 5 (2026-11-15, $0.05; 1 already satisfied). Review:
#   behaviour identical to the old definitions; by hand, a meaningless
#   module docstring replaced and the old field comments restored.
#   Pass 2 built 1 of 1 (2026-11-15, $0.02, 16m, mostly the sandbox guard
#   running 27 other test files): exactly the import line and the three
#   deletions, nothing else.
#
# The result types of ace project move to their own module, unchanged.
#
# Today (checked 2026-11-15 at an earlier commit): acezero/cli/project_builder.py
# defines ModuleStatus, ModuleOutcome and ProjectBuildResult at its top,
# next to ProjectBuilder. cmd_project (acezero/cli/main.py) and the MCP
# build_project tool read result.success and result.to_payload();
# tests/test_project_builder.py imports ModuleStatus from project_builder.
#
# acezero/cli/project_results.py (new), stdlib only (dataclasses, enum),
# defines exactly these three public names:
#   class ModuleStatus(StrEnum)
#   @dataclass class ModuleOutcome
#   @dataclass class ProjectBuildResult
# Tests construct them directly; no doubles are needed.
#
# Pass 2: acezero/cli/project_builder.py deletes its own definitions and
# imports them with this exact line, so that existing imports from
# project_builder keep working:
#   from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult
#
# Rules:
#   [R1] ModuleStatus is a StrEnum with exactly four members, in this order:
#        BUILT = "built", FAILED = "failed", BLOCKED = "blocked",
#        SKIPPED = "skipped".
#   [R2] ModuleOutcome is a dataclass with fields, in this order:
#        name: str, status: ModuleStatus, contract_id: str | None = None,
#        cycles: int = 0, error: str | None = None, learned: int = 0,
#        strategy: str = "batch". Its to_dict() returns a dict with keys in
#        that same order, holding the field values except that status is
#        the member's string value.
#   [R3] ProjectBuildResult is a dataclass with fields, in this order:
#        outcomes: list[ModuleOutcome], assembly_passed: bool | None = None,
#        assembly_failures: list[str] (default a new empty list per
#        instance), dependency_graph_path: str | None = None.
#   [R4] ProjectBuildResult.success is a read-only property: True when every
#        outcome's status is BUILT or SKIPPED (also when there are no
#        outcomes) and assembly_passed is not False; otherwise False.
#   [R5] ProjectBuildResult.to_payload() returns a dict with keys, in this
#        order: "modules" (each outcome's to_dict(), in order),
#        "assembly_passed", "assembly_failures", "dependency_graph_path",
#        "success".
#   [R6] acezero/cli/project_builder.py defines none of the three types
#        itself: ModuleStatus, ModuleOutcome and ProjectBuildResult in
#        project_builder are the very objects of project_results.

Feature: The result types of ace project in their own module
  As the code that runs and reports ace project builds
  I want the build result types in a small module of their own
  So that ProjectBuilder can be split without every part importing it

  @rule-R1
  Scenario: ModuleStatus has the four status values
    When the members of ModuleStatus are listed
    Then they are BUILT, FAILED, BLOCKED and SKIPPED, in that order
    And their values are "built", "failed", "blocked" and "skipped"
    And ModuleStatus.FAILED == "failed" is True
    And ModuleStatus("skipped") is ModuleStatus.SKIPPED

  @rule-R2
  Scenario: A ModuleOutcome has defaults and serializes its status as a string
    Given ModuleOutcome("api", ModuleStatus.BUILT)
    Then its contract_id is None, cycles 0, error None, learned 0 and strategy "batch"
    And its to_dict() is exactly {"name": "api", "status": "built", "contract_id": None, "cycles": 0, "error": None, "learned": 0, "strategy": "batch"}
    And list(its to_dict()) is ["name", "status", "contract_id", "cycles", "error", "learned", "strategy"]
    And ModuleOutcome("db", ModuleStatus.FAILED, contract_id="db-1", cycles=2, error="boom", learned=3, strategy="iterative").to_dict() is {"name": "db", "status": "failed", "contract_id": "db-1", "cycles": 2, "error": "boom", "learned": 3, "strategy": "iterative"}
    And the "status" value in to_dict() has type str, not ModuleStatus

  @rule-R3 @rule-R4
  Scenario: A build succeeds only when every module is built or skipped
    Given outcomes for "a" BUILT and "b" SKIPPED
    Then ProjectBuildResult(outcomes) has success True
    And its assembly_passed is None, assembly_failures [] and dependency_graph_path None
    And ProjectBuildResult([]) has success True
    And with an extra outcome "c" FAILED, success is False
    And with an extra outcome "c" BLOCKED instead, success is False
    And two ProjectBuildResult([]) objects do not share one assembly_failures list

  @rule-R4
  Scenario: A failed assembly fails the build, an assembly not run does not
    Given outcomes for "a" BUILT
    Then with assembly_passed None, success is True
    And with assembly_passed True, success is True
    And with assembly_passed False and assembly_failures ["2 failed"], success is False

  @rule-R5
  Scenario: The payload lists the modules and the overall success
    Given ProjectBuildResult([ModuleOutcome("db", ModuleStatus.BUILT, contract_id="db-1", cycles=1), ModuleOutcome("api", ModuleStatus.BLOCKED, error="blocked by failed dependency: db")], assembly_passed=None, dependency_graph_path=".ace/architecture_graph.json")
    When to_payload() is called
    Then it is exactly {"modules": [{"name": "db", "status": "built", "contract_id": "db-1", "cycles": 1, "error": None, "learned": 0, "strategy": "batch"}, {"name": "api", "status": "blocked", "contract_id": None, "cycles": 0, "error": "blocked by failed dependency: db", "learned": 0, "strategy": "batch"}], "assembly_passed": None, "assembly_failures": [], "dependency_graph_path": ".ace/architecture_graph.json", "success": False}
    And list(its keys) is ["modules", "assembly_passed", "assembly_failures", "dependency_graph_path", "success"]

  @rule-R6
  Scenario: project_builder uses the result types of project_results
    Given acezero.cli.project_builder and acezero.cli.project_results are imported
    Then project_builder.ModuleStatus is project_results.ModuleStatus
    And project_builder.ModuleOutcome is project_results.ModuleOutcome
    And project_builder.ProjectBuildResult is project_results.ProjectBuildResult
    And the source of acezero/cli/project_builder.py contains "from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult"
    And the source of acezero/cli/project_builder.py contains no line starting with "class ModuleStatus", "class ModuleOutcome" or "class ProjectBuildResult"
