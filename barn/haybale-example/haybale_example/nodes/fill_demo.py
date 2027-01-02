"""FillDemoNode — a compound BaseType with a custom widget, wired end to end.

Exists to exercise :class:`FILL` in a real node card rather than only in unit
tests: the config port renders the FillWidget, and the outlet hands the fill's
generated CSS to anything downstream.

Read this alongside ``types/fill.py`` (the type) and ``widgets/fill_widget.py``
(its editor) when building a structured type of your own.
"""

from __future__ import annotations

from haybale_example.types.fill import FILL
from haywire.api import STRING, BaseNode, ExecutionContext, NodeType, node


@node(
    label="Fill Demo",
    description="Edits a solid/linear/radial fill and outputs it as a CSS value.",
    search_tags=["fill", "gradient", "colour", "color", "css", "example"],
    menu="examples/appearance",
    node_type=NodeType.DATA,
)
class FillDemoNode(BaseNode):
    """Edits a solid/linear/radial fill and outputs it as a CSS value."""

    def init(self):
        # A CONFIG port: the fill is authored on the card, not fed by an edge.
        # FILL carries its own widget_key, so no `widget=` is needed here — the
        # FillWidget is chosen by the type.
        self.add(
            FILL.as_config(id="fill", label="Fill", description="The solid, linear or radial fill to edit")
        )

        self.add(STRING.as_outlet(id="css", label="CSS", description="The fill as a CSS background value"))

    def worker(self, context: ExecutionContext, fill: FILL) -> str | None:
        # to_css() is total: every reachable field combination yields a valid
        # `background` value, so this needs no guarding.
        self.out("css", fill.to_css())
        return None
