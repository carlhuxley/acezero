# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.utils.collaborator_summary import summarize_collaborators, summarize_module


def test_summarize_module_keeps_phase_result_constructor_and_add_error_signatures_and_omits_bodies():
    source = (
        "class PhaseResult:\n"
        "    def __init__(self, phase_name: str, success: bool, errors: list[str] = None):\n"
        "        self.phase_name = phase_name\n"
        "        self.success = success\n"
        "        self.errors = errors or []\n"
        "\n"
        "    def add_error(self, error: str) -> None:\n"
        "        pass\n"
    )

    summary = summarize_module(source)

    assert all(
        sig in summary
        for sig in [
            "class PhaseResult:",
            "def __init__(self, phase_name: str, success: bool, errors: list[str] = None):",
            "def add_error(self, error: str) -> None:",
        ]
    )
    assert all(
        body not in summary
        for body in ["self.phase_name = phase_name", "errors or []"]
    )
    # Self-generated addition (not in the spec): the rendered body placeholder
    # must appear as its own whole line, showing bodies are replaced by `...`.
    assert "        ..." in summary.splitlines()


def test_summarize_module_keeps_phase_result_constructor_and_drops_method_bodies():
    source = (
        "class PhaseResult:\n"
        "    def __init__(self, phase_name: str, success: bool, errors: list[str] = None):\n"
        "        self.phase_name = phase_name\n"
        "        self.success = success\n"
        "        self.errors = errors or []\n"
        "\n"
        "    def add_error(self, error: str) -> None:\n"
        "        pass\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert "class PhaseResult:" in summary
    assert "def __init__(self, phase_name: str, success: bool, errors: list[str] = None):" in summary
    assert "def add_error(self, error: str) -> None:" in summary
    assert "self.phase_name = phase_name" not in summary
    assert "errors or []" not in summary


def test_summarize_module_marks_pydantic_required_fields_and_not_defaulted_ones():
    source = (
        "from pydantic import BaseModel, Field\n"
        "\n"
        "class DeltaBullet(BaseModel):\n"
        "    content: str\n"
        "    section: str\n"
        "    bullet_id: str|None = None\n"
        "    tags: list[str] = Field(default_factory=list)\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert "class DeltaBullet(BaseModel):" in summary

    lines = summary.splitlines()

    def lines_containing(fragment):
        return [line for line in lines if fragment in line]

    content_lines = lines_containing("content: str")
    section_lines = lines_containing("section: str")
    bullet_id_lines = lines_containing("bullet_id: str|None = None")
    tags_lines = lines_containing("tags: list[str] = Field(default_factory=list)")

    assert len(content_lines) > 0
    assert len(section_lines) > 0
    assert len(bullet_id_lines) > 0
    assert len(tags_lines) > 0

    assert all("required" in line for line in content_lines)
    assert all("required" in line for line in section_lines)
    assert all("required" not in line for line in bullet_id_lines)
    assert all("required" not in line for line in tags_lines)


def test_summarize_module_reports_no_custom_init_for_class_without_constructor():
    source = (
        "class BaseHandler:\n"
        "    def process(self, data: dict) -> None:\n"
        "        pass\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert "class BaseHandler:" in summary
    assert "no custom __init__" in summary
    assert "def process(self, data: dict) -> None:" in summary
    # Self-generated addition (not in the spec): method bodies must be
    # replaced by `...`, so the original `pass` body must not leak through.
    assert "pass" not in summary


def test_summarize_module_keeps_multiline_runner_constructor_params_and_drops_body():
    source = (
        "class Runner:\n"
        "    def __init__(\n"
        "        self,\n"
        "        pod: object,\n"
        "        *,\n"
        "        playbook_id: str,\n"
        "        gate: object|None = None,\n"
        "    ):\n"
        "        self.pod = pod\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert "playbook_id: str," in summary
    assert "gate: object|None = None," in summary
    assert "self.pod = pod" not in summary


def test_summarize_module_includes_module_level_public_function_signature_and_omits_private_and_body():
    source = (
        'def build_gate(config: dict, *, mode: str = "standard") -> object:\n'
        "    return object()\n"
        "\n"
        "def _private() -> None:\n"
        "    pass\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert 'def build_gate(config: dict, *, mode: str = "standard") -> object:' in summary
    assert "_private" not in summary
    assert "return object()" not in summary


def test_summarize_module_returns_empty_string_for_unparseable_source():
    result = summarize_module("def broken(:\n")

    assert result == ""


def test_summarize_module_renders_dataclass_decorator_and_verbatim_field_lines_without_is_empty_body():
    source = (
        "from dataclasses import dataclass\n"
        "\n"
        "@dataclass\n"
        "class DeltaBullet:\n"
        "    section: str\n"
        "    line_number: int\n"
        '    content: str = ""\n'
        "\n"
        "    def is_empty(self) -> bool:\n"
        "        return not self.content\n"
    )

    summary = summarize_module(source)

    assert "@dataclass" in summary
    assert "class DeltaBullet:" in summary
    assert "section: str" in summary
    assert "line_number: int" in summary
    assert 'content: str = ""' in summary
    assert "return not self.content" not in summary


def test_summarize_module_flags_required_pydantic_fields_with_spaced_union_annotation():
    source = (
        "from pydantic import BaseModel, Field\n"
        "\n"
        "class DeltaBullet(BaseModel):\n"
        "    content: str\n"
        "    section: str\n"
        "    bullet_id: str | None = None\n"
        "    tags: list[str] = Field(default_factory=list)\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert "class DeltaBullet(BaseModel):" in summary

    lines = summary.splitlines()

    def lines_containing(fragment):
        return [line for line in lines if fragment in line]

    content_lines = lines_containing("content: str")
    section_lines = lines_containing("section: str")
    bullet_id_lines = lines_containing("bullet_id: str | None = None")
    tags_lines = lines_containing("tags: list[str] = Field(default_factory=list)")

    assert len(content_lines) > 0
    assert len(section_lines) > 0
    assert len(bullet_id_lines) > 0
    assert len(tags_lines) > 0

    assert all("required" in line for line in content_lines)
    assert all("required" in line for line in section_lines)
    assert all("required" not in line for line in bullet_id_lines)
    assert all("required" not in line for line in tags_lines)


def test_summarize_module_keeps_gate_init_and_apply_signatures_and_drops_private_helper():
    source = (
        "class Gate:\n"
        "    def __init__(self, mode: str):\n"
        "        self._mode = mode\n"
        "\n"
        "    def _helper(self) -> int:\n"
        "        return 1\n"
        "\n"
        "    def apply(self, x: int) -> int:\n"
        "        return x\n"
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    assert "def __init__(self, mode: str):" in summary
    assert "def apply(self, x: int) -> int:" in summary
    assert "_helper" not in summary


def test_summarize_module_multiline_runner_signature_lines_are_whole_source_lines_without_body():
    source = (
        "class Runner:\n"
        "    def __init__(\n"
        "        self,\n"
        "        pod: object,\n"
        "        *,\n"
        "        playbook_id: str,\n"
        "        gate: object|None = None,\n"
        "    ):\n"
        "        self.pod = pod\n"
    )

    summary = summarize_module(source)
    stripped_lines = [line.strip() for line in summary.splitlines()]

    assert isinstance(summary, str)
    assert all(
        expected in stripped_lines
        for expected in [
            "def __init__(",
            "playbook_id: str,",
            "gate: object|None = None,",
        ]
    )
    assert "self.pod = pod" not in summary


def test_summarize_collaborators_labels_each_module_with_import_header_and_omits_empty_summaries():
    sources = {
        "src.storage.schemas": "class A:\n    x: int\n",
        "src.agents.language_pod": "class B:\n    y: str = 'b'\n",
        # Self-generated addition (not in the spec's sources): a module whose
        # summary is empty because it only defines a private helper.
        "src.utils.private_only": "def _hidden() -> None:\n    pass\n",
    }

    result = summarize_collaborators(sources)

    assert isinstance(result, str)
    assert "# from src.storage.schemas import ..." in result
    assert "# from src.agents.language_pod import ..." in result
    assert "x: int" in result
    assert "y: str = 'b'" in result
    assert "# from src.utils.private_only import ..." not in result


def test_collaborator_modules_ignores_non_prefix_imports_and_collapses_duplicate_project_imports():
    # collaborator_modules is imported inside the test so this RED test fails
    # on its own, without breaking collection of the existing tests above.
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = [
        "from src.storage.schemas import A\n",
        "from src.storage.schemas import B\nfrom pydantic import BaseModel\n",
    ]
    feature_text = ""

    result = collaborator_modules(sources, feature_text)

    assert result == ["src.storage.schemas"]



def test_collaborator_modules_includes_feature_text_comment_imports_sorted_deduped():
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = ["from src.storage.schemas import DeltaBullet\nimport json\n"]
    feature_text = (
        "# Real collaborators:\n"
        "#   from src.agents.language_pod import PhaseResult, PodSpec\n"
        "#   import src.core.curator.gate\n"
    )

    result = collaborator_modules(sources, feature_text)

    assert result == [
        "src.agents.language_pod",
        "src.core.curator.gate",
        "src.storage.schemas",
    ]


def test_collaborator_modules_ignores_feature_prose_lines_without_import_statements():
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = []
    feature_text = "Feature: x\n  Scenario: from the start, import nothing\n    Given a thing\n"

    result = collaborator_modules(sources, feature_text)

    assert result == []


def test_collaborator_modules_empty_prefix_keeps_absolute_imports_excludes_relative():
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = ["import json\nfrom schemas import DeltaBullet\nfrom . import sibling\n"]
    feature_text = ""

    result = collaborator_modules(sources, feature_text, prefix="")

    assert result == ["json", "schemas"]


def test_collaborator_modules_custom_prefix_filters_sources_and_feature_text():
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = ["from app.models import User\nfrom src.x import Y\n"]
    feature_text = "#   from app.services import Billing\n"

    result = collaborator_modules(sources, feature_text, prefix="app.")

    assert result == ["app.models", "app.services"]


# Spec scenario: "A pydantic Field with an Ellipsis default is marked required".
# The requested no-space DeltaBullet fixture and the spaced `str | None` fixture
# are already covered by existing tests above, so this new test covers the
# uncovered Field(...) / Field(default=...) / Field(description=...) forms.
def test_summarize_module_marks_pydantic_field_ellipsis_and_no_default_forms_as_required():
    source = (
        "from pydantic import BaseModel, Field\n"
        "\n"
        "class DeltaBullet(BaseModel):\n"
        '    section: str = Field(..., description="Target section")\n'
        '    content: str = Field(default=..., description="Bullet content")\n'
        '    team_id: str | None = Field(None, description="Team")\n'
        "    tags: list[str] = Field(default_factory=list)\n"
        '    note: str = Field(description="no default given at all")\n'
    )

    summary = summarize_module(source)

    assert isinstance(summary, str)
    lines = summary.splitlines()

    def lines_containing(fragment):
        return [line for line in lines if fragment in line]

    section_lines = lines_containing('section: str = Field(..., description="Target section")')
    content_lines = lines_containing('content: str = Field(default=..., description="Bullet content")')
    note_lines = lines_containing('note: str = Field(description="no default given at all")')
    team_id_lines = lines_containing('team_id: str | None = Field(None, description="Team")')
    tags_lines = lines_containing("tags: list[str] = Field(default_factory=list)")

    assert len(section_lines) > 0
    assert len(content_lines) > 0
    assert len(note_lines) > 0
    assert len(team_id_lines) > 0
    assert len(tags_lines) > 0

    assert all("required" in line for line in section_lines)
    assert all("required" in line for line in content_lines)
    assert all("required" in line for line in note_lines)
    assert all("required" not in line for line in team_id_lines)
    assert all("required" not in line for line in tags_lines)


def test_summarize_module_phase_result_stripped_header_lines_parse_as_python():
    # Self-generated addition (not in the spec): the PhaseResult spec is already
    # covered by the two substring tests above. This test checks that the three
    # header lines appear as whole stripped lines, and that the summary parses
    # as valid Python, which substring checks cannot detect.
    import ast

    source = (
        "class PhaseResult:\n"
        "    def __init__(self, phase_name: str, success: bool, errors: list[str] = None):\n"
        "        self.phase_name = phase_name\n"
        "        self.success = success\n"
        "        self.errors = errors or []\n"
        "\n"
        "    def add_error(self, error: str) -> None:\n"
        "        pass\n"
    )

    summary = summarize_module(source)
    stripped_lines = [line.strip() for line in summary.splitlines()]

    assert "class PhaseResult:" in stripped_lines
    assert "def __init__(self, phase_name: str, success: bool, errors: list[str] = None):" in stripped_lines
    assert "def add_error(self, error: str) -> None:" in stripped_lines
    assert "self.phase_name = phase_name" not in summary
    assert "errors or []" not in summary
    ast.parse(summary)


# The DeltaBullet dataclass signature assertions are already covered by
# test_summarize_module_renders_dataclass_decorator_and_verbatim_field_lines_without_is_empty_body.
# This test adds whole-line verbatim matching and a parse check on the same fixture.
def test_summarize_module_delta_bullet_stripped_field_lines_are_source_verbatim_and_parse():
    import ast

    source = (
        "from dataclasses import dataclass\n"
        "\n"
        "@dataclass\n"
        "class DeltaBullet:\n"
        "    section: str\n"
        "    line_number: int\n"
        '    content: str = ""\n'
        "\n"
        "    def is_empty(self) -> bool:\n"
        "        return not self.content\n"
    )

    summary = summarize_module(source)
    stripped_lines = [line.strip() for line in summary.splitlines()]

    # Spec-derived: header and field lines appear verbatim as whole lines.
    assert "@dataclass" in stripped_lines
    assert "class DeltaBullet:" in stripped_lines
    assert "section: str" in stripped_lines
    assert "line_number: int" in stripped_lines
    assert 'content: str = ""' in stripped_lines

    # Spec-derived: the method body is elided, but the method header is kept.
    assert "    def is_empty(self) -> bool:" in summary
    assert "return not self.content" not in summary

    # Self-generated addition (not in the spec): the body placeholder appears
    # as a whole line, and the output is valid Python.
    assert "        ..." in summary.splitlines()
    ast.parse(summary)


# Overlaps with test_summarize_module_marks_pydantic_required_fields_and_not_defaulted_ones
# (same fixture and same required/not-required markers); kept as requested with a unique name.
def test_summarize_module_pydantic_model_unspaced_union_required_markers_per_line():
    source = (
        "from pydantic import BaseModel, Field\n"
        "\n"
        "class DeltaBullet(BaseModel):\n"
        "    content: str\n"
        "    section: str\n"
        "    bullet_id: str|None = None\n"
        "    tags: list[str] = Field(default_factory=list)\n"
    )

    summary = summarize_module(source)

    assert "class DeltaBullet(BaseModel):" in summary

    def line_with(fragment):
        return next((line for line in summary.splitlines() if fragment in line), None)

    content_line = line_with("content: str")
    assert content_line is not None
    assert "required" in content_line

    section_line = line_with("section: str")
    assert section_line is not None
    assert "required" in section_line

    bullet_id_line = line_with("bullet_id: str|None = None")
    assert bullet_id_line is not None
    assert "required" not in bullet_id_line

    tags_line = line_with("tags: list[str] = Field(default_factory=list)")
    assert tags_line is not None
    assert "required" not in tags_line


# The BaseHandler scenario is already exercised by
# test_summarize_module_reports_no_custom_init_for_class_without_constructor.
# This test is the requested unique-named variant; it adds a structural check
# that no constructor line is emitted, which the existing test does not make.
def test_summarize_module_base_handler_emits_no_init_def_line_and_keeps_process_header():
    source = "class BaseHandler:\n    def process(self, data: dict) -> None:\n        pass\n"

    summary = summarize_module(source)

    assert "class BaseHandler:" in summary
    assert "no custom __init__" in summary
    assert "def process(self, data: dict) -> None:" in summary
    # Whole-line check: "no custom __init__" contains "__init__", so a bare
    # substring check would fail on the required phrase. Only a `def __init__`
    # line counts as a constructor.
    assert not any(
        line.strip().startswith("def __init__") for line in summary.splitlines()
    )


# Exploratory (not spec-derived) overlap note: the Gate scenario's signature and
# `_helper` assertions already exist in
# test_summarize_module_keeps_gate_init_and_apply_signatures_and_drops_private_helper.
# This test adds only the whole-line and parse checks on the same fixture.
def test_summarize_module_gate_signature_lines_are_whole_lines_and_output_parses_without_helper():
    import ast

    source = (
        "class Gate:\n"
        "    def __init__(self, mode: str):\n"
        "        self._mode = mode\n"
        "\n"
        "    def _helper(self) -> int:\n"
        "        return 1\n"
        "\n"
        "    def apply(self, x: int) -> int:\n"
        "        return x\n"
    )

    summary = summarize_module(source)
    stripped_lines = [line.strip() for line in summary.splitlines()]

    assert "def __init__(self, mode: str):" in stripped_lines
    assert "def apply(self, x: int) -> int:" in stripped_lines
    assert "_helper" not in summary
    ast.parse(summary)


def test_summarize_module_runner_init_keeps_unspaced_union_default_line_and_omits_pod_assignment():
    # Spec-derived: multi-line Runner.__init__ with `gate: object|None = None,`
    # (unspaced, as in the query's source) and `playbook_id: str,`; the body
    # line `self.pod = pod` must not appear as a whole rendered line.
    # Overlap note: the substring checks in
    # test_summarize_module_keeps_multiline_runner_constructor_params_and_drops_body
    # cover the same fixture; this test uses whole-line matching instead.
    from acezero.utils.collaborator_summary import summarize_module

    source = (
        "class Runner:\n"
        "    def __init__(\n"
        "        self,\n"
        "        pod: object,\n"
        "        *,\n"
        "        playbook_id: str,\n"
        "        gate: object|None = None,\n"
        "    ):\n"
        "        self.pod = pod\n"
    )

    summary = summarize_module(source)
    lines = [line.strip() for line in summary.splitlines()]

    playbook_line = next((line for line in lines if "playbook_id: str," in line), None)
    assert playbook_line is not None

    gate_line = next((line for line in lines if "gate: object|None = None," in line), None)
    assert gate_line is not None

    assert "self.pod = pod" not in lines


# Spec scenario: "summarize_collaborators labels each module with its import path".
# The existing test above covers the same scenario by substring. This test uses the
# spec's exact two-module sources and checks the header and field lines as whole
# stripped lines, so a renderer that re-indents, merges, or re-quotes them fails.
# Self-generated addition (not in the spec): the empty module here is a
# constants-only file, and the test asserts its header is absent as a whole line.
def test_summarize_collaborators_emits_whole_header_and_field_lines_and_omits_constants_only_module():
    sources = {
        "src.storage.schemas": "class A:\n    x: int\n",
        "src.agents.language_pod": "class B:\n    y: str = 'b'\n",
        "src.utils.constants_only": "_LIMIT = 3\n",
    }

    result = summarize_collaborators(sources)

    assert isinstance(result, str)
    stripped_lines = [line.strip() for line in result.splitlines()]
    assert "# from src.storage.schemas import ..." in stripped_lines
    assert "# from src.agents.language_pod import ..." in stripped_lines
    assert "x: int" in stripped_lines
    assert "y: str = 'b'" in stripped_lines
    assert "# from src.utils.constants_only import ..." not in stripped_lines


def test_collaborator_modules_unions_source_imports_with_header_comment_collaborators():
    # Spec scenario: "collaborator_modules finds project-local imports in sources
    # and in the feature text". Source imports (including a stdlib `import json`
    # that must be excluded) are unioned with the `#   from X import` line from
    # the feature-text header comment. Fails RED until collaborator_summary exists.
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = [
        "from src.storage.schemas import DeltaBullet\nimport json\nfrom src.core.curator.gate import Gate\n"
    ]
    feature_text = "# Real collaborators:\n#   from src.agents.language_pod import PhaseResult, PodSpec\n"

    result = collaborator_modules(sources, feature_text)

    assert result == [
        "src.agents.language_pod",
        "src.core.curator.gate",
        "src.storage.schemas",
    ]


# Spec scenario: "collaborator_modules ignores imports outside the prefix and deduplicates"
# (sources ["from src.storage.schemas import A\n", "from src.storage.schemas import B\nfrom pydantic import BaseModel\n"],
# feature_text ""). This input and the == ["src.storage.schemas"] assertion are the same
# as test_collaborator_modules_ignores_non_prefix_imports_and_collapses_duplicate_project_imports
# above; the name below is unique, but the behavior is a repeat of that test.
def test_collaborator_modules_single_prefix_module_from_two_sources_returns_one_entry():
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = [
        "from src.storage.schemas import A\n",
        "from src.storage.schemas import B\nfrom pydantic import BaseModel\n",
    ]
    feature_text = ""

    result = collaborator_modules(sources, feature_text)

    assert result == ["src.storage.schemas"]


# Spec scenario: "Modules named only in feature-text comment lines are returned".
# Overlap note: this fixture and assertion are identical to
# test_collaborator_modules_includes_feature_text_comment_imports_sorted_deduped above.
# Added as requested under a unique name; consider removing one of the two.
def test_collaborator_modules_feature_text_only_comment_imports_returned_exact_sorted_list():
    from acezero.utils.collaborator_summary import collaborator_modules

    sources = ["from src.storage.schemas import DeltaBullet\nimport json\n"]
    feature_text = (
        "# Real collaborators:\n"
        "#   from src.agents.language_pod import PhaseResult, PodSpec\n"
        "#   import src.core.curator.gate\n"
    )

    result = collaborator_modules(sources, feature_text)

    assert result == [
        "src.agents.language_pod",
        "src.core.curator.gate",
        "src.storage.schemas",
    ]


# Spec scenario: "Plain dataclass with frozen=True: required markers on bare fields only".
# RED: the current implementation emits no "required" markers, so the first two
# assertions fail. Each located line is checked for presence before its marker.
def test_summarize_module_phase_result_dataclass_required_markers_on_bare_fields_only():
    source = (
        "from dataclasses import dataclass, field\n"
        "\n"
        "@dataclass(frozen=True)\n"
        "class PhaseResult:\n"
        "    passed: bool\n"
        "    output: str\n"
        "    error: str | None = None\n"
        "    files: list[str] = field(default_factory=list)\n"
    )

    summary = summarize_module(source)
    lines = summary.splitlines()

    passed_line = next((line for line in lines if "passed: bool" in line), None)
    assert passed_line is not None
    assert "required" in passed_line

    output_line = next((line for line in lines if "output: str" in line), None)
    assert output_line is not None
    assert "required" in output_line

    error_line = next((line for line in lines if "error: str | None = None" in line), None)
    assert error_line is not None
    assert "required" not in error_line

    files_line = next(
        (line for line in lines if "files: list[str] = field(default_factory=list)" in line),
        None,
    )
    assert files_line is not None
    assert "required" not in files_line


# Spec scenario: "Plain-class annotations are not marked required".
# Source: class Config with a bare `name: str` and a defaulted `retries: int = 3`.
# Only the bare-annotation line is checked; the is_model gate must keep it unmarked.
def test_summarize_module_plain_class_bare_annotation_name_line_is_not_marked_required():
    source = (
        "class Config:\n"
        "    name: str\n"
        "    retries: int = 3\n"
    )

    summary = summarize_module(source)

    name_line = next((line for line in summary.splitlines() if "name: str" in line), None)
    assert name_line is not None
    assert "required" not in name_line


# Spec scenario: "Non-frozen and module-qualified dataclasses are marked too".
# Covers a plain @dataclass (non-frozen) and a @dataclasses.dataclass(slots=True)
# decorator. Bare fields must carry "required"; defaulted fields must not.
# RED: the current implementation emits no "required" markers for dataclasses.
def test_summarize_module_non_frozen_and_module_qualified_dataclass_required_markers():
    source = (
        "import dataclasses\n"
        "from dataclasses import dataclass\n"
        "\n"
        "@dataclass\n"
        "class PhaseResult:\n"
        "    passed: bool\n"
        "    error: str | None = None\n"
        "\n"
        "@dataclasses.dataclass(slots=True)\n"
        "class PodSpec:\n"
        "    feature_requirement: str\n"
        "    cycle_number: int = 1\n"
    )

    summary = summarize_module(source)
    lines = summary.splitlines()

    passed_line = next((line for line in lines if "passed: bool" in line), None)
    assert passed_line is not None
    assert "required" in passed_line

    feature_line = next((line for line in lines if "feature_requirement: str" in line), None)
    assert feature_line is not None
    assert "required" in feature_line

    error_line = next((line for line in lines if "error: str | None = None" in line), None)
    assert error_line is not None
    assert "required" not in error_line

    cycle_line = next((line for line in lines if "cycle_number: int = 1" in line), None)
    assert cycle_line is not None
    assert "required" not in cycle_line
