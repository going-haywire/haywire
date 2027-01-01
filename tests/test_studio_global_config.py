"""The studio's global config folder, ``~/.haywire``: it lies under the home folder as it is when used."""

from __future__ import annotations

import pytest


@pytest.mark.unit
def test_a_recent_project_is_recorded_under_a_home_set_after_import(tmp_path, monkeypatch):
    """The list is written under the home as it is when used, not as it was at import (#742).

    A folder fixed at import kept whichever home the first import of the process saw, so a test's
    fake home caught every later write of the worker, and a real one every write of a test.
    """
    import haywire_studio.config as cfg

    monkeypatch.setenv("HOME", str(tmp_path))

    cfg.add_recent_project(str(tmp_path / "project"))

    assert (tmp_path / ".haywire" / "recent_projects.toml").is_file()
    assert cfg.get_recent_projects() == [str(tmp_path / "project")]
