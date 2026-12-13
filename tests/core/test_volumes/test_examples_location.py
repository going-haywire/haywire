"""Where the Examples volume is: the project's volumes file, the machine's, else ``<project>/examples``."""

from __future__ import annotations

import pytest
import tomlkit

from haywire.core.di import context
from haywire.core.volumes import (
    EXAMPLES_KEY,
    VolumePath,
    list_volumes,
    resolve_volume_path,
    volume_location,
    volume_path_of,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def project(tmp_path, workspace_root_restore):
    root = tmp_path / "project"
    root.mkdir()
    context.set_workspace_root(root)
    return root


def _machine_wide(volume_store, location) -> None:
    """Write the machine's volumes file by hand, as a person gives every project one examples folder."""
    volume_store.path.write_text(f'[volumes."{EXAMPLES_KEY}"]\nlocation = "{location}"\n')


def test_the_examples_volume_is_the_projects_examples_folder_by_default(project):
    assert volume_location(EXAMPLES_KEY) == project / "examples"


def test_a_changed_location_moves_the_volume_for_the_project(project, tmp_path, volume_store):
    volume_store.update(EXAMPLES_KEY, location=tmp_path / "shared")

    assert volume_location(EXAMPLES_KEY) == tmp_path / "shared"
    assert resolve_volume_path(VolumePath(EXAMPLES_KEY, "haybale-x/a.haywire")) == (
        tmp_path / "shared" / "haybale-x" / "a.haywire"
    )


def test_the_location_is_kept_in_the_projects_own_volumes_file(project, tmp_path, volume_store):
    """Only the location is written, into the project's local .haywire/, which git ignores (ADR 0096)."""
    volume_store.update(EXAMPLES_KEY, location=tmp_path / "shared")

    written = tomlkit.parse((project / ".haywire" / "volumes.toml").read_text())
    assert dict(written["volumes"][EXAMPLES_KEY]) == {"location": str(tmp_path / "shared")}
    assert (project / ".haywire" / ".gitignore").read_text().strip() == "*"
    assert not volume_store.path.exists()


def test_another_project_keeps_its_own_examples_folder(project, tmp_path, volume_store):
    volume_store.update(EXAMPLES_KEY, location=tmp_path / "shared")
    other = tmp_path / "other"
    other.mkdir()
    context.set_workspace_root(other)

    assert volume_location(EXAMPLES_KEY) == other / "examples"


def test_the_machines_entry_serves_every_project_and_the_projects_wins(project, tmp_path, volume_store):
    _machine_wide(volume_store, tmp_path / "everyone")
    assert volume_location(EXAMPLES_KEY) == tmp_path / "everyone"

    volume_store.update(EXAMPLES_KEY, location=tmp_path / "mine")
    assert volume_location(EXAMPLES_KEY) == tmp_path / "mine"


@pytest.mark.parametrize("machine_wide", [False, True])
def test_a_reset_falls_back_to_the_machines_entry_or_the_project(
    project, tmp_path, volume_store, machine_wide
):
    if machine_wide:
        _machine_wide(volume_store, tmp_path / "everyone")
    volume_store.update(EXAMPLES_KEY, location=tmp_path / "mine")

    expected = tmp_path / "everyone" if machine_wide else project / "examples"
    assert volume_store.reset(EXAMPLES_KEY) == expected
    assert volume_location(EXAMPLES_KEY) == expected
    assert not (project / ".haywire" / "volumes.toml").exists()


def test_a_move_calls_the_listeners_once(project, tmp_path, volume_store):
    """The studio turns a listener call into VolumesChanged: every session sees the move."""
    calls: list[None] = []
    volume_store.add_listener(lambda: calls.append(None))

    volume_store.update(EXAMPLES_KEY, location=tmp_path / "shared")
    volume_store.update(EXAMPLES_KEY, location=tmp_path / "shared")

    assert len(calls) == 1


def test_only_the_location_of_the_examples_volume_can_change(project, volume_store):
    with pytest.raises(ValueError, match=EXAMPLES_KEY):
        volume_store.update(EXAMPLES_KEY, label="Mine")
    with pytest.raises(ValueError, match=EXAMPLES_KEY):
        volume_store.remove(EXAMPLES_KEY)


def test_the_examples_volume_is_listed_as_editable_with_its_default_suggested(project):
    examples = next(status for status in list_volumes() if status.key == EXAMPLES_KEY)
    assert (examples.editable, examples.suggested) == (True, project / "examples")


def test_a_path_in_a_moved_volume_is_named_by_it(project, tmp_path, volume_store):
    volume_store.update(EXAMPLES_KEY, location=tmp_path / "shared")
    assert volume_path_of(tmp_path / "shared" / "haybale-x" / "a.haywire") == VolumePath(
        EXAMPLES_KEY, "haybale-x/a.haywire"
    )
