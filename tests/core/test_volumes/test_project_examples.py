"""The Examples volume finds a project library's examples in its ``examples_path``, wherever it is."""

from __future__ import annotations

import pytest

from haywire.core.di import context
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.volumes import EXAMPLES_KEY, VolumePath, resolve_volume_path, volume_path_of
from haywire.core.volumes.settings import EXAMPLES_LOCATION_KEY

pytestmark = pytest.mark.integration

#: A library below the test project's ``barn/``, with the default ``examples_path``.
PROJECT_LIBRARY = "haybale-example"


@pytest.fixture
def moved(library_system, project_root, tmp_path, workspace_root_restore):
    """The test project open, its Examples volume moved to ``tmp_path / "shared"``."""
    context.set_workspace_root(project_root)
    registry = SettingsRegistry()  # claims VolumeSettings, which reads its own registry
    registry.set_global(EXAMPLES_LOCATION_KEY, str(tmp_path / "shared"))
    yield tmp_path / "shared"
    registry.reset_global(EXAMPLES_LOCATION_KEY)


def test_a_project_library_folder_resolves_to_its_examples_path(moved, project_root):
    path = resolve_volume_path(VolumePath(EXAMPLES_KEY, f"{PROJECT_LIBRARY}/assets/a.png"))
    assert path == project_root / "examples" / PROJECT_LIBRARY / "assets" / "a.png"


def test_any_other_folder_resolves_into_the_moved_volume(moved):
    path = resolve_volume_path(VolumePath(EXAMPLES_KEY, "haybale-elsewhere/a.haywire"))
    assert path == moved / "haybale-elsewhere" / "a.haywire"


def test_a_project_library_example_is_named_by_the_examples_volume(moved, project_root):
    """The project volume holds the file too; the Examples address is the one that travels."""
    found = volume_path_of(project_root / "examples" / PROJECT_LIBRARY / "a.haywire")
    assert found == VolumePath(EXAMPLES_KEY, f"{PROJECT_LIBRARY}/a.haywire")
