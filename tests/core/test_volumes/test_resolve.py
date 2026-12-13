from __future__ import annotations

import sys

import pytest

import haywire.api as api
from haywire.core import volumes
from haywire.core.di import context
from haywire.core.volumes import (
    BUILT_IN_KEYS,
    EXAMPLES_KEY,
    PROJECT_KEY,
    VolumeError,
    VolumeEscapeError,
    VolumePath,
    VolumeStore,
    VolumeUndefinedError,
    list_volumes,
    resolve_volume_path,
    volume_location,
    volume_path_of,
)

pytestmark = pytest.mark.unit

V = "user:volume:v"


@pytest.fixture
def at(volume_store):
    """Put volume ``V`` at a location."""

    def _at(location):
        volume_store.add(V, label="v", description="", location=location)

    return _at


def test_stored_volume_resolves(tmp_path, volume_store):
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path / "s")
    assert volume_location("user:volume:scans") == tmp_path / "s"


def test_project_is_the_workspace_root(tmp_path, workspace_root_restore):
    context.set_workspace_root(tmp_path / "ws")
    assert volume_location(PROJECT_KEY) == tmp_path / "ws"


def test_project_undefined_without_workspace_root(workspace_root_restore):
    context._workspace_root = None
    with pytest.raises(VolumeUndefinedError):
        volume_location(PROJECT_KEY)


def test_unknown_volume_raises():
    with pytest.raises(VolumeUndefinedError) as ei:
        volume_location("user:volume:scans")
    assert ei.value.volume == "user:volume:scans"
    assert "user:volume:scans" in str(ei.value)


def test_explicit_store_argument(tmp_path):
    other = VolumeStore(tmp_path / "other.toml")
    other.add("user:volume:scans", label="S", description="", location=tmp_path / "o")
    assert volume_location("user:volume:scans", other) == tmp_path / "o"


def test_relative_joins_posix_parts(tmp_path, at):
    root = tmp_path / "root"
    at(root)
    assert resolve_volume_path(VolumePath(V, "a/b/c.png")) == (root / "a" / "b" / "c.png").resolve()
    assert resolve_volume_path(VolumePath(V, "")) == root.resolve()


def test_any_dotdot_segment_is_refused(tmp_path, at):
    root = tmp_path / "root"
    root.mkdir()
    at(root)
    for rel in ("../x", "a/../../x", "a/../b", "a/.."):
        with pytest.raises(VolumeEscapeError) as ei:
            resolve_volume_path(VolumePath(V, rel))
        assert "'..'" in ei.value.reason
    assert resolve_volume_path(VolumePath(V, "a/./b")) == (root / "a" / "b").resolve()
    assert resolve_volume_path(VolumePath(V, "a..b/c..")) == (root / "a..b" / "c..").resolve()


@pytest.mark.parametrize("rel", ["/etc/passwd", "C:\\x", "C:/x"])
def test_absolute_relative_raises(tmp_path, at, rel):
    at(tmp_path / "root")
    with pytest.raises(VolumeEscapeError) as ei:
        resolve_volume_path(VolumePath(V, rel))
    assert ei.value.path == VolumePath(V, rel)


@pytest.mark.skipif(sys.platform == "win32", reason="backslash is a separator on Windows")
def test_backslash_is_literal_on_posix(tmp_path, at):
    root = tmp_path / "root"
    at(root)
    assert resolve_volume_path(VolumePath(V, "sub\\file.png")) == (root / "sub\\file.png").resolve()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_outward_symlink_raises(tmp_path, at):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside").mkdir()
    (root / "link").symlink_to(tmp_path / "outside")
    at(root)
    with pytest.raises(VolumeEscapeError) as ei:
        resolve_volume_path(VolumePath(V, "link/f.txt"))
    assert "link" in ei.value.reason


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_symlinked_location_is_kept_as_configured(tmp_path, at):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    at(tmp_path / "link")
    assert resolve_volume_path(VolumePath(V, "a/x.png")) == tmp_path / "link" / "a" / "x.png"


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_an_inward_symlink_is_kept_not_followed(tmp_path, at):
    root = tmp_path / "root"
    (root / "2026").mkdir(parents=True)
    (root / "latest").symlink_to(root / "2026")
    at(root)
    assert resolve_volume_path(VolumePath(V, "latest/x.png")) == root / "latest" / "x.png"


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_an_outward_symlink_below_a_symlinked_location_raises(tmp_path, at):
    (tmp_path / "real").mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "real" / "out").symlink_to(tmp_path / "outside")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    at(tmp_path / "link")
    with pytest.raises(VolumeEscapeError):
        resolve_volume_path(VolumePath(V, "out/x.png"))


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_dangling_outward_symlink_raises(tmp_path, at):
    root = tmp_path / "root"
    root.mkdir()
    (root / "f.png").symlink_to(tmp_path / "not-there.png")
    at(root)
    with pytest.raises(VolumeEscapeError):
        resolve_volume_path(VolumePath(V, "f.png"))


def test_a_path_below_a_missing_folder_resolves(tmp_path, at):
    root = tmp_path / "root"
    root.mkdir()
    at(root)
    assert resolve_volume_path(VolumePath(V, "new/sub/x.png")) == root / "new" / "sub" / "x.png"


def test_missing_location_still_resolves(tmp_path, at):
    root = tmp_path / "nope"
    at(root)
    assert resolve_volume_path(VolumePath(V, "a")) == (root / "a").resolve()
    assert not root.exists()


# ---- errors outside the escape/undefined cases stay VolumeErrors ----


def test_nul_byte_in_relative_is_an_escape(tmp_path, at):
    at(tmp_path)
    with pytest.raises(VolumeEscapeError) as ei:
        resolve_volume_path(VolumePath(V, "a\0b"))
    assert "NUL" in ei.value.reason


def test_non_string_relative_is_an_escape(tmp_path, at):
    at(tmp_path)
    with pytest.raises(VolumeEscapeError) as ei:
        resolve_volume_path(VolumePath(V, 5))  # type: ignore[arg-type]  # a hand-edited graph
    assert ei.value.reason


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlink_loop_is_a_volume_error(tmp_path, at):
    root = tmp_path / "root"
    root.mkdir()
    (root / "loop").symlink_to(root / "loop")
    at(root)
    with pytest.raises(VolumeError):
        resolve_volume_path(VolumePath(V, "loop/x"))


def test_list_volumes_reports_facts(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    (tmp_path / "here").mkdir()
    volume_store.add("user:volume:b", label="beta", description="d", location=tmp_path / "here")
    volume_store.add("user:volume:a", label="Alpha", description="", location=tmp_path / "gone")
    statuses = list_volumes()
    assert [s.key for s in statuses] == [*BUILT_IN_KEYS, "user:volume:a", "user:volume:b"]
    by = {s.key: s for s in statuses}
    assert (by[PROJECT_KEY].editable, by[PROJECT_KEY].exists) == (False, True)
    assert by[EXAMPLES_KEY].editable is False
    assert (by["user:volume:a"].editable, by["user:volume:a"].exists) == (True, False)
    assert (by["user:volume:b"].label, by["user:volume:b"].description) == ("beta", "d")
    assert not hasattr(by["user:volume:b"], "source")


def test_built_in_volumes_without_a_root_list_without_location(workspace_root_restore):
    context._workspace_root = None
    project, examples = list_volumes()
    assert (project.location, project.exists) == (None, False)
    assert (examples.location, examples.exists) == (None, False)


def test_the_examples_volume_resolves_inside_the_project(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    path = resolve_volume_path(VolumePath(EXAMPLES_KEY, "haybale-x/assets/clip.mp4"))
    assert path == tmp_path / "examples" / "haybale-x" / "assets" / "clip.mp4"


def test_list_volumes_names_each_owner(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    volume_store.ensure("haybale-models:volume:models", label="Models", description="", location=tmp_path)
    owners = {s.key: s.owner for s in list_volumes()}
    assert owners == {
        PROJECT_KEY: "haywire-core",
        EXAMPLES_KEY: "haywire-core",
        "user:volume:scans": "user",
        "haybale-models:volume:models": "haybale-models",
    }


def test_list_volumes_is_in_the_author_api():
    assert api.list_volumes is volumes.list_volumes
    assert api.VolumeStatus is volumes.VolumeStatus


# ---- volume_path_of ---------------------------------------------------------


def test_a_path_in_the_project_is_a_project_volume_path(tmp_path, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    assert volume_path_of(tmp_path / "graphs" / "a.haywire") == VolumePath(PROJECT_KEY, "graphs/a.haywire")


def test_the_deepest_volume_wins(tmp_path, workspace_root_restore):
    """The Examples volume lies inside the project folder: a path there names the Examples volume."""
    context.set_workspace_root(tmp_path)
    found = volume_path_of(tmp_path / "examples" / "haybale-x" / "blur.haywire")
    assert found == VolumePath(EXAMPLES_KEY, "haybale-x/blur.haywire")


def test_a_volume_root_is_the_empty_relative(tmp_path, at, workspace_root_restore):
    context.set_workspace_root(tmp_path / "project")
    at(tmp_path / "root")
    assert volume_path_of(tmp_path / "root") == VolumePath(V, "")


def test_a_path_outside_every_volume_is_none(tmp_path, at, workspace_root_restore):
    context.set_workspace_root(tmp_path / "project")
    at(tmp_path / "root")
    assert volume_path_of(tmp_path / "rootless" / "a.haywire") is None


@pytest.mark.parametrize(("location", "path"), [("link", "real"), ("real", "link")])
def test_a_symlink_on_either_side_still_matches(tmp_path, at, workspace_root_restore, location, path):
    context.set_workspace_root(tmp_path / "project")
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    at(tmp_path / location)
    assert volume_path_of(tmp_path / path / "a.haywire") == VolumePath(V, "a.haywire")


def test_at_one_location_the_first_listed_volume_wins(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    volume_store.add("user:volume:same", label="Same", description="", location=tmp_path)
    assert volume_path_of(tmp_path / "a.haywire") == VolumePath(PROJECT_KEY, "a.haywire")
