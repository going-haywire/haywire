"""The haybale canon's example: haybale-example is found, named by haybale.toml, and fills its registries."""

from __future__ import annotations

import pytest

from haywire.core.library.registry import LibraryRegistry
from haywire.core.node.registry import NodeRegistry
from haywire.ui.widget.registry import WidgetRegistry

pytestmark = pytest.mark.integration


def test_the_library_is_enabled_and_its_folders_fill_the_registries(library_system) -> None:
    libraries = library_system.injector.get(LibraryRegistry)

    assert libraries.is_library_enabled("haybale-example")
    assert library_system.injector.get(NodeRegistry).has("haybale-example:node:MathOperationNode")
    assert library_system.injector.get(WidgetRegistry).has("haybale-example:widget:KnobWidget")
