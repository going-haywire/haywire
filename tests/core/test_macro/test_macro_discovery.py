"""Macros are discoverable through ``NodeFactory`` alongside node classes.

The menu, search and the key listing read both registries, so a macro is
offered like any other component. Placing one — ``get_node`` returning a
``MacroNode`` — is not here: that needs the placement class.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.integration

_INPUT = "haywire-core:node:SubgraphInputNode"
_OUTPUT = "haywire-core:node:SubgraphOutputNode"


def _identity(folder_path="/lib"):
    from haywire.core.library.identity import LibraryIdentity

    return LibraryIdentity(label="testlib", name="testlib", folder_path=folder_path, module_name="testlib")


def _document(description=""):
    return {
        "format_version": 1,
        "meta": {"values": {"description": description}, "promoted": {}},
        "nodes": {
            "n0": {"node_id": "n0", "registry_key": _INPUT},
            "n1": {"node_id": "n1", "registry_key": _OUTPUT},
        },
        "edges": {},
        "variables": {},
        "props": {},
        "subgraphs": {},
    }


@pytest.fixture
def factory_with_a_macro(tmp_path, library_system):
    """A NodeFactory over the real node registry plus a one-macro registry."""
    from haywire.core.macro.registry import MacroRegistry
    from haywire.core.node.factory import NodeFactory

    (tmp_path / "Blur.hwm").write_text(json.dumps(_document(description="Softens an image")))
    macro_registry = MacroRegistry()
    macro_registry.add_folder(str(tmp_path), _identity(str(tmp_path)))

    node_registry = library_system.get_node_registry()
    return NodeFactory(node_registry, macro_registry)


def test_the_macro_appears_under_the_macros_root_by_library(factory_with_a_macro):
    """The path is ``macros/<library label>``, so the menu can lift macros into
    one section rather than filing them under each library.
    """
    menu = factory_with_a_macro.get_menu_structure()

    assert "macros/testlib" in menu
    assert [info.identity.label for info in menu["macros/testlib"]] == ["Blur"]


def test_a_macro_is_found_by_label(factory_with_a_macro):
    results = factory_with_a_macro.search_nodes("blur")

    assert [info.identity.registry_key for info in results] == ["testlib:macro:Blur"]


def test_a_hidden_macro_is_not_offered(tmp_path, library_system):
    """list_visible_names is what the menu reads, for macros as for nodes."""
    from haywire.core.macro.registry import MacroRegistry
    from haywire.core.node.factory import NodeFactory

    (tmp_path / "Blur.hwm").write_text(json.dumps(_document()))
    macro_registry = MacroRegistry()
    macro_registry.add_folder(str(tmp_path), _identity(str(tmp_path)))
    template = macro_registry.template("testlib:macro:Blur")
    assert template is not None
    template.identity.hidden = True

    factory = NodeFactory(library_system.get_node_registry(), macro_registry)

    assert "macros/testlib" not in factory.get_menu_structure()
    assert factory.search_nodes("blur") == []
