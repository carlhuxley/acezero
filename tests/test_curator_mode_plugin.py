# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import inspect
from types import SimpleNamespace

import pytest

import acezero.plugins as plugins
from acezero.cli import config as config_module
from acezero.cli import factory
from acezero.cli.config import ProjectConfig
from tests.conftest import FakeEntryPoint, fake_entry_points


def test_standard_curator_mode_skips_entry_point_discovery(monkeypatch):
    eps = fake_entry_points()
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)

    assert factory.build_learn_gate(
        SimpleNamespace(curator_mode="standard"), object(), object(), object()
    ) is None
    assert eps.groups == []


def test_registered_dream_curator_mode_uses_plugin_factory(monkeypatch):
    gate = object()
    calls = []

    def make(*args):
        calls.append(args)
        return gate

    eps = fake_entry_points(FakeEntryPoint("dream", make))
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)
    config = SimpleNamespace(curator_mode="dream")
    curator, pm, audit = object(), object(), object()

    result = factory.build_learn_gate(config, curator, pm, audit)

    assert result is gate
    assert calls == [(config, curator, pm, audit)]
    assert eps.groups == ["acezero.curator_modes"]


def test_unregistered_turbo_curator_mode_reports_registered_modes(monkeypatch):
    eps = fake_entry_points(FakeEntryPoint("dream", object()))
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)

    with pytest.raises(ValueError) as exc_info:
        factory.build_learn_gate(
            SimpleNamespace(curator_mode="turbo"), object(), object(), object()
        )

    assert str(exc_info.value) == (
        "curator_mode must be one of ('standard', 'dream'), got 'turbo'"
    )
    assert eps.groups == ["acezero.curator_modes"]


def test_project_config_accepts_registered_tidy_curator_mode(tmp_path, monkeypatch):
    eps = fake_entry_points(FakeEntryPoint("tidy", object()))
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)

    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir()
    (ace_dir / "config.yaml").write_text("curator_mode: tidy\n")

    assert ProjectConfig.load(tmp_path).curator_mode == "tidy"


def test_an_unregistered_mode_with_an_engine_is_rejected(tmp_path, monkeypatch):
    eps = fake_entry_points()
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)

    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir()
    (ace_dir / "config.yaml").write_text(
        "curator_mode: dream\ndream_engine: uplift\n"
    )

    with pytest.raises(ValueError) as raised:
        ProjectConfig.load(tmp_path)

    assert str(raised.value) == "curator_mode must be one of ('standard',), got 'dream'"


def test_curator_plugin_modules_contain_no_optional_gate_imports():
    factory_source = inspect.getsource(factory)
    config_source = inspect.getsource(config_module)

    assert [
        line.strip()
        for line in factory_source.splitlines()
        if "acezero.core.curator" in line
    ] == ["from acezero.core.curator.module import Curator"]
    assert "acezero.core.curator" not in config_source
    assert "_DREAM_GATE_MODULE" not in config_source
    assert "_valid_curator_modes" not in config_source
    assert "find_spec" not in config_source
    assert "find_spec" not in factory_source


def test_registered_tidy_mode_validates_loaded_config_and_strips_engine(tmp_path, monkeypatch):
    seen = []
    mode = SimpleNamespace(validate=lambda config: seen.append(config))
    eps = fake_entry_points(FakeEntryPoint("tidy", mode))
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)

    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir()
    (ace_dir / "config.yaml").write_text(
        "curator_mode: tidy\ndream_engine: '  pkg.mod:make  '\n"
    )

    config = ProjectConfig.load(tmp_path)

    assert seen == [config]
    assert isinstance(config, ProjectConfig)
    assert config.curator_mode == "tidy"
    assert config.dream_engine == "pkg.mod:make"
    assert eps.groups == ["acezero.curator_modes"]


def test_registered_tidy_mode_validation_error_reaches_caller_unchanged(tmp_path, monkeypatch):
    mode = SimpleNamespace(
        validate=lambda config: (_ for _ in ()).throw(ValueError("tidy says no"))
    )
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("tidy", mode)),
    )

    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir()
    (ace_dir / "config.yaml").write_text("curator_mode: tidy\n")

    with pytest.raises(ValueError) as raised:
        ProjectConfig.load(tmp_path)

    assert str(raised.value) == "tidy says no"


def test_core_config_does_not_validate_dream_engine_for_registered_modes(tmp_path, monkeypatch):
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("dream", object())),
    )
    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir()
    config_path = ace_dir / "config.yaml"

    config_path.write_text("curator_mode: dream\n")
    assert ProjectConfig.load(tmp_path).dream_engine == ""

    config_path.write_text("curator_mode: standard\ndream_engine: nonsense\n")
    assert ProjectConfig.load(tmp_path).dream_engine == "nonsense"

    config_source = inspect.getsource(config_module)
    assert "requires dream_engine" not in config_source
    assert "UpliftProxyEngine" not in config_source
    assert '== "dream"' not in config_source


def test_standard_config_skips_registered_tidy_mode_validation(tmp_path, monkeypatch):
    seen = []
    mode = SimpleNamespace(validate=lambda config: seen.append(config))
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("tidy", mode)),
    )

    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir()
    (ace_dir / "config.yaml").write_text("curator_mode: standard\n")

    config = ProjectConfig.load(tmp_path)

    assert config.curator_mode == "standard"
    assert seen == []
