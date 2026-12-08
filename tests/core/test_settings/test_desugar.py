from __future__ import annotations

from haywire.barn.builtin.types import FLOAT
from haywire.core.settings import NodeSettings, setting


def test_min_max_desugar_to_number_config():
    class bag(NodeSettings):
        x = setting[FLOAT](0.5, min=0.0, max=1.0)

    d = bag.__dict__["x"]
    # No explicit widget=, no widget_config override -> type default (NumberWidget), bounds in config.
    assert d.widget_key == "haywire-core:widget:NumberWidget"
    assert d.widget_config["properties"]["min"] == 0.0
    assert d.widget_config["properties"]["max"] == 1.0
