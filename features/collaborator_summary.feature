# Built via `ace tdd --impl acezero/utils/collaborator_summary.py` in the package
# sandbox layout (#83). Real failure this addresses: building
# tdd_cycle_runner.py, RED wrote fixtures that built DeltaBullet without its
# required `section` field and mis-shaped PhaseResult, because the RED prompt
# carries no API shapes for the collaborators a test must construct. The
# existing #76 cheat sheet (module_tdd_builder.upstream_method_cheat_sheet)
# skips `_`-prefixed methods (so no __init__) and never prints class fields.
#
# New module acezero/utils/collaborator_summary.py, standard library only
# (`ast`, `re`, `dataclasses`, `typing` -- NO os/sys/subprocess/pathlib file
# I/O: callers read the files and pass source text in). Public API:
#   summarize_module(source: str) -> str
#   summarize_collaborators(sources: dict[str, str]) -> str
#       keys are dotted module names ("acezero.storage.schemas"), values source text
#   collaborator_modules(sources: list[str], feature_text: str, prefix: str = "src.") -> list[str]
#       feature_text is NOT Python: scan it line by line for `from X import` /
#       `import X` lines, optionally behind "#" comment markers.
# Import as `from acezero.utils.collaborator_summary import summarize_module`, etc.
#
# Rendering rule: every rendered header/field line is the ORIGINAL SOURCE TEXT
# of that line (ast.get_source_segment / the source lines), not ast.unparse --
# unparse rewrites `= ""` to `= ''`, and the model must see exactly what the
# real file says. Method bodies are always replaced by `...`.

Feature: Collaborator signature extraction for the RED phase
  As the test-writing orchestrator
  I need to extract class constructors and fields from Python source
  So that the RED step has the exact signatures needed to instantiate collaborator objects

  Scenario: Extracting a standard constructor signature
    Given source text:
      """
      class PhaseResult:
          def __init__(self, phase_name: str, success: bool, errors: list[str] = None):
              self.phase_name = phase_name
              self.success = success
              self.errors = errors or []

          def add_error(self, error: str) -> None:
              pass
      """
    When summarize_module(source) is called
    Then the summary contains "class PhaseResult:"
    And the summary contains "def __init__(self, phase_name: str, success: bool, errors: list[str] = None):"
    And the summary contains "def add_error(self, error: str) -> None:"
    And the summary does not contain "self.phase_name = phase_name"
    And the summary does not contain "errors or []"

  Scenario: Extracting dataclass attributes and class-level fields
    Given source text:
      """
      from dataclasses import dataclass

      @dataclass
      class DeltaBullet:
          section: str
          line_number: int
          content: str = ""

          def is_empty(self) -> bool:
              return not self.content
      """
    When summarize_module(source) is called
    Then the summary contains "@dataclass"
    And the summary contains "class DeltaBullet:"
    And the summary contains "section: str"
    And the summary contains "line_number: int"
    And the summary contains 'content: str = ""'
    And the summary does not contain "return not self.content"

  Scenario: Pydantic-style models mark which fields are required
    Given source text:
      """
      from pydantic import BaseModel, Field

      class DeltaBullet(BaseModel):
          content: str
          section: str
          bullet_id: str | None = None
          tags: list[str] = Field(default_factory=list)
      """
    When summarize_module(source) is called
    Then the summary contains "class DeltaBullet(BaseModel):"
    And the line containing "content: str" also contains "required"
    And the line containing "section: str" also contains "required"
    And the line containing "bullet_id: str | None = None" does not contain "required"
    And the line containing "tags: list[str] = Field(default_factory=list)" does not contain "required"

  Scenario: Handling classes with no explicit constructor
    Given source text:
      """
      class BaseHandler:
          def process(self, data: dict) -> None:
              pass
      """
    When summarize_module(source) is called
    Then the summary contains "class BaseHandler:"
    And the summary contains "no custom __init__"
    And the summary contains "def process(self, data: dict) -> None:"

  Scenario: Private helpers are omitted but dunder constructors are kept
    Given source text:
      """
      class Gate:
          def __init__(self, mode: str):
              self._mode = mode

          def _helper(self) -> int:
              return 1

          def apply(self, x: int) -> int:
              return x
      """
    When summarize_module(source) is called
    Then the summary contains "def __init__(self, mode: str):"
    And the summary contains "def apply(self, x: int) -> int:"
    And the summary does not contain "_helper"

  Scenario: Multi-line signatures are kept whole
    Given source text:
      """
      class Runner:
          def __init__(
              self,
              pod: object,
              *,
              playbook_id: str,
              gate: object | None = None,
          ):
              self.pod = pod
      """
    When summarize_module(source) is called
    Then the summary contains "playbook_id: str,"
    And the summary contains "gate: object | None = None,"
    And the summary does not contain "self.pod = pod"

  Scenario: Module-level public functions are included as signatures
    Given source text:
      """
      def build_gate(config: dict, *, mode: str = "standard") -> object:
          return object()

      def _private() -> None:
          pass
      """
    When summarize_module(source) is called
    Then the summary contains 'def build_gate(config: dict, *, mode: str = "standard") -> object:'
    And the summary does not contain "_private"
    And the summary does not contain "return object()"

  Scenario: Unparseable source yields an empty summary, not an exception
    Given source text "def broken(:\n"
    When summarize_module(source) is called
    Then the summary is ""

  Scenario: summarize_collaborators labels each module with its import path
    Given sources {"acezero.storage.schemas": "class A:\n    x: int\n", "acezero.agents.language_pod": "class B:\n    y: str = 'b'\n"}
    When summarize_collaborators(sources) is called
    Then the result contains "# from acezero.storage.schemas import ..."
    And the result contains "# from acezero.agents.language_pod import ..."
    And the result contains "x: int"
    And the result contains "y: str = 'b'"
    And a module whose summary is empty is left out entirely

  Scenario: collaborator_modules finds project-local imports in sources and in the feature text
    Given sources ["from acezero.storage.schemas import DeltaBullet\nimport json\nfrom acezero.core.curator.gate import Gate\n"]
    And feature_text "# Real collaborators:\n#   from acezero.agents.language_pod import PhaseResult, PodSpec\n"
    When collaborator_modules(sources, feature_text) is called
    Then the result is ["acezero.agents.language_pod", "acezero.core.curator.gate", "acezero.storage.schemas"]

  Scenario: collaborator_modules ignores imports outside the prefix and deduplicates
    Given sources ["from acezero.storage.schemas import A\n", "from acezero.storage.schemas import B\nfrom pydantic import BaseModel\n"]
    And feature_text ""
    When collaborator_modules(sources, feature_text) is called
    Then the result is ["acezero.storage.schemas"]

  # --- completed by a second build: the feature-text scenario above was wrongly
  # skipped by the redundancy pre-check, leaving feature_text unused and no prefix ---

  Scenario: Modules named only in feature-text comment lines are returned
    Given sources ["from acezero.storage.schemas import DeltaBullet\nimport json\n"]
    And feature_text "# Real collaborators:\n#   from acezero.agents.language_pod import PhaseResult, PodSpec\n#   import acezero.core.curator.gate\n"
    When collaborator_modules(sources, feature_text) is called
    Then the result is ["acezero.agents.language_pod", "acezero.core.curator.gate", "acezero.storage.schemas"]

  Scenario: Feature-text prose that is not an import line is ignored
    Given sources []
    And feature_text "Feature: x\n  Scenario: from the start, import nothing\n    Given a thing\n"
    When collaborator_modules(sources, feature_text) is called
    Then the result is []

  Scenario: An empty prefix keeps every absolute import
    Given sources ["import json\nfrom schemas import DeltaBullet\nfrom . import sibling\n"]
    And feature_text ""
    When collaborator_modules(sources, feature_text, prefix="") is called
    Then the result is ["json", "schemas"]

  Scenario: A custom prefix filters both sources and feature text
    Given sources ["from app.models import User\nfrom src.x import Y\n"]
    And feature_text "#   from app.services import Billing\n"
    When collaborator_modules(sources, feature_text, prefix="app.") is called
    Then the result is ["app.models", "app.services"]

  # --- third build: "required" marking missed the real DeltaBullet, whose
  # required fields are written `section: str = Field(..., description=...)` ---

  Scenario: A pydantic Field with an Ellipsis default is marked required
    Given source text:
      """
      from pydantic import BaseModel, Field

      class DeltaBullet(BaseModel):
          section: str = Field(..., description="Target section")
          content: str = Field(default=..., description="Bullet content")
          team_id: str | None = Field(None, description="Team")
          tags: list[str] = Field(default_factory=list)
          note: str = Field(description="no default given at all")
      """
    When summarize_module(source) is called
    Then the line containing "section: str = Field(..., description=\"Target section\")" also contains "required"
    And the line containing "content: str = Field(default=..., description=\"Bullet content\")" also contains "required"
    And the line containing "note: str = Field(description=\"no default given at all\")" also contains "required"
    And the line containing "team_id: str | None = Field(None, description=\"Team\")" does not contain "required"
    And the line containing "tags: list[str] = Field(default_factory=list)" does not contain "required"

  Scenario: Dataclass fields without a default are marked required
    Given source text:
      """
      from dataclasses import dataclass, field

      @dataclass(frozen=True)
      class PhaseResult:
          passed: bool
          output: str
          error: str | None = None
          files: list[str] = field(default_factory=list)
      """
    When summarize_module(source) is called
    Then the line containing "passed: bool" also contains "required"
    And the line containing "output: str" also contains "required"
    And the line containing "error: str | None = None" does not contain "required"
    And the line containing "files: list[str] = field(default_factory=list)" does not contain "required"

  Scenario: Plain-class annotations are not marked required
    Given source text:
      """
      class Config:
          name: str
          retries: int = 3
      """
    When summarize_module(source) is called
    Then the line containing "name: str" does not contain "required"

  Scenario: Non-frozen and module-qualified dataclasses are marked too
    Given source text:
      """
      import dataclasses
      from dataclasses import dataclass

      @dataclass
      class PhaseResult:
          passed: bool
          error: str | None = None

      @dataclasses.dataclass(slots=True)
      class PodSpec:
          feature_requirement: str
          cycle_number: int = 1
      """
    When summarize_module(source) is called
    Then the line containing "passed: bool" also contains "required"
    And the line containing "feature_requirement: str" also contains "required"
    And the line containing "error: str | None = None" does not contain "required"
    And the line containing "cycle_number: int = 1" does not contain "required"
