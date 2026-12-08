"""IMAGE types and the layout adapters, resolved through the adapter factory."""

from __future__ import annotations

import importlib
from typing import Any

import numpy as np
import pytest

pytestmark = pytest.mark.integration


def _types() -> Any:
    return importlib.import_module("haybale_image.types.image")


def _value() -> Any:
    return importlib.import_module("haybale_image.value")


def _img(layout: Any, channels: int = 0) -> Any:
    shape = (2, 3) if channels == 0 else (2, 3, channels)
    return _value().ImageValue.from_array(np.full(shape, 200, dtype=np.uint8))


def _chain(library_system: Any, src: Any, dst: Any) -> Any:
    first, error = library_system.get_adapter_factory().create_chain(src, dst, "edge-test")
    assert error is None, error
    return first


def _named(adapter: Any) -> list[str]:
    """Class names along the chain, terminal ReturnAdapter dropped."""
    names = []
    while adapter is not None and type(adapter).__name__ != "ReturnAdapter":
        names.append(type(adapter).__name__)
        adapter = getattr(adapter, "child", None)
    return names


def test_to_dict_is_descriptive_and_from_dict_is_empty(graph_with_library_system):
    t, v = _types(), _value()
    assert t.RGB_IMAGE().to_dict() == {"value": {"width": 0, "height": 0, "layout": v.Layout.RGB.value}}
    restored = t.RGBA_IMAGE.from_dict({"value": {}})
    assert restored.is_empty
    assert restored.layout is v.Layout.RGBA
    assert t.IMAGE.from_dict({}).layout is v.Layout.GRAY


def test_rgba_to_rgb_drops_alpha(graph_with_library_system, library_system):
    t, v = _types(), _value()
    adapter = _chain(library_system, t.RGBA_IMAGE, t.RGB_IMAGE)
    out = adapter.convert(_img(v.Layout.RGBA, 4))
    assert out.layout is v.Layout.RGB
    assert out.array(np.uint8).shape == (2, 3, 3)
