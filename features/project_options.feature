# Step 5 of splitting acezero/cli/project_builder.py. Build in three passes plus a hand step, so each build
# keeps its guard tests passing:
#   Pass 1, the options ([R1]-[R3]):
#   ace tdd --feature features/project_options.feature
#     --impl acezero/cli/project_options.py
#     --test tests/test_project_options.py
#     --scenario "The options module defines ProjectOptions and nothing else"
#     --scenario "Options have today's defaults and are frozen"
#     --scenario "Role clients fall back as ProjectBuilder's do today"
#     --scenario "Import and package lists are kept as tuples"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2, ProjectBuilder also takes options ([R4]-[R5]):
#   ace tdd --feature features/project_options.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_project_options_wiring.py
#     --scenario "ProjectBuilder takes its settings as ProjectOptions"
#     --scenario "Settings given as keywords become the same options"
#     --scenario "Options and setting keywords together are refused"
#     --model openrouter/openai/gpt-6-luna-pro
#   By hand after pass 2: every ProjectBuilder(...) call in tests/ is
#   rewritten to ProjectBuilder(ProjectOptions(<its setting keywords>),
#   <its factory and audit keywords>) (by an ast script); cmd_project in
#   acezero/cli/main.py (hand-written) and
#   acezero/mcp/tools.py build a ProjectOptions and pass it.
#   Also by hand: tests/test_cli_project.py and
#   tests/test_entry_module_wiring.py read the patched ProjectBuilder's
#   settings from vars(call_args.kwargs["options"]); and pass 2's tests of
#   the transitional keywords and the both-given TypeError are removed from
#   tests/test_project_options_wiring.py (pass 3 removes that behaviour),
#   keeping the seam check as
#   test_project_builder_keeps_runner_factory_seam_with_options.
#   Pass 2 built 3 of 3 (2026-11-17, $0.07; 1 already satisfied). Review:
#   to spec; its docstring rewrite dropped a reference (restored in
#   pass 3's review).
#   Pass 3, the old keywords go ([R6]):
#   ace tdd --feature features/project_options.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_project_options_wiring.py
#     --scenario "ProjectBuilder's constructor takes options and the test seams only"
#     --model openrouter/openai/gpt-6-luna-pro
#
# ProjectBuilder.__init__ (acezero/cli/project_builder.py) takes 23
# parameters besides self (checked 2026-11-17 at an earlier commit): llm_client
# (positional), then keyword-only audit_client=None, model_id="unknown",
# architect_factory=None, builder_factory=None,
# iterative_runner_factory=None, assembler=None, playbook_id=None,
# team_id=None, skip_learn=False, worker_llm=None, worker_model_id=None,
# repair_llm=None, repair_model_id=None, escalation_llm=None,
# escalation_model_id=None, cgr3_retrieval=False, diff_editing=False,
# import_allow=(), allowed_packages=(), learn_gate_factory=None, entry="".
# Every new setting has been added as one more keyword here and at each
# caller. Its body today:
#   self._llm = llm_client; self._audit = audit_client; self._model_id = model_id
#   self._worker_llm = worker_llm or llm_client
#   self._worker_model_id = worker_model_id or model_id
#   self._repair_llm = repair_llm or self._worker_llm
#   self._repair_model_id = repair_model_id or self._worker_model_id
#   self._escalation_llm = escalation_llm; self._escalation_model_id = escalation_model_id
#   self._cgr3_retrieval = cgr3_retrieval; self._diff_editing = diff_editing
#   self._import_allow = tuple(import_allow); self._allowed_packages = tuple(allowed_packages)
#   self._entry = entry
# then the factories and assembler, self._project_root = None,
# self._playbook_id = playbook_id, self._team_id = team_id, and the LEARN
# wiring that reads playbook_id, skip_learn, cgr3_retrieval and
# learn_gate_factory.
#
# acezero/cli/project_options.py (new), standard library only:
#   [R1] ProjectOptions is a frozen, keyword-only dataclass
#        (@dataclass(frozen=True, kw_only=True)) with exactly these fields,
#        in this order: llm_client (no default), model_id: str = "unknown",
#        worker_llm = None, worker_model_id: str | None = None,
#        repair_llm = None, repair_model_id: str | None = None,
#        escalation_llm = None, escalation_model_id: str | None = None,
#        playbook_id: str | None = None, team_id: str | None = None,
#        skip_learn: bool = False, cgr3_retrieval: bool = False,
#        diff_editing: bool = False, import_allow: tuple[str, ...] = (),
#        allowed_packages: tuple[str, ...] = (), entry: str = "".
#        The module's only top-level class or function is ProjectOptions.
#   [R2] Four read-only properties give the role fallbacks ProjectBuilder
#        applies today: worker_client is worker_llm or llm_client;
#        worker_model is worker_model_id or model_id; repair_client is
#        repair_llm or worker_client; repair_model is repair_model_id or
#        worker_model. escalation_llm has no fallback.
#   [R3] import_allow and allowed_packages given as any iterable (a list,
#        a generator) are stored as tuples, in order, set in
#        __post_init__ with object.__setattr__.
#
# acezero/cli/project_builder.py:
#   [R4] Pass 2. ProjectBuilder.__init__ gains a keyword-only
#        options: ProjectOptions | None = None, and llm_client gets the
#        default None. When options is None, it is built from the setting
#        keywords: ProjectOptions(llm_client=llm_client, model_id=model_id,
#        worker_llm=..., ..., entry=entry), one field per keyword of the
#        same name. Either way the builder keeps it as self._options and
#        sets every private attribute listed above from it (self._llm =
#        options.llm_client, self._worker_llm = options.worker_client,
#        self._worker_model_id = options.worker_model, self._repair_llm =
#        options.repair_client, self._repair_model_id = options.repair_model,
#        the others from the field of the same name), and the LEARN wiring
#        reads options.playbook_id, options.skip_learn and
#        options.cgr3_retrieval. The factories, assembler, audit_client and
#        learn_gate_factory stay separate keywords, as today. Import as
#        "from acezero.cli.project_options import ProjectOptions".
#   [R5] Pass 2. When options is given together with llm_client or any
#        setting keyword not at its default, it raises
#        TypeError("ProjectBuilder takes either options or setting keywords, not both").
#   [R6] Pass 3. ProjectBuilder.__init__'s parameters are exactly
#        (self, options, *, audit_client=None, architect_factory=None,
#        builder_factory=None, iterative_runner_factory=None,
#        assembler=None, learn_gate_factory=None); options is required and
#        positional. The setting keywords, llm_client and the TypeError of
#        rule R5 are gone; everything else in __init__ is as after pass 2.
#
# Not in scope: reading .ace/config.yaml into options (cmd_project keeps
# its own merge until step 7), ModuleTDDBuilder's and ModuleArchitect's
# keywords, and moving the LEARN wiring out of __init__.
#
# Testing strategy: tests/test_project_options.py imports only
# ProjectOptions; clients are plain object() sentinels, compared with
# `is`. tests/test_project_options_wiring.py constructs
# ProjectBuilder with an object() llm_client and playbook_id None (so no
# LEARN wiring and no disk access), and reads the builder's private
# attributes named above; signature checks use inspect.signature and
# compare parameter names, kinds and defaults. No LLM, no sandbox.

Feature: ace project's builder takes its settings as one ProjectOptions
  As the maintainer splitting ProjectBuilder
  I want its 16 settings in one frozen object
  So that a new setting is one field, not one more keyword through every caller

  @rule-R1
  Scenario: The options module defines ProjectOptions and nothing else
    Given acezero/cli/project_options.py is parsed with ast
    Then its top-level ClassDef and FunctionDef names are exactly {"ProjectOptions"}
    And dataclasses.fields(ProjectOptions) names, in order, are llm_client, model_id, worker_llm, worker_model_id, repair_llm, repair_model_id, escalation_llm, escalation_model_id, playbook_id, team_id, skip_learn, cgr3_retrieval, diff_editing, import_allow, allowed_packages, entry

  @rule-R1
  Scenario: Options have today's defaults and are frozen
    Given options = ProjectOptions(llm_client=a) for a sentinel a
    Then options.model_id is "unknown", entry is "", import_allow and allowed_packages are (), skip_learn, cgr3_retrieval and diff_editing are False, and the other fields are None
    And setting options.diff_editing = True raises dataclasses.FrozenInstanceError
    And ProjectOptions(a) raises TypeError (keyword-only)

  @rule-R2
  Scenario: Role clients fall back as ProjectBuilder's do today
    Given sentinels a, w and r
    Then ProjectOptions(llm_client=a, model_id="m") has worker_client a, worker_model "m", repair_client a and repair_model "m"
    And ProjectOptions(llm_client=a, model_id="m", worker_llm=w, worker_model_id="wm") has worker_client w, worker_model "wm", repair_client w and repair_model "wm"
    And ProjectOptions(llm_client=a, model_id="m", worker_llm=w, worker_model_id="wm", repair_llm=r, repair_model_id="rm") has repair_client r and repair_model "rm"
    And ProjectOptions(llm_client=a).escalation_llm is None

  @rule-R3
  Scenario: Import and package lists are kept as tuples
    Then ProjectOptions(llm_client=a, import_allow=["subprocess", "os"]).import_allow == ("subprocess", "os")
    And ProjectOptions(llm_client=a, allowed_packages=(p for p in ["yaml"])).allowed_packages == ("yaml",)

  @rule-R4
  Scenario: ProjectBuilder takes its settings as ProjectOptions
    Given options = ProjectOptions(llm_client=a, model_id="m", worker_llm=w, diff_editing=True, import_allow=("subprocess",), entry="app")
    When builder = ProjectBuilder(options=options)
    Then builder._options is options
    And builder._llm is a, builder._worker_llm is w, builder._worker_model_id is "m", builder._repair_llm is w, builder._diff_editing is True, builder._import_allow == ("subprocess",) and builder._entry == "app"

  @rule-R4
  Scenario: Settings given as keywords become the same options
    When builder = ProjectBuilder(a, model_id="m", diff_editing=True, allowed_packages=["yaml"], entry="app")
    Then builder._options == ProjectOptions(llm_client=a, model_id="m", diff_editing=True, allowed_packages=("yaml",), entry="app")
    And builder._allowed_packages == ("yaml",) and builder._worker_llm is a

  @rule-R5
  Scenario: Options and setting keywords together are refused
    Given options = ProjectOptions(llm_client=a)
    Then ProjectBuilder(a, options=options) raises TypeError("ProjectBuilder takes either options or setting keywords, not both")
    And so does ProjectBuilder(options=options, diff_editing=True)
    And ProjectBuilder(options=options, iterative_runner_factory=f) for a function f does not raise, and builder._make_iterative_runner is f

  @rule-R6
  Scenario: ProjectBuilder's constructor takes options and the test seams only
    Given inspect.signature(ProjectBuilder.__init__)
    Then its parameter names are exactly self, options, audit_client, architect_factory, builder_factory, iterative_runner_factory, assembler, learn_gate_factory
    And options is POSITIONAL_OR_KEYWORD with no default, and the other six are KEYWORD_ONLY with default None
    And ProjectBuilder(ProjectOptions(llm_client=a, diff_editing=True))._diff_editing is True
