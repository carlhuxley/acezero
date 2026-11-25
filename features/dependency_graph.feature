# Built via:
#   ace tdd --feature features/dependency_graph.feature \
#           --impl acezero/utils/dependency_graph.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# The import graph is right for both import styles, and a build's prompts
# can be bounded to the target's 1-degree neighbourhood: what it imports and
# what imports it.
#
# Today (checked 2026-11-03):
# - scan(src_root, repo_root) resolves a dotted import only against the
#   repo root (_module_to_relpath: "a.b" -> <repo>/a/b.py). A project that
#   imports through its source root, run with PYTHONPATH=src (ACE's
#   `sandbox_layout: flat`), gets no edges at all: sample-judge scans to 17
#   modules and 0 edges ("from discovery_tree import DiscoveryTree" looks
#   for <repo>/discovery_tree.py), and its saved
#   .ace/architecture_graph.json has 0 edges too. acezero and
#   sample-backend import "from src.x import ..." and scan correctly
#   (sample-backend: 6 modules, 4 edges). RepoMap's own resolver
#   (acezero/utils/repo_map.py, _Index) already accepts both styles.
# - RED and GREEN never see which modules import the one they change.
#   collaborator_context (acezero/cli/factory.py, #83) gives them the target's,
#   the --edit files' and the feature's own imports; RepoMap adds a
#   module's importers, but only for the planner (IncrementalPlanner,
#   ProjectArchitect). So GREEN can change a signature without seeing a
#   call site.
# - The saved graph is not used for this: it exists only where the
#   pre-commit hook (acezero) or `ace project` wrote it, and goes
#   stale while GREEN edits files. scan() reads the whole of ACE's src/ in
#   a fraction of a second, so the neighbourhood is always computed live.
#
# 1. scan resolves both import styles (acezero/utils/dependency_graph.py)
#    _module_to_relpath(dotted, repo_root, src_root=None) tries, in order:
#    <repo_root>/<a/b>.py, <repo_root>/<a/b>/__init__.py, then, when
#    src_root is given, <src_root>/<a/b>.py and <src_root>/<a/b>/__init__.py.
#    The first file that exists wins; its path is returned relative to
#    repo_root, as today. scan passes its src_root through
#    _resolve_imports. The repo root comes first, so every graph that
#    resolves today resolves the same way; a name found under neither is
#    stdlib or third-party and is dropped, as today.
#
# 2. neighbourhood(graph, target, max_depth=1) -> list[dict]
#    Pure: it reads only graph (a DependencyGraph), never the disk.
#    target is a repo-relative posix path. Returns one dict per module,
#    {"path": str, "reason": str, "depth": int}, in this order:
#      - {"path": target, "reason": "target", "depth": 0};
#      - "dependency": modules reached by following depends_on from target,
#        breadth-first, up to max_depth steps, sorted by (depth, path);
#      - "caller": modules reached by following depends_on backwards (the
#        modules that import target, then the ones importing those), up to
#        max_depth steps, sorted by (depth, path).
#    Each module appears once, at its smallest depth; a module that is
#    both a dependency and a caller (an import cycle) is listed once, as a
#    dependency. A target the graph does not hold (a module not written
#    yet) gives just its "target" entry. max_depth 0 gives just the target;
#    a negative max_depth raises ValueError("max_depth must be >= 0").
#
# Hand-written after the build (glue). acezero.cli.factory cannot be imported
# in ACE's sandbox.
#   - TDDRunHandle.collaborator_context adds the target's callers:
#     neighbourhood(scan(src_dir, repo_root=project_root), target,
#     max_depth=1)'s "caller" entries, rendered with summarize_collaborators
#     (bodies elided) under the heading "Modules that import <target>
#     (their uses must keep working):", after everything it renders today
#     and within the same _COLLABORATOR_CONTEXT_BUDGET, so callers are the
#     first thing dropped when it is full. A scan error leaves the context
#     as it is today.
#   - Regenerate sample-judge's .ace/architecture_graph.json once (its saved
#     graph has 0 edges).
#   - Tests: tests/test_dependency_graph_wiring.py, by hand.
#
# Not here:
# - Reading .ace/architecture_graph.json for prompts, and a fallback when
#   it is missing: the neighbourhood is scanned live.
# - A max_depth for RepoMap (still bounded by size, not depth), and depth
#   > 1 in prompts.
# - Imports of a module through a package's re-exports
#   (`from pkg import name` where pkg/__init__.py imports it): mapped to
#   pkg/__init__.py, as today.
#
# Testing strategy:
# - tests/test_dependency_graph.py (existing) holds every scenario here
#   and imports only acezero.utils.dependency_graph, with one plain
#   from-import.
# - Scan scenarios build their source trees in tmp_path; neighbourhood
#   scenarios build a DependencyGraph in memory and touch no disk.
# - Call functions with keyword arguments named exactly as above; assert
#   exact lists of dicts and exact depends_on lists.
#
# Import as:
#   from acezero.utils.dependency_graph import DependencyGraph, ModuleNode, neighbourhood, scan

Feature: An accurate import graph and a target's 1-degree neighbourhood
  As ACE
  I want the import graph right for both import styles, and a target's direct dependencies and callers
  So that a build's prompts show what the changed module uses and what uses it, and nothing else

  Scenario: A project that imports through its source root gets its edges
    Given a tmp_path repo with src/discovery_tree.py holding "class DiscoveryTree:\n    pass\n" and src/orchestrator.py holding "from discovery_tree import DiscoveryTree\n"
    When scan is called with src_root=<repo>/src and repo_root=<repo>
    Then the module "src/orchestrator.py" depends_on ["src/discovery_tree.py"]
    And the module "src/discovery_tree.py" depends_on []

  Scenario: A project that imports through the repo root still resolves as before
    Given a tmp_path repo with acezero/__init__.py, src/workspace_isolation.py holding "class Workspace:\n    pass\n" and src/api.py holding "from src.workspace_isolation import Workspace\n"
    When scan is called with src_root=<repo>/src and repo_root=<repo>
    Then the module "src/api.py" depends_on ["src/workspace_isolation.py"]

  Scenario Outline: Imports outside the project are dropped in both styles
    Given a tmp_path repo with src/m.py holding <source> and src/local.py holding "X = 1\n"
    When scan is called with src_root=<repo>/src and repo_root=<repo>
    Then the module "src/m.py" depends_on <depends_on>

    Examples:
      | source                                                                  | depends_on         |
      | "import os\nimport sys\nfrom pydantic import BaseModel\nimport local\n" | ["src/local.py"]   |
      | "import os\nfrom typing import Any\n"                                    | []                 |
      | "from local import X\nfrom json import dumps\n"                          | ["src/local.py"]   |

  Scenario: The repo root wins when a name exists in both places
    Given a tmp_path repo with util.py, src/util.py and src/m.py holding "import util\n"
    When scan is called with src_root=<repo>/src and repo_root=<repo>
    Then the module "src/m.py" depends_on ["util.py"]

  Scenario: The 1-degree neighbourhood of a target
    Given a DependencyGraph G with modules:
      | path                          | depends_on                                      |
      | src/services/user_service.py  | ["src/db/repository.py", "src/utils/crypto.py"] |
      | src/db/repository.py          | ["src/db/engine.py"]                            |
      | src/db/engine.py              | []                                              |
      | src/utils/crypto.py           | []                                              |
      | src/api/routes/user_router.py | ["src/services/user_service.py"]                |
      | src/api/app.py                | ["src/api/routes/user_router.py"]               |
      | src/billing/stripe_client.py  | ["src/utils/crypto.py"]                         |
    When neighbourhood is called with graph=G and target="src/services/user_service.py"
    Then the result is [{"path": "src/services/user_service.py", "reason": "target", "depth": 0}, {"path": "src/db/repository.py", "reason": "dependency", "depth": 1}, {"path": "src/utils/crypto.py", "reason": "dependency", "depth": 1}, {"path": "src/api/routes/user_router.py", "reason": "caller", "depth": 1}]

  Scenario: Depth 2 reaches one step further each way
    When neighbourhood is called with graph=G, target="src/services/user_service.py" and max_depth=2
    Then the result is [{"path": "src/services/user_service.py", "reason": "target", "depth": 0}, {"path": "src/db/repository.py", "reason": "dependency", "depth": 1}, {"path": "src/utils/crypto.py", "reason": "dependency", "depth": 1}, {"path": "src/db/engine.py", "reason": "dependency", "depth": 2}, {"path": "src/api/routes/user_router.py", "reason": "caller", "depth": 1}, {"path": "src/api/app.py", "reason": "caller", "depth": 2}]

  Scenario Outline: Edge cases
    Given G as above, and a DependencyGraph C in which src/a.py depends_on ["src/b.py"] and src/b.py depends_on ["src/a.py"]
    When neighbourhood is called with graph=<graph>, target=<target> and max_depth=<max_depth>
    Then the result is <result>

    Examples:
      | graph | target                         | max_depth | result |
      | G     | "src/services/user_service.py" | 0         | [{"path": "src/services/user_service.py", "reason": "target", "depth": 0}] |
      | G     | "src/new_module.py"            | 1         | [{"path": "src/new_module.py", "reason": "target", "depth": 0}] |
      | C     | "src/a.py"                     | 1         | [{"path": "src/a.py", "reason": "target", "depth": 0}, {"path": "src/b.py", "reason": "dependency", "depth": 1}] |

  Scenario: A negative depth is refused
    When neighbourhood is called with graph=G, target="src/services/user_service.py" and max_depth=-1
    Then ValueError is raised with exactly "max_depth must be >= 0"
