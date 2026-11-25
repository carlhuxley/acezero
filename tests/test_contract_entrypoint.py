# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast

import pytest
from pydantic import ValidationError

from acezero.contracts.module_contract_scaffold import ensure_entrypoint, scaffold_module
from acezero.contracts.module_contract_schema import ContractDocument


def test_entrypoint_defaults_to_none():
    contract_yaml = """
module: worker_daemon
public_api:
  - name: main
    kind: function
    signature: "() -> None"
"""
    assert ContractDocument.from_yaml(contract_yaml).entrypoint is None


def test_entrypoint_must_name_function_in_public_api():
    contract_yaml = """
module: worker_daemon
public_api:
  - name: main
    kind: function
    signature: "() -> None"
entrypoint: run
"""
    with pytest.raises(ValidationError, match="run"):
        ContractDocument.from_yaml(contract_yaml)


def test_entrypoint_rejects_constant_public_api_entry():
    contract_yaml = """
module: worker_daemon
public_api:
  - name: main
    kind: function
    signature: "() -> None"
  - name: QUEUE_KEY
    kind: constant
entrypoint: QUEUE_KEY
"""
    with pytest.raises(ValidationError, match="QUEUE_KEY"):
        ContractDocument.from_yaml(contract_yaml)


def test_scaffold_module_emits_main_guard_from_entrypoint_contract():
    contract_yaml = """
module: worker_daemon
public_api:
  - name: main
    kind: function
    signature: "() -> None"
entrypoint: main
"""
    doc = ContractDocument.from_yaml(contract_yaml)
    source = scaffold_module(doc)

    assert source.endswith(
        "\n\n\nif __name__ == \"__main__\":\n    main()\n"
    )
    tree = ast.parse(source)
    last_statement = tree.body[-1]
    assert isinstance(last_statement, ast.If)
    assert len(last_statement.body) == 1
    call_statement = last_statement.body[0]
    assert isinstance(call_statement, ast.Expr)
    call = call_statement.value
    assert isinstance(call, ast.Call)
    assert isinstance(call.func, ast.Name)
    assert call.func.id == "main"
    assert call.args == []
    assert call.keywords == []


def test_scaffold_without_entrypoint_omits_main_guard_for_worker_daemon():
    contract_yaml = """
module: worker_daemon
public_api:
  - name: main
    kind: function
    signature: "() -> None"
"""
    doc = ContractDocument.from_yaml(contract_yaml)
    source = scaffold_module(doc)

    assert "__main__" not in source


def test_ensure_entrypoint_appends_main_guard_to_existing_source():
    source = "def main():\n    pass\n"

    result = ensure_entrypoint(source, "main")

    assert result == (
        "def main():\n"
        "    pass\n"
        "\n\n"
        "if __name__ == \"__main__\":\n"
        "    main()\n"
    )


def test_ensure_entrypoint_rejects_undefined_function():
    source = "def run():\n    pass\n"

    with pytest.raises(ValueError, match="main"):
        ensure_entrypoint(source, "main")


def test_ensure_entrypoint_is_idempotent_when_applied_twice():
    source = "def main():\n    pass\n"

    first_result = ensure_entrypoint(source, "main")
    second_result = ensure_entrypoint(first_result, "main")

    assert second_result == first_result


def test_ensure_entrypoint_preserves_existing_guard_with_arguments():
    source = (
        "def main():\n"
        "    pass\n\n"
        "if __name__ == '__main__':\n"
        "    main(max_iterations=None)\n"
    )

    assert ensure_entrypoint(source, "main") == source


def test_ensure_entrypoint_propagates_syntax_error_from_invalid_source():
    source = "def main(:\n"

    with pytest.raises(SyntaxError):
        ensure_entrypoint(source, "main")
