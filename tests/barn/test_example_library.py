"""The haybale canon's example: haybale-example is found, named by haybale.toml, and fills its registries."""

from __future__ import annotations

from importlib.metadata import entry_points

import pytest

from haybale_example import Library
from haywire.core.library.registry import LibraryRegistry
from haywire.core.node.registry import NodeRegistry
from haywire.ui.widget.registry import WidgetRegistry

pytestmark = pytest.mark.integration


def test_the_entry_point_names_the_library_class() -> None:
    (entry,) = [
        ep for ep in entry_points(group="haywire.libraries") if ep.value == "haybale_example:Library"
    ]

    assert entry.load() is Library


def test_the_identity_comes_from_haybale_toml() -> None:
    identity = Library.class_identity

    assert (identity.name, identity.label) == ("haybale-example", "Example")
    assert identity.linked_libraries == ["haybale_core", "haybale_models"]
    assert identity.file_watcher is False


def test_the_library_is_enabled_and_its_folders_fill_the_registries(library_system) -> None:
    libraries = library_system.injector.get(LibraryRegistry)

    assert libraries.is_library_enabled("haybale-example")
    assert library_system.injector.get(NodeRegistry).has("haybale-example:node:MathOperationNode")
    assert library_system.injector.get(WidgetRegistry).has("haybale-example:widget:KnobWidget")
