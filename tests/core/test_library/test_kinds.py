from __future__ import annotations

from haywire.core.library.kinds import (
    KIND_FOLDERS,
    canon_area,
    doc_filename,
    kind_registry_map,
    own_docstring,
)

EXPECTED = {
    "node",
    "macro",
    "catalog",
    "type",
    "adapter",
    "widget",
    "skin",
    "setting",
    "theme",
    "panel",
    "editor",
    "state",
    "farmhand",
}


def test_kind_map_covers_every_kind():
    assert set(kind_registry_map()) == EXPECTED
    assert set(KIND_FOLDERS) == EXPECTED


def test_canon_area_handles_irregular_kinds():
    assert canon_area("type") == "datatypes"  # not "types"
    assert canon_area("state") == "states"
    assert canon_area("node") == "nodes"


def test_doc_filename_replaces_all_colons():
    assert doc_filename("lib:node:resize_image") == "lib.node.resize_image.md"
    assert doc_filename("lib:widget:x") == "lib.widget.x.md"


def test_own_docstring_never_inherits():
    class Base:
        """Base prose."""

    class Documented(Base):
        """Own prose.

        More.
        """

    class Undocumented(Base):
        pass

    assert own_docstring(Documented) == "Own prose.\n\nMore."
    assert own_docstring(Undocumented) == ""
    assert own_docstring(Documented()) == ""  # a document component is an instance
