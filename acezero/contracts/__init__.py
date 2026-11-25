# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Contract-driven development — specification, decomposition, and module TDD execution."""

from acezero.contracts.contract_architect import ContractArchitect
from acezero.contracts.contract_decomposer import ContractDecomposer
from acezero.contracts.contract_driven import (
    ContractOrchestrator,
    ContractStatus,
    ContractValidator,
    Fixtures,
    Implementation,
    InterfaceContract,
    TestCase,
)
from acezero.contracts.contract_schema import ContractSpec, FixtureSpec, TestCaseSpec
from acezero.contracts.module_architect import FunctionSpec, ModuleArchitect, ModuleContract
from acezero.contracts.module_tdd_builder import ModuleTDDBuilder

__all__ = [
    "ContractStatus",
    "TestCase",
    "Fixtures",
    "InterfaceContract",
    "Implementation",
    "ContractValidator",
    "ContractOrchestrator",
    "ContractSpec",
    "TestCaseSpec",
    "FixtureSpec",
    "ContractArchitect",
    "ContractDecomposer",
    "ModuleArchitect",
    "ModuleContract",
    "FunctionSpec",
    "ModuleTDDBuilder",
]
