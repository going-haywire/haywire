"""Where the Examples volume is: ``VolumeSettings.examples_location``, per project or for every project."""

from __future__ import annotations

import json

import pytest

from haywire.core.di import context
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.volumes import (
    EXAMPLES_KEY,
    VolumePath,
    resolve_volume_path,
    volume_location,
    volume_path_of,
)
from haywire.core.volumes.settings import EXAMPLES_LOCATION_KEY, VolumeSettings

pytestmark = pytest.mark.unit


@pytest.fixture
def project(tmp_path, workspace_root_restore):
    root = tmp_path / "project"
    root.mkdir()
    context.set_workspace_root(root)
    return root


@pytest.fixture
def setting(test_injector):
    """Set the Examples location in a tier of a fresh settings registry, the one ``VolumeSettings`` reads."""
    registry = test_injector.get(SettingsRegistry)
    touched: list[str] = []

    def _set(value: str, tier: str = "workspace") -> None:
        registry.set_global(EXAMPLES_LOCATION_KEY, value, tier=tier)
        touched.append(tier)

    yield _set
    for tier in touched:
        registry.reset_global(EXAMPLES_LOCATION_KEY, tier=tier)


def test_an_absolute_location_moves_the_volume(project, tmp_path, setting):
    setting(str(tmp_path / "shared"))
    assert volume_location(EXAMPLES_KEY) == tmp_path / "shared"
    assert resolve_volume_path(VolumePath(EXAMPLES_KEY, "haybale-x/a.haywire")) == (
        tmp_path / "shared" / "haybale-x" / "a.haywire"
    )


def test_a_relative_location_starts_at_the_project(project, setting):
    setting("../shared")
    assert volume_location(EXAMPLES_KEY) == project / ".." / "shared"


def test_the_global_tier_moves_every_project_and_the_project_tier_wins(project, tmp_path, setting):
    setting(str(tmp_path / "everyone"), tier="global")
    assert volume_location(EXAMPLES_KEY) == tmp_path / "everyone"
    setting(str(tmp_path / "mine"))
    assert volume_location(EXAMPLES_KEY) == tmp_path / "mine"


def test_a_path_in_a_moved_volume_is_named_by_it(project, tmp_path, setting):
    setting(str(tmp_path / "shared"))
    assert volume_path_of(tmp_path / "shared" / "haybale-x" / "a.haywire") == VolumePath(
        EXAMPLES_KEY, "haybale-x/a.haywire"
    )


def _write_setting(path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"volumes": {"examples_location": {"value": value}}}))


@pytest.mark.parametrize("in_project", [True, False])
def test_without_a_registry_the_settings_files_are_read(project, tmp_path, monkeypatch, in_project):
    """``haywire volumes list`` runs with no settings registry and must show the same folder."""
    monkeypatch.setattr(VolumeSettings, "_registry", None)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    _write_setting(home / ".haywire" / "settings.json", str(tmp_path / "everyone"))
    if in_project:
        _write_setting(project / ".haywire" / "settings.json", str(tmp_path / "mine"))
    expected = tmp_path / ("mine" if in_project else "everyone")
    assert volume_location(EXAMPLES_KEY) == expected
