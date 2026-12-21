"""An open graph's id, its name, its save and its run settings, on the session's real haystack."""

from __future__ import annotations

import pytest

from tests.haystack.real_haystack import ADD, saved

pytestmark = pytest.mark.integration


def test_a_saved_graphs_id_is_its_path(haystack, tmp_path):
    """The workspace stores the id to reopen its tab at the next launch, so it must outlive the process."""
    path = tmp_path / "graphs" / "g.haywire"

    entry = saved(haystack, path)

    assert entry.binding_id == str(path)


def test_an_untitled_graphs_id_is_its_graphs(haystack):
    """It has no file, so no launch can reopen it: an id that ends with the process is enough."""
    entry = haystack.create_new()

    assert entry.binding_id == entry.graph.graph_id


def test_a_saved_graph_is_named_by_its_file(haystack, tmp_path):
    entry = haystack.create_new()

    haystack.save_graph(entry, save_as=tmp_path / "graphs" / "My Name.haywire")

    assert entry.display_name == "My Name"


def test_a_save_elsewhere_returns_the_graphs_new_id_and_a_save_in_place_none(haystack, tmp_path):
    """The graph editor rebinds its tab to the id a save returns (``GraphContainer.save``)."""
    entry = haystack.create_new()
    path = tmp_path / "graphs" / "g.haywire"

    assert entry.save(save_as=path) == str(path)
    assert entry.save() is None
    assert entry.unsaved is False


def test_a_save_that_failed_leaves_the_graph_unsaved_under_its_old_id(haystack, tmp_path):
    """``save`` returns no id then: the unsaved mark is how its caller tells (``GraphContainer.save``)."""
    entry = saved(haystack, tmp_path / "graphs" / "g.haywire")
    entry.editor.create_wrapper(ADD, position=(0.0, 0.0))
    entry.graph.force_validation()
    before = entry.binding_id
    (tmp_path / "a file").write_text("")

    assert entry.save(save_as=tmp_path / "a file" / "g.haywire") is None

    assert entry.unsaved is True
    assert entry.binding_id == before


def test_each_graph_has_run_settings_of_its_own(haystack):
    first = haystack.create_new()
    second = haystack.create_new()

    first.run_settings.autorestart = True

    assert second.run_settings.autorestart is False
