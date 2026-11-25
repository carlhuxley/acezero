# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
from pathlib import Path

import acezero.contracts.module_tdd_builder as module_tdd_builder
import acezero.utils.module_checks as module_checks


def test_post_build_checks_are_declared_in_order_and_delegate_to_shared_helpers():
    source = Path(module_tdd_builder.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)

    assert module_tdd_builder.POST_BUILD_CHECKS == (
        module_tdd_builder._redeclared_upstream_check,
        module_tdd_builder._module_shape_check,
    )

    assignments = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "POST_BUILD_CHECKS" for target in node.targets)
    ]
    assert len(assignments) == 1
    value = assignments[0].value
    assert isinstance(value, ast.Tuple)
    assert [element.id for element in value.elts] == [
        "_redeclared_upstream_check",
        "_module_shape_check",
    ]

    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name in ("_redeclared_upstream_check", "_module_shape_check"):
        function = functions[name]
        assert [arg.arg for arg in function.args.posonlyargs] == []
        assert [arg.arg for arg in function.args.args] == ["module_code"]
        assert [arg.arg for arg in function.args.kwonlyargs] == ["dep_modules", "entry"]
        assert function.args.vararg is None
        assert function.args.kwarg is None
        assert function.args.defaults == []
        assert function.args.kw_defaults == [None, None]

    def called_names(function):
        return {
            node.func.id
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }

    assert {
        "_redeclared_upstream",
        "_upstream_symbols",
    } <= called_names(functions["_redeclared_upstream_check"])
    assert "module_check_failures" in called_names(functions["_module_shape_check"])
    assert "module_check_failures" not in functions
    assert module_tdd_builder.module_check_failures is module_checks.module_check_failures


def test_post_build_check_helpers_return_their_shared_helper_results():
    assert hasattr(module_tdd_builder, "_redeclared_upstream_check")
    assert hasattr(module_tdd_builder, "_module_shape_check")

    dep_modules = {"base": "def helper():\n    return 1\n"}
    module_code = "def helper():\n    return 2\n"
    redeclared = module_tdd_builder._redeclared_upstream_check(
        module_code, dep_modules=dep_modules, entry=False
    )
    assert redeclared == module_tdd_builder._redeclared_upstream(
        module_code, module_tdd_builder._upstream_symbols(dep_modules)
    )
    assert len(redeclared) == 1
    assert "helper" in redeclared[0] and "base" in redeclared[0]
    assert module_tdd_builder._redeclared_upstream_check(
        module_code, dep_modules=None, entry=False
    ) == []

    missing_name_code = "def f():\n    return missing_name\n"
    shape_failures = module_tdd_builder._module_shape_check(
        missing_name_code, dep_modules=None, entry=False
    )
    assert shape_failures == module_checks.module_check_failures(
        missing_name_code, entry=False
    )
    assert len(shape_failures) == 1 and "missing_name" in shape_failures[0]

    entry_code = "def f():\n    return 1\n"
    entry_failures = module_tdd_builder._module_shape_check(
        entry_code, dep_modules=None, entry=True
    )
    assert entry_failures == module_checks.module_check_failures(
        entry_code, entry=True
    )
    assert any("main" in message.lower() for message in entry_failures)


def test_integration_failures_follow_post_build_checks_before_sandbox_failures():
    from types import SimpleNamespace
    from unittest.mock import patch

    from acezero.contracts.module_architect import ModuleContract

    module_code = "def helper():\n    return missing_name\n"
    dep_modules = {"base": "def helper():\n    return 1\n"}
    contract = ModuleContract(
        id="m1",
        name="helper",
        description="d",
        shared_state="",
        functions=[],
        integration_tests=[],
        complexity=1,
    )
    builder = module_tdd_builder.ModuleTDDBuilder(
        llm_client=SimpleNamespace(model="x")
    )

    with patch(
        "acezero.contracts.module_tdd_builder.validate_module",
        return_value=(False, ["sandbox: 1 failed"]),
    ) as validate:
        _, failures = builder._run_integration_tests(
            contract, module_code, dep_modules=dep_modules, entry=False
        )

    expected = [
        *module_tdd_builder._redeclared_upstream_check(
            module_code, dep_modules=dep_modules, entry=False
        ),
        *module_tdd_builder._module_shape_check(
            module_code, dep_modules=dep_modules, entry=False
        ),
        "sandbox: 1 failed",
    ]
    assert failures == expected
    validate.assert_called_once_with(
        contract,
        module_code,
        extra_files=dep_modules,
        known_project_modules=None,
    )


def test_integration_runs_runtime_added_checks_and_handles_empty_check_list():
    from types import SimpleNamespace
    from unittest.mock import patch

    from acezero.contracts.module_architect import ModuleContract

    contract = ModuleContract(
        id="m1",
        name="helper",
        description="d",
        shared_state="",
        functions=[],
        integration_tests=[],
        complexity=1,
    )
    module_code = "def f():\n    return 1\n"
    builder = module_tdd_builder.ModuleTDDBuilder(
        llm_client=SimpleNamespace(model="x")
    )

    def extra_check(*args, **kwargs):
        return ["extra check"]

    with (
        patch(
            "acezero.contracts.module_tdd_builder.validate_module",
            return_value=(True, []),
        ) as validate,
        patch.object(module_tdd_builder, "POST_BUILD_CHECKS", (extra_check,)),
    ):
        _, failures = builder._run_integration_tests(contract, module_code)

    assert failures == ["extra check"]
    validate.assert_called_once_with(
        contract,
        module_code,
        extra_files=None,
        known_project_modules=None,
    )

    with (
        patch(
            "acezero.contracts.module_tdd_builder.validate_module",
            return_value=(True, []),
        ) as validate,
        patch.object(module_tdd_builder, "POST_BUILD_CHECKS", ()),
    ):
        _, failures = builder._run_integration_tests(contract, module_code)

    assert failures == []
    validate.assert_called_once_with(
        contract,
        module_code,
        extra_files=None,
        known_project_modules=None,
    )
