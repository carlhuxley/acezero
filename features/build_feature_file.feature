# Built via:
#   ace tdd --feature features/build_feature_file.feature \
#           --impl acezero/mcp/tools.py \
#           --test tests/test_build_feature_file.py
#
# The MCP build_feature tool, given a feature_file, today hands the pod only
# GherkinFeatureBridge.parse(path).as_requirement(): the title and
# "<scenario name> (N steps)" per scenario, never the steps. The pod then
# invents the function names, inputs and expected values. Seen with a Rust
# word-count feature: feature_file built most_frequent_word and no
# word_counts, and still reported success; the same text passed as
# `feature` built what the steps said. Every language takes this path.
#
# as_requirement() and PolyglotTDDRunner.run_from_feature stay as they are:
# keeping step text out of the prompt there is deliberate (the clean-room
# air gap; see tests/test_clean_room_air_gap.py). Only build_feature
# changes.
#
# Today, in ACETools._handle_build_feature (acezero/mcp/tools.py):
#   if args.get("feature_file"):
#       spec = GherkinFeatureBridge.parse(Path(args["feature_file"]))
#       requirement = spec.as_requirement()
#   elif args.get("feature"):
#       requirement = args["feature"]
#   name = args.get("name") or _slugify(requirement)
#   ... runner.run(feature_requirement=requirement, test_file=test_file,
#                  implementation_file=implementation_file, languages=[language])
# and the result dict's "requirement" is that requirement.
# PolyglotTDDRunner.run takes a keyword exact_only (default False): True
# skips a language only when an existing test is a certain duplicate, as
# run_from_feature does (features/polyglot_feature_exact_skip.feature). A
# whole feature's text overlaps existing tests easily, so feature_file
# builds use exact_only=True.
#
# Test doubles: copy tests/test_mcp_build_feature_language.py's fixtures
# (tests never import from another test module):
#   tools = ACETools(playbook_id="pb1"); tools._audit =
#     LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")
#   PolyglotTDDRunner patched at
#     "acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner" (runner_cls);
#     runner_cls.return_value.run.return_value = PolyglotRunResult(
#       language_results={"rust": LanguageRunResult(language="rust",
#         red=PhaseResult(passed=False, output="", error="AssertionError (expected RED)"),
#         green=PhaseResult(passed=True, output="ok", error=None),
#         refactor=PhaseResult(passed=True, output="ok"), cycles_to_green=1)},
#       efficiency_report=EfficiencyReport())
#     (use the same language as the call's "language");
#   "acezero.agents.polyglot_pod_builder.build_pod_kwargs" patched to
#     return {}.
#   The run call is runner_cls.return_value.run.call_args; its kwargs hold
#   feature_requirement, test_file, implementation_file, languages and,
#   when passed, exact_only.
#   Fixture file tmp_path / "word_count.feature" holds exactly
#     WORD_COUNT = (
#       "Feature: Word count\n"
#       "  Scenario: Words are counted case-insensitively\n"
#       "    Given the text \"The cat and the hat\"\n"
#       "    When word_counts(text) is called\n"
#       "    Then \"the\" is 2\n"
#     )
#   Calls are tools._handle_build_feature({...}) with "project_path":
#   str(tmp_path) and "language": "rust" unless a scenario says otherwise.
#
# Rules:
#   [R1] With feature_file, build_feature still parses the file with
#        GherkinFeatureBridge.parse (a file with no "Feature:" line returns
#        {"success": False, "error": ...} and the runner is never called),
#        then passes the file's text exactly as read
#        (Path.read_text(encoding="utf-8")) as feature_requirement, with
#        exact_only=True. The result's "requirement" is that text.
#   [R2] With feature_file and no "name", the name is the file's stem, so
#        word_count.feature gives tests/word_count_test.rs and
#        src/word_count.rs for rust. An explicit "name" still wins.
#   [R3] The input schema's descriptions say so, exactly:
#        feature_file: "Path to a .feature file to build from. The pod gets
#        the file's full text, steps included. Takes precedence over
#        'feature'."
#        name: "Module/feature name used for generated file names (e.g.
#        'user_auth' -> user_auth.py / test_user_auth.py). Defaults to the
#        .feature file's name, or is derived from the feature text."
#   [R4] Unchanged: with "feature" text the runner gets that text as
#        feature_requirement and no exact_only argument, and the name is
#        still _slugify(text). GherkinFeatureBridge.as_requirement() and
#        PolyglotTDDRunner.run_from_feature still give the pod only the
#        title and scenario names with step counts.

Feature: build_feature gives the pod the feature file's steps
  As someone building from a .feature file through MCP
  I want the pod to see every scenario's steps
  So that it builds the functions and values the feature describes

  @rule-R1
  Scenario: The pod gets the feature file's full text
    Given tmp_path / "word_count.feature" holds WORD_COUNT
    When build_feature is called with "feature_file": str(tmp_path / "word_count.feature")
    Then the run call's feature_requirement == WORD_COUNT
    And the run call's exact_only is True
    And the result's "requirement" == WORD_COUNT
    And the result's "success" is True

  @rule-R1
  Scenario: A file with no Feature line is still refused
    Given tmp_path / "broken.feature" holds "  Scenario: x\n    Given y\n"
    When build_feature is called with "feature_file": str(tmp_path / "broken.feature")
    Then the result's "success" is False and it has an "error"
    And runner_cls.return_value.run was never called

  @rule-R2
  Scenario: The file's name names the generated files
    Given tmp_path / "word_count.feature" holds WORD_COUNT
    When build_feature is called with "feature_file": str(tmp_path / "word_count.feature") and no "name"
    Then the run call's test_file == tmp_path / "tests" / "word_count_test.rs"
    And the run call's implementation_file == tmp_path / "src" / "word_count.rs"

  @rule-R2
  Scenario: An explicit name still wins over the file's name
    Given tmp_path / "word_count.feature" holds WORD_COUNT
    When build_feature is called with "feature_file": str(tmp_path / "word_count.feature") and "name": "counter"
    Then the run call's implementation_file == tmp_path / "src" / "counter.rs"

  @rule-R3
  Scenario: The schema describes feature_file and name
    When tools.get_tool_definitions() is read
    Then the build_feature tool's inputSchema["properties"]["feature_file"]["description"] == "Path to a .feature file to build from. The pod gets the file's full text, steps included. Takes precedence over 'feature'."
    And its inputSchema["properties"]["name"]["description"] == "Module/feature name used for generated file names (e.g. 'user_auth' -> user_auth.py / test_user_auth.py). Defaults to the .feature file's name, or is derived from the feature text."

  @rule-R4
  Scenario: Feature text is passed through unchanged
    When build_feature is called with "feature": "Add two numbers and return the sum", "language": "go" (the run's result uses language "go")
    Then the run call's feature_requirement == "Add two numbers and return the sum"
    And "exact_only" is not in the run call's kwargs
    And the run call's implementation_file == tmp_path / "src" / "add_two_numbers_and_return_the.go"

  @rule-R4
  Scenario: run_from_feature still keeps step text out of the prompt
    Given tmp_path / "word_count.feature" holds WORD_COUNT
    And pod = MagicMock() with run_red returning PhaseResult(passed=False, output="FAIL"), run_green and run_refactor returning PhaseResult(passed=True, output="ok"), and token_usage returning [TokenUsage(cycle_number=1, input_tokens=1, output_tokens=0)]
    And factory = MagicMock() whose create returns pod
    When PolyglotTDDRunner(factory).run_from_feature(feature_path=tmp_path / "word_count.feature", languages=["python"], test_file=tmp_path / "test_wc.py", implementation_file=tmp_path / "wc.py") is called (the real runner, from acezero.agents.polyglot_tdd_runner, not the patched one)
    Then pod.run_red.call_args.args[0].feature_requirement == "Word count. Scenarios: Words are counted case-insensitively (3 steps)"
    And GherkinFeatureBridge.parse(tmp_path / "word_count.feature").as_requirement() is that same string
