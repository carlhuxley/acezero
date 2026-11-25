# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Analytics module for ACE.

The exports load on first use (PEP 562), so importing a light submodule such
as acezero.analytics.token_efficiency (every pod does, via language_pod) does
not pull in the Postgres-backed SuccessRateCalculator and, through it,
sqlalchemy, pgvector and the embedding stack.
"""

import importlib

_EXPORTS = {
    "CostQualityAnalyzer": "acezero.analytics.cost_quality_analyzer",
    "SuccessRateCalculator": "acezero.analytics.success_rate_calculator",
    "RatePeriod": "acezero.analytics.success_rate_calculator",
    "VersionRate": "acezero.analytics.success_rate_calculator",
}

__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(_EXPORTS[name]), name)
    globals()[name] = value
    return value
