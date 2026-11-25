# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Where ACE keeps its own data (playbooks, the local audit database, .env).

A source checkout keeps using the checkout, as it always has; an installed
package (no pyproject.toml beside the package) uses ~/.acezero instead of a
directory inside site-packages; ACE_HOME overrides both.
"""

from pathlib import Path

from acezero.config import paths


def _package_at(root: Path) -> Path:
    module = root / "acezero" / "config" / "paths.py"
    module.parent.mkdir(parents=True)
    module.write_text("")
    return module


def test_ace_home_env_var_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))
    assert paths.ace_home() == tmp_path / "home"


def test_blank_ace_home_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("ACE_HOME", "  ")
    module = _package_at(tmp_path / "checkout")
    (tmp_path / "checkout" / "pyproject.toml").write_text("")
    assert paths.ace_home(module_file=module) == tmp_path / "checkout"


def test_source_checkout_uses_the_checkout(tmp_path, monkeypatch):
    monkeypatch.delenv("ACE_HOME", raising=False)
    module = _package_at(tmp_path / "checkout")
    (tmp_path / "checkout" / "pyproject.toml").write_text("")
    assert paths.ace_home(module_file=module) == tmp_path / "checkout"


def test_installed_package_uses_a_home_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("ACE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    module = _package_at(tmp_path / "site-packages")
    assert paths.ace_home(module_file=module) == tmp_path / "user" / ".acezero"


def test_ace_home_expands_a_tilde(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("ACE_HOME", "~/ace")
    assert paths.ace_home() == tmp_path / "user" / "ace"


def test_data_locations_follow_ace_home(tmp_path, monkeypatch):
    monkeypatch.setenv("ACE_HOME", str(tmp_path))
    monkeypatch.delenv("AUDIT_DATABASE_URL", raising=False)
    from acezero.audit.local_client import default_local_audit_url
    from acezero.playbook.manager import PlaybookManager, default_storage_path

    assert default_storage_path() == tmp_path / "data" / "playbooks"
    assert PlaybookManager().storage_path == tmp_path / "data" / "playbooks"
    assert default_local_audit_url().endswith(str(tmp_path / ".local" / "audit.db"))


def test_the_mcp_server_and_the_cli_share_one_playbook_store(tmp_path, monkeypatch):
    monkeypatch.setenv("ACE_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path.parent)  # not the ACE home: the store must not follow the cwd
    from acezero.config.settings import settings
    from acezero.mcp.tools import ACETools
    from acezero.playbook.manager import default_storage_path

    monkeypatch.setattr(settings, "playbook_storage", "file")
    monkeypatch.setattr(settings, "playbook_storage_path", None)
    manager = ACETools()._get_playbook_manager()
    assert manager.storage_path == default_storage_path() == tmp_path / "data" / "playbooks"
