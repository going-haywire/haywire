from __future__ import annotations

from haywire.barn.builtin import widget_keys
from haywire.barn.builtin.types import CHOICES, FLOAT
from haywire.core.settings import Settings, setting


class Bag(Settings):
    plain = setting[FLOAT](0.5, min=0.0, max=1.0)
    picked = setting[CHOICES]("fast", widget_config={"options": ["fast", "precise"]})


def test_choices_type_carries_select_and_options():
    d = Bag.__dict__["picked"]
    assert d.widget_key == widget_keys.MENU_WIDGET
    assert d.widget_config["properties"]["options"] == ["fast", "precise"]
