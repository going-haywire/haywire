from __future__ import annotations

import sys

import pytest

from haywire.core.di import context
from haywire.core.volumes import (
    PROJECT_KEY,
    VolumeError,
    VolumeEscapeError,
    VolumePath,
    VolumeUndefinedError,
    list_volumes,
    resolve_volume_path,
    volume_location,
)

pytestmark = pytest.mark.unit

V = "user:volume:v"


@pytest.fixture
def at(volume_store):
    """Put volume ``V`` at a location."""

    def _at(location):
        volume_store.add(V, label="v", description="", location=location)

    return _at


def test_project_is_the_workspace_root(tmp_path, workspace_root_restore):
    context.set_workspace_root(tmp_path / "ws")
    assert volume_location(PROJECT_KEY) == tmp_path / "ws"


def test_project_undefined_without_workspace_root(workspace_root_restore):
    context._workspace_root = None
    with pytest.raises(VolumeUndefinedError):
        volume_location(PROJECT_KEY)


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


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlink_loop_is_a_volume_error(tmp_path, at):
    root = tmp_path / "root"
    root.mkdir()
    (root / "loop").symlink_to(root / "loop")
    at(root)
    with pytest.raises(VolumeError):
        resolve_volume_path(VolumePath(V, "loop/x"))


def test_list_volumes_names_each_owner(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    volume_store.ensure("haybale-models:volume:models", label="Models", description="", location=tmp_path)
    owners = {s.key: s.owner for s in list_volumes()}
    assert owners == {
        PROJECT_KEY: "haywire-core",
        "user:volume:scans": "user",
        "haybale-models:volume:models": "haybale-models",
    }
