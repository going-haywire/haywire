from __future__ import annotations

import haywire.core.graph.editor  # noqa: F401  (circular-import guard)
from haywire.core.node.properties import NodeProperties


def _fresh_props() -> NodeProperties:
    # NodeProperties is a Settings bag; a bare instance carries descriptor
    # defaults (no registry / node needed for pure default reads).
    return NodeProperties()


def _values(d: dict) -> dict:
    # Settings.to_dict() is nested: {"values": {...}, "promoted": {...}}.
    return d.get("values", {})


def test_manual_size_round_trips():
    p = _fresh_props()
    p.size_adapt = "manual"
    p.width = 321.0
    out = p._to_dict()
    vals = _values(out)
    assert vals["size_adapt"] == "manual"
    assert vals["width"] == 321.0

    p2 = _fresh_props()
    p2._from_dict(out)
    assert p2.size_adapt == "manual"
    assert p2.width == 321.0
