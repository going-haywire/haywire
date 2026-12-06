"""A node drawn as its title, with its pins on the card's edges: the skin canon's example."""

from __future__ import annotations

from nicegui import ui

from haywire.api import BaseSkin, DataPort, LayoutDirection, NodeWrapper, render_pin, skin

# --8<-- [start:title_skin]
_PIN_GUTTER = 18
# render_pin offsets each pin against the padding the card paints, so the two must match.
_CARD_PADDING = 8
_LAYOUT = LayoutDirection.LEFT_TO_RIGHT


@skin(label="Title", description="The node's title, with its pins on the card's edges", hidden=True)
class TitleSkin(BaseSkin):
    """Draws a node as its title, with each pin on the card edge its side names."""

    def render(self, main_card: ui.card, wrapper: NodeWrapper, *, on_stage: bool):
        sides: dict[str, list[DataPort]] = {}
        for port in wrapper.node.get_visible_ports():
            if port.has_pin():
                sides.setdefault(_LAYOUT.side_for(port), []).append(port)
        rows = max((len(ports) for ports in sides.values()), default=0)

        # node-card, drag-handle and zoom-pan-lod0 are the canvas's contract with every card.
        main_card.classes("node-card drag-handle zoom-pan-lod0").style(
            "background: var(--hw-node-bg); color: var(--hw-node-text-color);"
            " border: var(--hw-node-border-width) solid var(--hw-node-border-color);"
            " border-radius: var(--hw-node-border-radius);"
            f" position: relative; overflow: visible; padding: {_CARD_PADDING}px;"
            f" min-height: {rows * _PIN_GUTTER + 2 * _CARD_PADDING}px;"
            " display: flex; flex-direction: column; justify-content: center;"
        )
        with main_card:
            ui.label(wrapper.node.display_label).classes("text-sm whitespace-nowrap px-3")
            for edge, ports in sides.items():
                with ui.element("div").style(
                    "position: absolute; display: flex; flex-direction: column; overflow: visible;"
                    f" top: 0; bottom: 0; justify-content: center; {edge}: {_CARD_PADDING}px;"
                ):
                    for port in ports:
                        render_pin(
                            port,
                            wrapper.node_id,
                            layout=_LAYOUT,
                            pin_gutter=_PIN_GUTTER,
                            card_padding=_CARD_PADDING,
                            pin_protrusion=0,
                            pin_icons=self.pin_icons,
                            on_stage=on_stage,
                        )


# --8<-- [end:title_skin]
