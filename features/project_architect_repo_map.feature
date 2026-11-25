# STATUS (2026-10-17): BUILT on the 3rd ace tdd run (gpt-6-luna). Runs 1-2 hit
# harness bugs: fence parsing and a silent REFACTOR failure, and
# max_tokens. Run 3: both scenarios GREEN; ACE tests kept. Its implementation
# was replaced on review: it passed every file as a seed (empty map), added an
# unbounded _structural_skeleton dump, and stripped docstrings across the file.
#
# Issue #101, follow-up to an earlier commit (IncrementalPlanner RepoMap). Built via
# `ace tdd --impl acezero/contracts/project_architect.py` in the package sandbox
# layout.
#
# ProjectArchitect's prompt today is only "Project spec: {spec}", so in an
# existing repo `ace project` can't reuse or extend modules that are already
# there. Give it an optional project_root and, when that project has Python
# source, a RepoMap section in the user prompt.
#
# Real collaborators (import them by full path; do not fake them):
#   from acezero.contracts.project_architect import ProjectArchitect
#   from acezero.utils.repo_map import build_repo_map
# ProjectArchitect(llm_client, audit_client=None, model_id="unknown", project_root=None)
#   -- project_root is a NEW keyword argument, default None (no map, today's
#   behavior). Keep the existing positional/keyword arguments unchanged.
#   .plan(spec) -> ProjectPlanResult(plan, model_id, elapsed, success, error)
#   It calls self._llm.generate(prompt, system_prompt=...) exactly once and
#   parses result["content"] as JSON: {"modules": [{"name": ..., "description":
#   ..., "depends_on": [...]}]}. A fake llm_client therefore needs only
#   generate(prompt, system_prompt=None) returning
#   {"content": '{"modules": [{"name": "m", "description": "d", "depends_on": []}]}'}
#   and can record the prompt it was given.
# build_repo_map(src_root, seeds, budget_chars=REPO_MAP_BUDGET_CHARS, *, focus=(), test_root=None) -> str
#   returns "" when there is nothing to map. For the architect there is no
#   build target, so pass seeds=[] and focus=sorted(src_root.rglob("*.py")).
#   src_root is project_root / "src" when that directory exists, else
#   project_root.
# The map goes in the user prompt (not the system prompt) under the heading
#   Existing code in this repository (structure only, bodies elided):
# followed by the map in a ```python fence. When the map is empty (no
# project_root, or no .py files) that heading must not appear at all.

Feature: Project Architect Repository Map Context
  As an AI software architect
  I want to see a structural map of the existing repository
  So that I can design implementation plans that integrate safely with existing modules

  Scenario: Architect includes a repository map when planning in a brownfield project
    Given an existing project directory with a module "src/auth.py" containing "class Authenticator:"
    And a ProjectArchitect initialized for this project
    When the architect drafts a plan for the specification "Add password reset"
    Then the prompt context sent to the model must include the repository map
    And the repository map in the prompt must contain the structural skeleton of "src/auth.py"
    And the repository map in the prompt must contain "class Authenticator"
    And the prompt must contain the project specification "Add password reset"

  Scenario: Architect plans normally for a greenfield project with no existing code
    Given a completely empty project directory
    And a ProjectArchitect initialized for this project
    When the architect drafts a plan for the specification "Build a new CLI tool"
    Then the prompt context sent to the model must include the project specification
    And the architect must not crash attempting to build a repository map
    And the prompt should not contain a populated repository map section
