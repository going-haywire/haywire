"""Menu."""

from __future__ import annotations

from typing import Any, cast

from haybale_core.keys import ARRAY_WIDGET
from haybale_core.nodes.widgets.base import BaseWidgetNode
from haybale_core.types import ARRAY
from haywire.api import CHOICES, MENU_WIDGET, STRING, NodeSettings, NodeType, node, setting


@node(
    label="Menu",
    description="A drop-down that sends the item picked, and shows the item it is fed",
    menu="core/widgets/menu",
    search_tags=["menu", "dropdown", "select", "choice", "widget", "control", "stage"],
    node_type=NodeType.DATA,
)
class MenuNode(BaseWidgetNode):
    """A drop-down that sends the text of the item picked.

    Edit the items in *Options*; they can also be promoted to an inlet. A text
    arriving at *In* is shown and sent on, even one that is not among the options:
    the menu lists such a text while it shows it, and drops it from the list once
    another item is picked or arrives. Last write wins, so a fed menu is a display.
    When the feeding edge goes, the menu keeps its last item.
    """

    value_type = CHOICES
    inlet_type = STRING
    widget_key = MENU_WIDGET
    default_value = "One"
    config_bag = "menu"

    class menu(NodeSettings):
        options = setting[ARRAY[STRING]](
            ["One", "Two", "Three"],
            label="Options",
            description="The items the menu offers, in order",
            widget={"key": ARRAY_WIDGET, "config": {"properties": {"item": {"commit": True}}}},
        )

    def _widget_properties(self) -> dict[str, Any]:
        return {"options": list(cast("list[str]", self.menu.options)), "list_value": True}
