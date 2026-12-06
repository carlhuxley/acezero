# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_build_feature_file_passes_word_count_steps_to_rust_runner(tmp_path):
    from unittest.mock import patch

    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.polyglot_tdd_runner import LanguageRunResult, PolyglotRunResult
    from acezero.analytics.token_efficiency import EfficiencyReport
    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    WORD_COUNT = (
        "Feature: Word count\n"
        "  Scenario: Words are counted case-insensitively\n"
        '    Given the text "The cat and the hat"\n'
        "    When word_counts(text) is called\n"
        '    Then "the" is 2\n'
    )
    feature_file = tmp_path / "word_count.feature"
    feature_file.write_text(WORD_COUNT, encoding="utf-8")

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")

    run_result = PolyglotRunResult(
        language_results={
            "rust": LanguageRunResult(
                language="rust",
                red=PhaseResult(
                    passed=False,
                    output="",
                    error="AssertionError (expected RED)",
                ),
                green=PhaseResult(passed=True, output="ok", error=None),
                refactor=PhaseResult(passed=True, output="ok"),
                cycles_to_green=1,
            )
        },
        efficiency_report=EfficiencyReport(),
    )

    with (
        patch(
            "acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner"
        ) as runner_cls,
        patch(
            "acezero.agents.polyglot_pod_builder.build_pod_kwargs",
            return_value={},
        ),
    ):
        runner_cls.return_value.run.return_value = run_result
        result = tools._handle_build_feature(
            {
                "feature_file": str(feature_file),
                "project_path": str(tmp_path),
                "language": "rust",
            }
        )

    run_kwargs = runner_cls.return_value.run.call_args.kwargs
    assert run_kwargs["feature_requirement"] == WORD_COUNT
    assert run_kwargs["exact_only"] is True
    assert result["requirement"] == WORD_COUNT
    assert result["success"] is True


def test_build_feature_file_without_feature_line_is_rejected_before_runner(tmp_path):
    from unittest.mock import patch

    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    feature_file = tmp_path / "broken.feature"
    feature_file.write_text("  Scenario: x\n    Given y\n", encoding="utf-8")

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")

    with (
        patch("acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner") as runner_cls,
        patch("acezero.agents.polyglot_pod_builder.build_pod_kwargs", return_value={}),
    ):
        result = tools._handle_build_feature(
            {
                "feature_file": str(feature_file),
                "project_path": str(tmp_path),
                "language": "rust",
            }
        )

    assert result["success"] is False
    assert "error" in result
    runner_cls.return_value.run.assert_not_called()


def test_build_feature_file_uses_feature_stem_for_rust_paths_when_name_omitted(tmp_path):
    from unittest.mock import patch

    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.polyglot_tdd_runner import LanguageRunResult, PolyglotRunResult
    from acezero.analytics.token_efficiency import EfficiencyReport
    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    feature_file = tmp_path / "word_count.feature"
    feature_file.write_text(
        "Feature: Word count\n"
        "  Scenario: Words are counted case-insensitively\n"
        '    Given the text "The cat and the hat"\n'
        "    When word_counts(text) is called\n"
        '    Then "the" is 2\n',
        encoding="utf-8",
    )

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")
    run_result = PolyglotRunResult(
        language_results={
            "rust": LanguageRunResult(
                language="rust",
                red=PhaseResult(passed=False, output="", error="AssertionError (expected RED)"),
                green=PhaseResult(passed=True, output="ok", error=None),
                refactor=PhaseResult(passed=True, output="ok"),
                cycles_to_green=1,
            )
        },
        efficiency_report=EfficiencyReport(),
    )

    with (
        patch("acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner") as runner_cls,
        patch("acezero.agents.polyglot_pod_builder.build_pod_kwargs", return_value={}),
    ):
        runner_cls.return_value.run.return_value = run_result
        tools._handle_build_feature(
            {
                "feature_file": str(feature_file),
                "project_path": str(tmp_path),
                "language": "rust",
            }
        )

    run_kwargs = runner_cls.return_value.run.call_args.kwargs
    assert run_kwargs["test_file"] == tmp_path / "tests" / "word_count_test.rs"
    assert run_kwargs["implementation_file"] == tmp_path / "src" / "word_count.rs"


def test_build_feature_file_explicit_name_sets_rust_implementation_path(tmp_path):
    from unittest.mock import patch

    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.polyglot_tdd_runner import LanguageRunResult, PolyglotRunResult
    from acezero.analytics.token_efficiency import EfficiencyReport
    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    feature_file = tmp_path / "word_count.feature"
    feature_file.write_text(
        "Feature: Word count\n"
        "  Scenario: Words are counted case-insensitively\n"
        '    Given the text "The cat and the hat"\n'
        "    When word_counts(text) is called\n"
        '    Then "the" is 2\n',
        encoding="utf-8",
    )

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")
    run_result = PolyglotRunResult(
        language_results={
            "rust": LanguageRunResult(
                language="rust",
                red=PhaseResult(passed=False, output="", error="AssertionError (expected RED)"),
                green=PhaseResult(passed=True, output="ok", error=None),
                refactor=PhaseResult(passed=True, output="ok"),
                cycles_to_green=1,
            )
        },
        efficiency_report=EfficiencyReport(),
    )

    with (
        patch("acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner") as runner_cls,
        patch("acezero.agents.polyglot_pod_builder.build_pod_kwargs", return_value={}),
    ):
        runner_cls.return_value.run.return_value = run_result
        tools._handle_build_feature(
            {
                "feature_file": str(feature_file),
                "name": "counter",
                "project_path": str(tmp_path),
                "language": "rust",
            }
        )

    assert (
        runner_cls.return_value.run.call_args.kwargs["implementation_file"]
        == tmp_path / "src" / "counter.rs"
    )


def test_build_feature_schema_documents_feature_file_text_and_name_defaults():
    from acezero.mcp.tools import ACETools

    tools = ACETools(playbook_id="pb1")
    build_feature = next(
        definition
        for definition in tools.get_tool_definitions()
        if definition["name"] == "build_feature"
    )
    properties = build_feature["inputSchema"]["properties"]

    assert properties["feature_file"]["description"] == (
        "Path to a .feature file to build from. The pod gets the file's full text, "
        "steps included. Takes precedence over 'feature'."
    )
    assert properties["name"]["description"] == (
        "Module/feature name used for generated file names (e.g. 'user_auth' -> "
        "user_auth.py / test_user_auth.py). Defaults to the .feature file's name, "
        "or is derived from the feature text."
    )


def test_build_feature_go_text_uses_expected_filename_without_exact_only(tmp_path):
    from unittest.mock import patch

    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.polyglot_tdd_runner import LanguageRunResult, PolyglotRunResult
    from acezero.analytics.token_efficiency import EfficiencyReport
    from acezero.audit.local_client import LocalAuditClient
    from acezero.mcp.tools import ACETools

    tools = ACETools(playbook_id="pb1")
    tools._audit = LocalAuditClient(database_url=f"sqlite:///{tmp_path}/audit.db")
    run_result = PolyglotRunResult(
        language_results={
            "go": LanguageRunResult(
                language="go",
                red=PhaseResult(passed=False, output="", error="AssertionError (expected RED)"),
                green=PhaseResult(passed=True, output="ok", error=None),
                refactor=PhaseResult(passed=True, output="ok"),
                cycles_to_green=1,
            )
        },
        efficiency_report=EfficiencyReport(),
    )

    with (
        patch("acezero.agents.polyglot_tdd_runner.PolyglotTDDRunner") as runner_cls,
        patch("acezero.agents.polyglot_pod_builder.build_pod_kwargs", return_value={}),
    ):
        runner_cls.return_value.run.return_value = run_result
        tools._handle_build_feature(
            {
                "feature": "Add two numbers and return the sum",
                "project_path": str(tmp_path),
                "language": "go",
            }
        )

    run_kwargs = runner_cls.return_value.run.call_args.kwargs
    assert run_kwargs["feature_requirement"] == "Add two numbers and return the sum"
    assert "exact_only" not in run_kwargs
    assert run_kwargs["implementation_file"] == tmp_path / "src" / "add_two_numbers_and_return_the.go"


def test_run_from_feature_word_count_prompt_matches_bridge_requirement(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge
    from acezero.agents.language_pod import PhaseResult
    from acezero.agents.polyglot_tdd_runner import PolyglotTDDRunner
    from acezero.analytics.token_efficiency import TokenUsage

    word_count = (
        "Feature: Word count\n"
        "  Scenario: Words are counted case-insensitively\n"
        '    Given the text "The cat and the hat"\n'
        "    When word_counts(text) is called\n"
        '    Then "the" is 2\n'
    )
    feature_path = tmp_path / "word_count.feature"
    feature_path.write_text(word_count, encoding="utf-8")

    pod = MagicMock()
    pod.run_red.return_value = PhaseResult(passed=False, output="FAIL")
    pod.run_green.return_value = PhaseResult(passed=True, output="ok")
    pod.run_refactor.return_value = PhaseResult(passed=True, output="ok")
    pod.token_usage.return_value = [
        TokenUsage(cycle_number=1, input_tokens=1, output_tokens=0)
    ]
    factory = MagicMock()
    factory.create.return_value = pod

    PolyglotTDDRunner(factory).run_from_feature(
        feature_path=feature_path,
        languages=["python"],
        test_file=tmp_path / "test_wc.py",
        implementation_file=tmp_path / "wc.py",
    )

    expected = (
        "Word count. Scenarios: "
        "Words are counted case-insensitively (3 steps)"
    )
    assert pod.run_red.call_args.args[0].feature_requirement == expected
    assert GherkinFeatureBridge.parse(feature_path).as_requirement() == expected
