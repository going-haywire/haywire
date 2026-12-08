"""GraphSettings flavour + GraphProperties bag + graph() factory.

The graph→framework hop is the EXISTING registry-key mirror; these tests
prove it works on a graph-owned bag (unset tracks, set wins, reset resumes)
and that the graph() declaration API validates eagerly.
"""

from __future__ import annotations

import pytest

from haywire.core.di.test_config import create_test_settings_registry
from haywire.core.graph.properties import GraphProperties
from haywire.core.settings import graph
from haywire.core.skin.settings import NodeDefaultSkinSettings

pytestmark = [pytest.mark.unit, pytest.mark.core]

SKIN_KEY = "ui.node.default.skin.studio_skin"


@pytest.fixture(autouse=True)
def _isolate_di_settings_registry():
    """BaseGraph.__init__ requires the DI context's settings registry to be
    configured (get_settings_registry(), no constructor override — matches
    NodeData.__init__). Snapshot/restore the module-global slot around each
    test so a set_settings_registry() call here doesn't leak into other
    test files in the same process.
    """
    from haywire.core.di import context as di_context

    saved = di_context._settings_registry
    try:
        yield
    finally:
        di_context._settings_registry = saved


def _make_bag():
    registry = create_test_settings_registry()
    # register_schema is idempotent, so registering explicitly here is safe
    # even if NodeDefaultSkinSettings self-registered elsewhere.
    registry.register_schema(NodeDefaultSkinSettings)
    bag = GraphProperties(registry=registry, graph=None)
    bag._subscribe_settings()
    return registry, bag


def test_graph_factory_rejects_non_graphsettings_src():
    with pytest.raises(TypeError, match="GraphSettings"):
        graph(src=NodeDefaultSkinSettings.studio_skin)  # a FrameworkSettings field


def test_unset_tracks_framework_value():
    registry, bag = _make_bag()
    registry.set_global(SKIN_KEY, "skin-A")
    assert bag.default_skin == "skin-A"
    registry.set_global(SKIN_KEY, "skin-B")
    assert bag.default_skin == "skin-B"


def test_local_set_wins_and_reset_resumes_tracking():
    registry, bag = _make_bag()
    registry.set_global(SKIN_KEY, "skin-A")
    bag.default_skin = "skin-local"
    assert bag.default_skin == "skin-local"
    assert bag._is_locally_set("default_skin")
    registry.set_global(SKIN_KEY, "skin-C")
    assert bag.default_skin == "skin-local"  # set ignores
    bag._reset("default_skin")
    assert bag.default_skin == "skin-C"  # back on the chain
    registry.set_global(SKIN_KEY, "skin-D")
    assert bag.default_skin == "skin-D"  # tracking resumed


def test_cleanup_detaches_registry_subscription():
    registry, bag = _make_bag()
    registry.set_global(SKIN_KEY, "skin-A")
    bag._cleanup()
    registry.set_global(SKIN_KEY, "skin-Z")
    # The dead bag must not have been re-synced (cell untouched after cleanup).
    desc = type(bag)._settings_descriptors()["default_skin"]
    assert bag._cell_for(desc).get_value() == "skin-A"


def _make_registry():
    """Build an isolated registry AND make it the ambient DI registry, since
    BaseGraph.__init__ requires get_settings_registry() to resolve (no
    constructor override — see _isolate_di_settings_registry above).
    """
    from haywire.core.di.context import set_settings_registry

    registry = create_test_settings_registry()
    registry.register_schema(NodeDefaultSkinSettings)
    set_settings_registry(registry)
    return registry


def test_base_graph_uses_the_ambient_di_registry():
    from haywire.core.graph.base import BaseGraph

    registry = _make_registry()
    graph_obj = BaseGraph(filestem="G")
    registry.set_global(SKIN_KEY, "skin-A")
    assert graph_obj.props.default_skin == "skin-A"
