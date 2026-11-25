# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_module_status_members_keep_order_and_string_compatibility():
    from acezero.cli.project_results import ModuleStatus

    members = list(ModuleStatus)
    assert [member.name for member in members] == [
        "BUILT",
        "FAILED",
        "BLOCKED",
        "SKIPPED",
    ]
    assert [member.value for member in members] == [
        "built",
        "failed",
        "blocked",
        "skipped",
    ]
    assert (ModuleStatus.FAILED == "failed") is True
    assert ModuleStatus("skipped") is ModuleStatus.SKIPPED


def test_module_outcome_serializes_default_and_failed_values_with_plain_string_status():
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus

    api = ModuleOutcome("api", ModuleStatus.BUILT)
    assert api.contract_id is None
    assert api.cycles == 0
    assert api.error is None
    assert api.learned == 0
    assert api.strategy == "batch"
    assert api.to_dict() == {
        "name": "api",
        "status": "built",
        "contract_id": None,
        "cycles": 0,
        "error": None,
        "learned": 0,
        "strategy": "batch",
    }
    assert list(api.to_dict()) == [
        "name",
        "status",
        "contract_id",
        "cycles",
        "error",
        "learned",
        "strategy",
    ]

    db = ModuleOutcome(
        "db",
        ModuleStatus.FAILED,
        contract_id="db-1",
        cycles=2,
        error="boom",
        learned=3,
        strategy="iterative",
    )
    assert db.to_dict() == {
        "name": "db",
        "status": "failed",
        "contract_id": "db-1",
        "cycles": 2,
        "error": "boom",
        "learned": 3,
        "strategy": "iterative",
    }
    assert type(db.to_dict()["status"]) is str


def test_project_build_result_success_and_assembly_defaults_are_isolated():
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult

    result = ProjectBuildResult(
        [
            ModuleOutcome("a", ModuleStatus.BUILT),
            ModuleOutcome("b", ModuleStatus.SKIPPED),
        ]
    )
    assert result.success is True
    assert result.assembly_passed is None
    assert result.assembly_failures == []
    assert result.dependency_graph_path is None
    assert ProjectBuildResult([]).success is True
    assert ProjectBuildResult(
        [
            ModuleOutcome("a", ModuleStatus.BUILT),
            ModuleOutcome("b", ModuleStatus.SKIPPED),
            ModuleOutcome("c", ModuleStatus.FAILED),
        ]
    ).success is False
    assert ProjectBuildResult(
        [
            ModuleOutcome("a", ModuleStatus.BUILT),
            ModuleOutcome("b", ModuleStatus.SKIPPED),
            ModuleOutcome("c", ModuleStatus.BLOCKED),
        ]
    ).success is False

    first = ProjectBuildResult([])
    second = ProjectBuildResult([])
    assert first.assembly_failures is not second.assembly_failures


def test_assembly_pass_status_controls_build_success():
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult

    outcomes = [ModuleOutcome("a", ModuleStatus.BUILT)]
    assert ProjectBuildResult(outcomes, assembly_passed=None).success is True
    assert ProjectBuildResult(outcomes, assembly_passed=True).success is True
    assert ProjectBuildResult(
        outcomes, assembly_passed=False, assembly_failures=["2 failed"]
    ).success is False


def test_payload_serializes_built_and_blocked_modules_in_contract_order():
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult

    result = ProjectBuildResult(
        [
            ModuleOutcome(
                "db",
                ModuleStatus.BUILT,
                contract_id="db-1",
                cycles=1,
            ),
            ModuleOutcome(
                "api",
                ModuleStatus.BLOCKED,
                error="blocked by failed dependency: db",
            ),
        ],
        assembly_passed=None,
        dependency_graph_path=".ace/architecture_graph.json",
    )

    payload = result.to_payload()
    assert payload == {
        "modules": [
            {
                "name": "db",
                "status": "built",
                "contract_id": "db-1",
                "cycles": 1,
                "error": None,
                "learned": 0,
                "strategy": "batch",
            },
            {
                "name": "api",
                "status": "blocked",
                "contract_id": None,
                "cycles": 0,
                "error": "blocked by failed dependency: db",
                "learned": 0,
                "strategy": "batch",
            },
        ],
        "assembly_passed": None,
        "assembly_failures": [],
        "dependency_graph_path": ".ace/architecture_graph.json",
        "success": False,
    }
    assert list(payload) == [
        "modules",
        "assembly_passed",
        "assembly_failures",
        "dependency_graph_path",
        "success",
    ]
