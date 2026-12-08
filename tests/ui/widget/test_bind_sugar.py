from __future__ import annotations

from typing import Any

import pytest

from haywire.ui.widget.base import BaseWidget
from tests.ui.widget._sync_fixtures import _RecordingElement, make_float_port

pytestmark = pytest.mark.unit


class _PrimitiveWidget(BaseWidget):
    def build(self) -> Any:
        self.el = _RecordingElement()
        return self.bind(self.el)  # to="value" default


def test_primitive_bind_two_way_view_to_model():
    port = make_float_port()
    w = _PrimitiveWidget(port)
    w.render()
    w.el.value = 8.0
    handler = w.el.handlers["update:modelValue"]
    handler(type("E", (), {"sender": w.el})())  # fire the real view→model handler
    assert port.get_value() == 8.0
