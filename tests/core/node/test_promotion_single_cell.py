"""Characterization + single-cell tests for promotion-as-direction (P5).

Task 1 pins the *current* inlet-only promotion behaviour through the public
surface (``promote_setting``/``demote_setting``, node ``to_dict``/``from_dict``
round-trip, the read of a linked promoted inlet) so the reference-sharing rework
(Task 2+) is provably behaviour-preserving for the inlet case, and so the new
outlet direction extends a green base.

Later tasks (2, 3, 4, 5) append their own assertions here.
"""

from __future__ import annotations

import pytest

from haywire.core.errors import Refusal

pytestmark = pytest.mark.integration


def _link_and_push(node, pid, value):
    """Simulate an upstream-driven value on a promoted inlet: stamp a linked edge
    so ``is_linked()`` is True, then push the value onto the port's field.
    """
    port = node.ports[pid]
    port.incoming.linked["fake_edge"] = object()  # is_linked() only checks length
    port.set_value(value, edge_id="fake_edge")


# ---------------------------------------------------------------------------
# Task 1: characterize the current inlet promotion path
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Task 2: reference-sharing spine (bind_field / unbind_field)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Task 3: promote(direction) — inlet / outlet, two flag checks
# ---------------------------------------------------------------------------


def _make_mixed_bag_node(library_system):
    """A node whose bag carries a plain, a shadow, and a watch FLOAT field.

    shadowed/watched mirror TestingSettings.default_intensity (a real
    cross-bag LibrarySettings global, forced to 0.5 here) — same-bag
    mirroring is no longer supported (mirrors= must reference a field on a
    different class).
    """
    from haybale_testing.settings.testing import TestingSettings
    from haywire.barn.builtin.types import FLOAT
    from haywire.core.di.context import set_settings_registry, set_type_registry
    from haywire.core.node import BaseNode, node
    from haywire.core.settings import NodeSettings, setting, shadow, watch

    set_type_registry(library_system.get_type_registry())
    set_settings_registry(library_system.get_settings_registry())

    registry = library_system.get_settings_registry()
    registry.set_global(TestingSettings.default_intensity._setting_key, 0.5)

    bag_cls = type(
        "mixed",
        (NodeSettings,),
        {
            "plain": setting[FLOAT](0.5),
            "shadowed": shadow(TestingSettings.default_intensity, type_=FLOAT),
            "watched": watch(TestingSettings.default_intensity, type_=FLOAT),
        },
    )
    node_cls: type = node(label="Mixed Promotion Node")(
        type("_MixedPromotionNode", (BaseNode,), {"cfg": bag_cls})
    )
    stub = type(
        "W",
        (),
        {
            "node_id": "w1",
            "notify": lambda *a, **k: None,
            "mark_as_structuraly_dirty": lambda *a, **k: None,
            "redraw": lambda *a, **k: None,
        },
    )()
    return node_cls("n1", stub)


def test_watch_to_inlet_rejected_watch_to_outlet_ok(library_system):
    from haywire.core.node.promotion import promote_setting
    from haywire.core.types.enums import PortType

    node = _make_mixed_bag_node(library_system)
    with pytest.raises(Refusal, match="inlet"):
        promote_setting(node, "cfg", "watched", direction=PortType.INLET)
    promote_setting(node, "cfg", "watched", direction=PortType.OUTLET)
    port = node.ports[type(node.cfg).__dict__["watched"].storage_key]
    assert port.is_outlet()
    assert port.is_linked_lazy is True
