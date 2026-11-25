# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_pinned_text_finds_exact_old_widget_message_changed_by_spec():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == [
        "tests/test_widget.py::test_missing_config_message asserts an exact string "
        "that shares the line 'Widget failed to start because the config is missing.' "
        "with the spec but differs from it; update that test if this build changes "
        "the text, and name test_missing_config_message in the spec"
    ]


def test_pinned_text_header_naming_test_clears_finding():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "# test_missing_config_message is updated by hand.\n"
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == []


def test_pinned_text_spec_quoting_part_of_old_message_is_not_a_change():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message contains a quoted part\n"
        '    Then the message contains "Widget failed to start because the config is missing."\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == []


def test_pinned_text_same_full_widget_message_is_not_a_change():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    message = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message is unchanged\n"
        '    Then the message is exactly "'
        + message.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(message)
            + "\n"
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == []


def test_pinned_text_short_shared_lines_do_not_report_a_finding():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    feature_text = (
        "Feature: Widget error message\n"
        "\n"
        "  Scenario: The message adds disk guidance\n"
        '    Then the message is exactly "Widget error.\\nCheck the disk.\\nSee the log."\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_short():\n"
            '    assert start() == "Widget error.\\nSee the log."\n'
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == []


def test_pinned_text_ignores_membership_and_inequality_comparisons():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_non_equality_comparisons():\n"
            "    assert "
            + repr(old)
            + " in start()\n"
            "    assert start() != "
            + repr(old)
            + "\n"
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == []


def test_pinned_text_skips_unrelated_import_and_unparseable_test_source():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_other.py": (
            "from acezero.utils.gadget import gadget\n"
            "\n"
            "\n"
            "def test_gadget_message():\n"
            "    assert gadget() == "
            + repr(old)
            + "\n"
        ),
        "tests/test_broken.py": "def broken(:\n",
    }

    assert (
        spec_lint.pinned_text_findings(
            feature_text, test_files, "acezero.utils.widget"
        )
        == []
    )


def test_pinned_text_reports_only_one_finding_for_repeated_pins_in_one_test():
    import acezero.utils.spec_lint as spec_lint

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == [
        "tests/test_widget.py::test_missing_config_message asserts an exact string "
        "that shares the line 'Widget failed to start because the config is missing.' "
        "with the spec but differs from it; update that test if this build changes "
        "the text, and name test_missing_config_message in the spec"
    ]


def test_pinned_text_header_only_new_message_without_step_quotes_returns_no_findings():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        '# Change note: "' + new.replace("\n", "\\n") + '"\n'
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        "    Given the widget is started\n"
        "    When the configuration is missing\n"
        "    Then startup fails\n"
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert (
        spec_lint.pinned_text_findings(
            feature_text, test_files, "acezero.utils.widget"
        )
        == []
    )


def test_pinned_text_ignores_new_message_quoted_only_in_examples_row():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario Outline: The message changes\n"
        "    Then the message is <message>\n"
        "\n"
        "    Examples:\n"
        "      | message |\n"
        '      | "' + new.replace("\n", "\\n") + '" |\n'
    )
    test_files = {
        "tests/test_widget.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert (
        spec_lint.pinned_text_findings(
            feature_text, test_files, "acezero.utils.widget"
        )
        == []
    )


def test_pinned_text_findings_are_sorted_by_test_file_path():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        "tests/test_b.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_two():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        ),
        "tests/test_a.py": (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_one():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        ),
    }

    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == [
        "tests/test_a.py::test_one asserts an exact string that shares the line "
        "'Widget failed to start because the config is missing.' with the spec but "
        "differs from it; update that test if this build changes the text, and name "
        "test_one in the spec",
        "tests/test_b.py::test_two asserts an exact string that shares the line "
        "'Widget failed to start because the config is missing.' with the spec but "
        "differs from it; update that test if this build changes the text, and name "
        "test_two in the spec",
    ]


def test_pinned_text_lint_uses_supplied_sources_for_nonexistent_paths(tmp_path):
    import acezero.utils.spec_lint as spec_lint

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    test_path = tmp_path / "tests" / "test_widget.py"
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    test_files = {
        str(test_path): (
            "from acezero.utils.widget import start\n"
            "\n"
            "\n"
            "def test_missing_config_message():\n"
            "    assert start() == "
            + repr(old)
            + "\n"
        )
    }

    assert not test_path.exists()
    assert spec_lint.pinned_text_findings(
        feature_text, test_files, "acezero.utils.widget"
    ) == [
        f"{test_path}::test_missing_config_message asserts an exact string "
        "that shares the line 'Widget failed to start because the config is missing.' "
        "with the spec but differs from it; update that test if this build changes "
        "the text, and name test_missing_config_message in the spec"
    ]


def test_pinned_text_checks_same_named_methods_in_multiple_test_classes():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_findings")

    old = (
        "Widget failed to start because the config is missing.\n"
        "Run 'ace setup' to create the default config."
    )
    new = (
        "Widget failed to start because the config is missing.\n"
        "The config is read from .ace/config.yaml.\n"
        "Run 'ace setup' to create the default config."
    )
    feature_text = (
        "Feature: Widget startup message\n"
        "\n"
        "  Scenario: The message changes\n"
        '    Then the message is exactly "'
        + new.replace("\n", "\\n")
        + '"\n'
    )
    source = (
        "from acezero.utils.widget import start\n"
        "\n"
        "\n"
        "class TestA:\n"
        "    def test_message(self):\n"
        "        assert start() == "
        + repr(old)
        + "\n"
        "\n"
        "\n"
        "class TestB:\n"
        "    def test_message(self):\n"
        "        assert start() == 1\n"
    )
    test_files = {"tests/test_widget.py": source}
    expected = [
        "tests/test_widget.py::test_message asserts an exact string that shares "
        "the line 'Widget failed to start because the config is missing.' with "
        "the spec but differs from it; update that test if this build changes "
        "the text, and name test_message in the spec"
    ]

    assert (
        spec_lint.pinned_text_findings(
            feature_text, test_files, "acezero.utils.widget"
        )
        == expected
    )

    test_files["tests/test_widget.py"] = source.replace(
        "        assert start() == 1\n",
        "        assert start() == 1\n"
        "        assert start() == " + repr(old) + "\n",
    )
    assert (
        spec_lint.pinned_text_findings(
            feature_text, test_files, "acezero.utils.widget"
        )
        == expected
    )


def test_module_for_path_maps_python_paths_to_dotted_modules():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "module_for_path")
    assert spec_lint.module_for_path("acezero/utils/widget.py") == "acezero.utils.widget"
    assert spec_lint.module_for_path("acezero/utils/__init__.py") == "acezero.utils"
    assert spec_lint.module_for_path("run_cycle.py") == "run_cycle"


def test_module_for_path_rejects_non_module_path_variants():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "module_for_path")
    paths = [
        "README.md",
        "/abs/widget.py",
        "../widget.py",
        "scripts/my-tool.py",
        "__init__.py",
    ]

    assert [spec_lint.module_for_path(path) for path in paths] == [None] * len(paths)


def test_pinned_text_refusal_returns_none_when_findings_are_empty():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_refusal")
    assert spec_lint.pinned_text_refusal([], "features/widget.feature") is None


def test_pinned_text_refusal_formats_findings_and_override():
    import acezero.utils.spec_lint as spec_lint

    assert hasattr(spec_lint, "pinned_text_refusal")

    findings = [
        "tests/test_a.py::test_one asserts ...",
        "tests/test_b.py::test_two asserts ...",
    ]

    assert spec_lint.pinned_text_refusal(
        findings, "features/widget.feature"
    ) == (
        "features/widget.feature: existing tests assert exact text this spec changes:\n"
        "  tests/test_a.py::test_one asserts ...\n"
        "  tests/test_b.py::test_two asserts ...\n"
        "Update them and name them in the spec, or build anyway with --allow-pinned-text."
    )
