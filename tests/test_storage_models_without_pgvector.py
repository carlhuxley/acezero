# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""acezero.storage.models imports without pgvector (the `postgres` extra):
the bullet embedding column falls back to JSON, so the SQLite experiment
logger, which builds on these models, works with core dependencies alone."""

import subprocess
import sys
import textwrap


def _run_without_pgvector(code: str) -> subprocess.CompletedProcess:
    # A None entry in sys.modules makes `import pgvector` raise ImportError.
    prelude = "import sys\nsys.modules['pgvector'] = None\nsys.modules['pgvector.sqlalchemy'] = None\n"
    return subprocess.run(
        [sys.executable, "-c", prelude + textwrap.dedent(code)],
        capture_output=True, text=True,
    )


def test_models_import_and_embedding_falls_back_to_json():
    result = _run_without_pgvector("""
        from sqlalchemy import JSON
        from acezero.storage import models
        assert models.Vector is None
        assert isinstance(models.BulletModel.__table__.c.embedding.type, JSON)
    """)
    assert result.returncode == 0, result.stderr


def test_the_experiment_logger_imports_without_pgvector():
    result = _run_without_pgvector("from acezero.storage.experiment_logger import ExperimentLogger")
    assert result.returncode == 0, result.stderr


def test_with_pgvector_the_column_is_a_vector():
    from acezero.storage import models

    if models.Vector is None:
        import pytest

        pytest.skip("pgvector not installed")
    assert models.BulletModel.__table__.c.embedding.type.__class__ is models.Vector
