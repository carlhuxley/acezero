# STATUS (2026-10-17): BUILT in one ace tdd run (gpt-6-luna), 2/2 scenarios GREEN
# first try -- the first run with diff_editing on: GREEN patched with
# SEARCH/REPLACE (+41/-5, docstrings and comments intact). ACE tests and
# implementation kept; host review fixed two spec misses: embed=None skipped
# ranking instead of using the local embedder (dead in production), and it
# embedded whole files instead of path + docstring.
#
# A follow-up to project_architect_repo_map.feature. Build via `ace tdd --impl
# acezero/contracts/project_architect.py` in the package sandbox layout. First
# live run with `diff_editing: true`: GREEN must edit the existing module
# with SEARCH/REPLACE blocks; nothing outside _repo_map / __init__ changes.
#
# ProjectArchitect has no build target, so its RepoMap gets every module as
# a focus module and the 32k-char budget truncates in path order (33 of 182
# modules on this repo). Rank the focus list by semantic relevance to the
# spec instead, so the budget fills with the most relevant modules first.
#
# Current code (acezero/contracts/project_architect.py), to be changed:
#     def _generate_plan(self, spec: str) -> list[dict]:
#         prompt = _PROMPT.format(spec=spec)
#         repo_map = self._repo_map()
#         ...
#     def _repo_map(self) -> str:
#         ...
#         return build_repo_map(src_root, seeds=[], focus=sorted(src_root.rglob("*.py")))
# build_repo_map maps focus modules first, IN THE ORDER GIVEN, until its
# budget runs out -- so only the focus list's order has to change.
#
# Real collaborators (import them by full path; do not fake them):
#   from acezero.contracts.project_architect import ProjectArchitect
# ProjectArchitect(llm_client, audit_client=None, model_id="unknown",
#                  project_root=None, embed=None)
#   -- embed is a NEW keyword argument: a callable str -> list[float].
#   Default None means the local embedding service:
#     from acezero.utils.embedding import get_embedding_service
#     get_embedding_service().embed_text(text)
#   Keep every existing argument unchanged.
#   .plan(spec) calls llm_client.generate(prompt, system_prompt=...) once;
#   a fake llm_client needs only generate(prompt, system_prompt=None) ->
#   {"content": '{"modules": [{"name": "m", "description": "d", "depends_on": []}]}'}
#   and can record the prompt. In the prompt, each mapped module starts with a
#   line "# src/<path>.py" (e.g. "# src/zzz_auth.py").
# Ranking: embed the spec once, and for each module the text
#   "<path relative to project_root>\n<module docstring or empty>".
#   Order focus modules by cosine similarity to the spec, highest first;
#   ties keep path order. A test can pass a fake embed, e.g. one returning
#   [1.0, 0.0] when "password" is in the text and [0.0, 1.0] otherwise.
# If embed raises or returns an empty vector for the spec, keep path order:
#   ranking is best-effort and must never fail planning.

Feature: ProjectArchitect ranks its RepoMap by relevance to the spec

  Scenario: The module most relevant to the spec is mapped first
    Given a project with "src/aaa_billing.py" whose docstring is "Invoices and payments."
    And "src/zzz_auth.py" whose docstring is "Login and password handling."
    And a ProjectArchitect for that project with an embed that scores "password" texts as similar
    When the architect plans "Add password reset"
    Then "# src/zzz_auth.py" appears in the prompt before "# src/aaa_billing.py"

  Scenario: Planning falls back to path order when embedding fails
    Given a project with "src/aaa_billing.py" and "src/zzz_auth.py"
    And a ProjectArchitect for that project whose embed raises RuntimeError
    When the architect plans "Add password reset"
    Then planning succeeds
    And "# src/aaa_billing.py" appears in the prompt before "# src/zzz_auth.py"
