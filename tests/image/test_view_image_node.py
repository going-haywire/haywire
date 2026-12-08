"""View Image: passes the image on, and its Mode sets the viewer's mode."""

from __future__ import annotations

import importlib
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from tests.conftest import make_node

pytestmark = pytest.mark.integration


def _view(graph: Any) -> Any:
    cls = importlib.import_module("haybale_image.nodes.view_image").ViewImageNode
    wrapper = make_node(graph, cls.class_identity.registry_key, position=(0, 0))
    assert isinstance(wrapper.node, cls), "an unknown key yields an ErrorNode"
    return wrapper.node


def _mode(node: Any) -> Any:
    return node.ports["image"].widget_config["properties"]["mode"]


def test_view_image_passes_image_through(graph_with_library_system):
    value_mod = importlib.import_module("haybale_image.value")
    node = _view(graph_with_library_system)
    img = value_mod.ImageValue.from_array(np.zeros((4, 6, 3), np.uint8))
    assert node.worker(MagicMock(), image=img) == "next"
    assert node.ports["image_out"].get_value() is img
