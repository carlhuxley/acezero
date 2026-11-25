# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import os
from pathlib import Path

import acezero.audit.local_client
from acezero.audit.local_client import LocalAuditClient, default_local_audit_url


def test_audit_database_url_override_is_returned_exactly(monkeypatch):
    monkeypatch.setenv("AUDIT_DATABASE_URL", "sqlite:////tmp/elsewhere/audit.db")

    assert default_local_audit_url() == "sqlite:////tmp/elsewhere/audit.db"


def test_empty_audit_database_url_uses_default_path(monkeypatch):
    monkeypatch.setenv("AUDIT_DATABASE_URL", "")

    assert default_local_audit_url().endswith("/.local/audit.db")


def test_whitespace_audit_database_url_uses_default_path(monkeypatch):
    monkeypatch.setenv("AUDIT_DATABASE_URL", "   ")

    assert default_local_audit_url().endswith("/.local/audit.db")


def test_local_audit_client_creates_database_at_override_path(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'audit.db'}"
    monkeypatch.setenv("AUDIT_DATABASE_URL", database_url)

    client = LocalAuditClient()

    assert client.database_url == database_url
    assert (tmp_path / "audit.db").exists()


def test_autouse_audit_database_url_uses_this_tests_tmp_path(tmp_path):
    expected = f"sqlite:///{tmp_path / 'audit.db'}"

    assert os.environ["AUDIT_DATABASE_URL"] == expected
    assert default_local_audit_url() == expected
    assert not default_local_audit_url().endswith("/.local/audit.db")


def test_default_path_is_unchanged_without_override(monkeypatch):
    """In a source checkout with no ACE_HOME, the database stays where it
    always was: <checkout>/.local/audit.db (acezero/config/paths.py)."""
    monkeypatch.delenv("AUDIT_DATABASE_URL", raising=False)
    monkeypatch.delenv("ACE_HOME", raising=False)
    repo_root = Path(acezero.audit.local_client.__file__).resolve().parents[2]

    assert default_local_audit_url() == f"sqlite:///{repo_root / '.local' / 'audit.db'}"


def test_explicit_database_url_wins_over_override(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIT_DATABASE_URL", f"sqlite:///{tmp_path / 'a.db'}")
    explicit = f"sqlite:///{tmp_path / 'b.db'}"

    client = LocalAuditClient(database_url=explicit)

    assert client.database_url == explicit
    assert (tmp_path / "b.db").exists()
    assert not (tmp_path / "a.db").exists()


def test_importing_the_audit_package_loads_no_optional_module():
    # acezero.audit re-exports only the core modules.
    import subprocess
    import sys

    code = (
        "import sys, acezero.audit; "
        "optional = ('client', 'dashboard', 'api', 'auth', 'collector', 'checkpoint'); "
        "sys.exit(1 if any(f'acezero.audit.{m}' in sys.modules for m in optional) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1]).returncode == 0
