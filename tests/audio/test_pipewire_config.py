"""This program's own PipeWire configuration: PipeWire's files linked, plus ``loop.cancel = false``."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from haybale_audio.io import pipewire_config
from haybale_audio.io.pipewire_config import (
    CONFIG_DIR_VARIABLE,
    DROP_IN,
    build_config,
    config_sources,
)
from haybale_audio.io.pipewire_config import use_own_config as real_use_own_config

pytestmark = pytest.mark.unit


def _write(path: Path, text: str = "context.properties = {}\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def dirs(tmp_path: Path) -> tuple[Path, Path, Path]:
    """PipeWire's shipped configuration, the system's and the user's."""
    shipped, system, user = tmp_path / "usr-share", tmp_path / "etc", tmp_path / "home"
    _write(shipped / "jack.conf")
    _write(shipped / "client.conf")
    _write(shipped / "jack.conf.d" / "10-shipped.conf")
    _write(system / "jack.conf", "context.properties = { log.level = 1 }\n")
    _write(system / "client.conf.d" / "20-system.conf")
    _write(user / "jack.conf.d" / "30-user.conf")
    (shipped / "client.conf.avail").mkdir()
    _write(shipped / "client.conf.avail" / "20-upmix.conf")
    return shipped, system, user


def test_the_folder_links_what_pipewire_reads_the_strongest_first_and_adds_the_drop_in(dirs, tmp_path):
    shipped, system, user = dirs
    folder = build_config([shipped, system, user], tmp_path / "own")
    assert folder is not None
    assert (folder / "jack.conf").resolve() == (system / "jack.conf").resolve(), (
        "the system's replaces the shipped"
    )
    assert (folder / "client.conf").resolve() == (shipped / "client.conf").resolve()
    assert sorted(p.name for p in (folder / "jack.conf.d").iterdir()) == [
        "10-shipped.conf",
        "30-user.conf",
        "99-haywire.conf",
    ]
    assert (folder / "client.conf.d" / "20-system.conf").is_symlink()
    assert not (folder / "client.conf.avail").exists(), "only what PipeWire reads"
    drop_in = folder / DROP_IN
    assert not drop_in.is_symlink()
    assert "loop.cancel = false" in drop_in.read_text(encoding="utf-8")


def test_the_same_configuration_gives_the_same_folder_and_another_file_a_new_one(dirs, tmp_path):
    shipped, system, user = dirs
    root = tmp_path / "own"
    first = build_config([shipped, system, user], root)
    assert build_config([shipped, system, user], root) == first, "programs started at once share it"
    _write(user / "pipewire.conf.d" / "40-new.conf")
    second = build_config([shipped, system, user], root)
    assert second is not None
    assert second != first
    assert (second / "pipewire.conf.d" / "40-new.conf").is_symlink()
    assert [p.name for p in root.iterdir() if p.name.startswith(".")] == [], "nothing half made is left"


def test_without_a_jack_configuration_nothing_is_made(tmp_path):
    shipped = tmp_path / "usr-share"
    _write(shipped / "client.conf")
    assert build_config([shipped, tmp_path / "missing"], tmp_path / "own") is None
    assert not (tmp_path / "own").exists()


def test_the_sources_are_pipewires_folders_or_the_one_it_is_pointed_at(tmp_path):
    own = tmp_path / "own"
    home = {"HOME": "/home/someone"}
    assert config_sources(home, own)[-1] == Path("/home/someone/.config/pipewire")
    assert config_sources({**home, "XDG_CONFIG_HOME": "/xdg"}, own)[-1] == Path("/xdg/pipewire")
    assert config_sources({**home, CONFIG_DIR_VARIABLE: "/mine"}, own) == [Path("/mine")]
    inherited = {**home, CONFIG_DIR_VARIABLE: str(own / "0123456789abcdef")}
    assert config_sources(inherited, own)[-1] == Path("/home/someone/.config/pipewire"), (
        "a program started by this one reads PipeWire's folders again, not its parent's"
    )


def test_linux_points_this_process_at_its_own_folder_once(dirs, tmp_path, monkeypatch):
    shipped, system, user = dirs
    monkeypatch.setattr(pipewire_config, "SYSTEM_DIRS", (shipped, system))
    monkeypatch.setattr(pipewire_config, "_tried", False)
    monkeypatch.setattr(pipewire_config, "_folder", None)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(user.parent))
    monkeypatch.setenv(CONFIG_DIR_VARIABLE, "")  # undone after the test, whatever the code sets
    monkeypatch.delenv(CONFIG_DIR_VARIABLE)
    (user.parent / "pipewire").symlink_to(user)
    folder = real_use_own_config()
    assert folder is not None
    assert os.environ[CONFIG_DIR_VARIABLE] == str(folder)
    assert (folder / "jack.conf.d" / "30-user.conf").is_symlink(), "the user's drop-in is kept"
    assert real_use_own_config() == folder, "once"


def test_elsewhere_nothing_changes(monkeypatch):
    monkeypatch.setattr(pipewire_config, "_tried", False)
    monkeypatch.setattr(pipewire_config, "_folder", None)
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setenv(CONFIG_DIR_VARIABLE, "")  # undone after the test, whatever the code sets
    monkeypatch.delenv(CONFIG_DIR_VARIABLE)
    assert real_use_own_config() is None
    assert CONFIG_DIR_VARIABLE not in os.environ
