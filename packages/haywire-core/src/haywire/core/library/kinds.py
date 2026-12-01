"""Canonical component-kind maps: kind -> registry, kind -> source folder, kind -> canon-doc area.

Single source shared by the studio farmhands, the docs generator, and the marketplace
drill-down tools.
"""

from __future__ import annotations

import inspect
from typing import Any


def kind_registry_map() -> dict[str, type]:
    """Registry-key kind segment -> registry class (the component registries + farmhand)."""
    from haywire.core.adapter.registry import AdapterRegistry
    from haywire.core.catalog.registry import CatalogRegistry
    from haywire.core.farmhand import FarmhandRegistry
    from haywire.core.macro.registry import MacroRegistry
    from haywire.core.node.registry import NodeRegistry
    from haywire.core.settings import SettingsRegistry
    from haywire.core.state import StateRegistry
    from haywire.core.types.registry import TypeRegistry
    from haywire.ui.editor.registry import EditorRegistry
    from haywire.ui.panel.registry import PanelRegistry
    from haywire.ui.skin.registry import SkinRegistry
    from haywire.ui.themes.registry import ThemeRegistry
    from haywire.ui.widget.registry import WidgetRegistry

    return {
        "node": NodeRegistry,
        "macro": MacroRegistry,
        "catalog": CatalogRegistry,
        "type": TypeRegistry,
        "adapter": AdapterRegistry,
        "widget": WidgetRegistry,
        "skin": SkinRegistry,
        "setting": SettingsRegistry,
        "theme": ThemeRegistry,
        "panel": PanelRegistry,
        "editor": EditorRegistry,
        "state": StateRegistry,
        "farmhand": FarmhandRegistry,
    }


KIND_FOLDERS = {
    "node": "nodes",
    "macro": "macros",
    "catalog": "catalog",
    "type": "types",
    "adapter": "adapters",
    "widget": "widgets",
    "skin": "skins",
    "setting": "settings",
    "theme": "themes",
    "panel": "panels",
    "editor": "editors",
    "state": "states",
    "farmhand": "farmhands",
}

_KIND_TO_AREA = {
    "node": "nodes",
    "macro": "macros",
    "catalog": "catalogs",
    "type": "datatypes",
    "adapter": "adapters",
    "widget": "widgets",
    "skin": "skins",
    "setting": "settings",
    "theme": "themes",
    "panel": "panels",
    "editor": "editors",
    "state": "states",
    "farmhand": "farmhands",
}


def canon_area(kind: str) -> str:
    """The ``docs/components/<area>`` directory name for a component kind."""
    return _KIND_TO_AREA.get(kind, f"{kind}s")


def doc_filename(registry_key: str) -> str:
    """Flat per-component doc filename: 'lib:node:x' -> 'lib.node.x.md'."""
    return registry_key.replace(":", ".") + ".md"


def own_docstring(component: Any) -> str:
    """The component class's own docstring, cleaned; ``""`` when it wrote none.

    Never one inherited through the MRO: ``inspect.getdoc`` would return a base
    class's docstring (for a node, ``BaseNode``'s) as if the component had written
    it. A document component (a macro, a catalog entry) is an instance, whose prose
    is its identity's description, so it has no docstring here either.
    """
    if not isinstance(component, type):
        return ""
    own_doc = component.__dict__.get("__doc__")
    return inspect.cleandoc(own_doc) if own_doc else ""
