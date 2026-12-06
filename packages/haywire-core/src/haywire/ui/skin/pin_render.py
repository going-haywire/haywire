"""Framework pin-rendering helpers shared by node skins.

These were extracted from ``NodeSkin`` so any skin — including ones that do
**not** subclass ``NodeSkin`` (and therefore carry none of its layout
settings) — can render connection-compatible pins. The functions emit the
``data-*`` attributes the Vue connection layer reads; that DOM contract is the
real coupling, not any particular skin base class.

``NodeSkin`` keeps thin wrappers that call these with its settings; standalone
skins (e.g. the reroute skin) call them directly with literal geometry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import ui
from nicegui.elements.mixins.color_elements import QUASAR_COLORS, TAILWIND_COLORS
from nicegui.elements.mixins.text_element import TextElement

from haywire.core.access import LevelMode
from haywire.core.types import DataPort, LayoutDirection
from haywire.ui.access_stamp import stamp_requires
from haywire.ui.hover_tip import TIP_DESC_ATTR, set_hover_tip

from ..utils import generate_pin_uuid
from .pin_icons import DEFAULT_PIN_ICONS, PinIconResolver

if TYPE_CHECKING:
    from haywire.core.node.node_wrapper import NodeWrapper


class PinGlyph(TextElement):
    """A pin's Material glyph as a NATIVE ``<i>`` instead of a Quasar ``q-icon``.

    The markup is deliberately identical to what ``q-icon`` emits for a
    Material ligature — same ``<i>`` tag, same ``q-icon notranslate
    material-icons`` classes, same ligature text, same ``aria-hidden``. So
    Quasar's own ``.q-icon`` rules still supply the box (``width/height: 1em``,
    ``box-sizing: content-box``) and ``.material-icons`` still supplies the
    font. Nothing about the rendered pin changes, which matters because the
    edge layer reads ``getBoundingClientRect()`` off this element and
    ``shell.py``'s icon-dimming rules match ``.q-icon`` (guarded by
    ``:not(.connection-pin)``).

    The point is what it is NOT: a Vue component. NiceGUI renders the whole
    page as ONE component that rebuilds a VNode per element on every update,
    and a component costs roughly 3x a native tag there. Pins are the largest
    single population in a graph — one per port, 6,600 on a 300-node graph —
    so moving them off ``q-icon`` measured **723 -> 619 ms (-14%)** on a whole-page
    update. See ``.insights/project_browser_rendering_cost.md``.

    Two things ``q-icon`` did that a native tag cannot, and are done by
    ``render_pin`` instead: ``size`` becomes an inline ``font-size``, and
    ``color`` becomes either a ``text-*`` class (Quasar/Tailwind palette name)
    or an inline ``color`` — mirroring NiceGUI's own ``TextColorElement``.
    """

    def __init__(self, icon: str) -> None:
        super().__init__(tag="i", text=icon)
        self._props["aria-hidden"] = "true"


def _pin_color_css(color: str | None) -> tuple[str, str]:
    """Split a pin colour into (extra class, inline style), as NiceGUI does.

    ``TextColorElement`` routes a palette name to a ``text-*`` class and
    anything else (the documented case — ``DataTypeIdentity.color`` is a hex
    string) to an inline ``color``. ``q-icon`` used to do this for us.
    """
    if not color:
        return "", ""
    if color in QUASAR_COLORS or color in TAILWIND_COLORS:
        return f" text-{color}", ""
    return "", f"color: {color}; "


def resolve_layout_direction(wrapper: NodeWrapper) -> LayoutDirection:
    """The node's own layout direction (framework < graph < node).

    Reads ``node.props.layout_direction``, whose ``graph()`` mirror already
    resolves the chain. Anything unexpected degrades to ``LEFT_TO_RIGHT`` —
    this is on the render path, so it must never raise.
    """
    try:
        return LayoutDirection.coerce(wrapper.node.props.layout_direction)
    except Exception:
        return LayoutDirection.LEFT_TO_RIGHT


def resolve_graph_layout_direction(wrapper: NodeWrapper) -> LayoutDirection:
    """The owning GRAPH's layout direction, ignoring any per-node override.

    For skins whose shape is dictated by the graph rather than the node — the
    reroute skin, which is a dot on a wire and must follow the wire.
    """
    try:
        return LayoutDirection.coerce(wrapper.graph.props.layout_direction)
    except Exception:
        return LayoutDirection.LEFT_TO_RIGHT


def port_type_name(port: DataPort) -> str:
    """Return *port*'s data-type name as code spells it, or ``—``.

    For example ``FLOAT`` or ``ARRAY[FILE_PATH]``.
    """
    type_cls = getattr(port, "type_cls", None)
    return getattr(type_cls, "__name__", "") or "—"


def add_pin_tooltip(pin_el: ui.element, pin: DataPort, trigger_el: ui.element | None = None) -> None:
    """Show a port's label, data type and description while the pointer is over its pin.

    The first line reads ``Label: TYPE`` (see ``port_type_name``); the description
    line is omitted when the port has no description. The text
    is written onto the trigger as attributes and drawn by the page's hover-tip
    script (see ``haywire.ui.hover_tip``), so a pin registers no listener and a
    hover makes no round trip. Pages built by ``AppShell`` install that script.

    ``trigger_el`` is what the user hovers to see the tip, for a pin whose widget
    stands in for it. ``pin_el`` is then left as it is. A widget that already
    writes the tip's second line on its root keeps it: ``LabelWidget`` shows its
    whole text there, under the port's label and type.

    Without ``trigger_el`` the pin is stamped ``view`` (``stamp_requires``), so its
    tooltip shows in every level mode. A separate trigger is left as it is: whether
    it takes pointer input is its own element's rule (a widget carries its own stamp).

    A trigger must be one thing the user points at — a pin, a widget, a fold's
    triangle — never a container spanning a label and a widget, and no trigger
    may contain another (``tests/ui/skin/test_tooltip_triggers.py``).
    """
    trigger = trigger_el if trigger_el is not None else pin_el
    if trigger_el is None:
        stamp_requires(pin_el, LevelMode.VIEW)
    description = "" if TIP_DESC_ATTR in trigger.props else pin.description or ""
    set_hover_tip(trigger, pin.label, type_name=port_type_name(pin), description=description)


def render_pin(
    pin: DataPort,
    node_id: str,
    *,
    layout: LayoutDirection = LayoutDirection.LEFT_TO_RIGHT,
    cell_style: str = "",
    pin_gutter: int,
    card_padding: int,
    pin_protrusion: int,
    pin_icons: PinIconResolver | None = None,
    on_stage: bool,
) -> ui.element | None:
    """Render a connection-compatible pin and return the created element.

    With ``on_stage=True`` a port whose ``on_stage`` is false draws nothing and
    this returns ``None``; with ``False`` every port with a glyph draws a pin.

    Emits the ``data-*`` attributes the Vue connection layer needs. Geometry is
    passed explicitly (``pin_gutter`` / ``card_padding`` / ``pin_protrusion``)
    so callers without a settings object can supply literals. ``card_padding``
    must be the padding on the axis this pin crosses — the caller picks it,
    because only the caller knows which padding its card actually paints.

    ``layout`` decides which card edge the pin sits on and which way its edge
    leaves: BOTH are derived from it here, and that is the point. The CSS side
    and the ``data-pin-dir-x/y`` vector must never be computed independently —
    a mismatch renders pins on the correct edge with edges curving the wrong
    way, and nothing reports it. Defaults to ``LEFT_TO_RIGHT`` so a skin that
    does not pass one keeps the historical behaviour verbatim.

    ``cell_style`` is appended to the pin element's own style, letting the
    caller place the pin directly into a grid cell (grid-column / *-self
    centering).

    ``pin_icons`` supplies the skin's glyph vocabulary; omitting it uses the
    framework's. A glyph declared on the port or its type wins over it either
    way — see :class:`~haywire.ui.skin.pin_icons.PinIconResolver`.

    In a vertical layout the pin is turned by the custom property
    ``--hw-pin-rotate``, not by ``transform``: a CSS rule that scales a pin writes
    ``transform: var(--hw-pin-rotate, ) scale(...)``, or it undoes the turn. A pin
    given the class ``hw-pin-reveal`` stays hidden, keeping its box, until its card
    is hovered or an edge is dragged; hide a pin no other way, since a pin with no
    box reads as sitting at the viewport's origin.

    The ``data-pin-id`` emitted below is also what makes the pin menu work:
    the canvas detects a pin structurally from it, exactly as it detects a
    node or an edge, and opens the framework's ``PinMenu``. A skin therefore
    neither opts into a pin menu nor can suppress it — that is no longer a
    host concern, and no menu attribute belongs here (ADR-0029, Routing).
    ``data-hw-menu-surface-id`` exists only for a menu the framework knows
    nothing about, and a skin adds it to its own elements, not to a pin.
    """
    if on_stage and not pin.on_stage:
        return None

    pin_direction = "swinglet" if pin.is_swinglet() else "inlet" if pin.is_inlet() else "outlet"
    pin_uuid = generate_pin_uuid(node_id, pin.id)

    # One source for both the CSS side and the direction vector.
    side = layout.side_for(pin)
    dir_x, dir_y = layout.vector_for(pin)

    common_props = (
        f'id="{pin_uuid}" '
        f'data-node-id="{node_id}" '
        f'data-pin-id="{pin.id}" '
        f'data-pin-wire="{pin.wire_key or ""}" '
        f'data-pin-dir="{pin_direction}" '
        f'data-pin-dir-x="{dir_x}" '
        f'data-pin-dir-y="{dir_y}" '
        f'data-hw-layout="{layout.value}"'
    )
    if pin.on_stage:
        # A stage canvas starts an edge drag only from such a pin.
        common_props += " data-pin-on-stage"

    pin_size = f"{pin_gutter}px"
    # offset = card padding + half gutter (pin's natural inset) + desired protrusion
    offset_px = card_padding + pin_gutter // 2 + pin_protrusion
    pin_offset = f"position: relative; {side}: -{offset_px}px; cursor: crosshair; "
    glyph_transform = layout.glyph_transform
    if glyph_transform:
        # Re-aim the glyph for this direction. LayoutDirection owns the mapping
        # so the transform cannot drift from the side/vector it must agree with;
        # every value is centre-origin, leaving getBoundingClientRect() — which
        # the edge layer reads — unchanged.
        #
        # Every non-L2R direction needs one, not just the vertical pair: R2L
        # moves inlets to the right edge, so an un-mirrored glyph points out of
        # the card instead of into it, and B2T reverses T2B's flow so it needs
        # the opposite quarter turn. Symmetric DATA icons hide the omission;
        # CALLBACK's directional arrows are where it shows.
        #
        # Published as a CUSTOM PROPERTY, not as `transform` directly: canvas.vue
        # scales pins on hover, on drag-anchor, and on invalid-target, each by
        # writing the whole `transform` property. A raw transform here would be
        # replaced (not composed) by any of them and the pin would snap back to
        # its unaimed orientation. Every one of those rules composes
        # `var(--hw-pin-rotate, )` in front of its scale instead.
        pin_offset += f"--hw-pin-rotate: {glyph_transform}; "
    pin_offset += cell_style

    # Resolve the pin's icon from its type and wire type; everything else
    # (classes, color, data-type, props chain) is identical across pins.
    icon = _resolve_pin_icon(pin, pin_icons)
    if icon is None:
        # A port without a pin (config, fold) draws nothing.
        return None

    # Every pin's port carries a data type; advertise it for all wire types so
    # the Vue layer's compatibility hint can match by type (CONTROL/CALLBACK
    # previously omitted it and matched only by the undefined===undefined
    # coincidence). Connection VALIDITY keys off the wire key, not this attribute.
    pin_data_type = pin.stored_type.class_identity.registry_key

    # `q-icon`'s size/color props have no meaning on a native tag — see PinGlyph.
    color_class, color_style = _pin_color_css(pin.color)

    return (
        PinGlyph(icon)
        .classes(f"q-icon notranslate material-icons port connection-pin zoom-pan-lod0{color_class}")
        .style(f"font-size: {pin_size}; {color_style}{pin_offset}")
        .props(f'{common_props} data-pin-data-type="{pin_data_type}" data-pin-color="{pin.color}"')
    )


def _resolve_pin_icon(pin: DataPort, pin_icons: PinIconResolver | None = None) -> str | None:
    """Return the glyph *pin* draws, or ``None`` for a port without a pin.

    Delegates to *pin_icons* (the shared default when a skin supplies none),
    which resolves the declared icon, then its own map. See
    :class:`~haywire.ui.skin.pin_icons.PinIconResolver`.
    """
    return (pin_icons or DEFAULT_PIN_ICONS).resolve(pin)


#: A ghost pin's fixed box size in px, both axes. Exposed so a caller can
#: derive its own offset from the box the CSS below actually draws, rather
#: than a real pin's (wider) ``pin_gutter``.
GHOST_PIN_SIZE = 12


def render_ghost_pin(
    node_id: str,
    *,
    layout: LayoutDirection,
    is_inlet: bool,
    offset: int,
    order_last: bool = False,
) -> ui.element:
    """Render one root ghost pin into the current flex context.

    A ghost pin is the drop affordance a node always carries, and the endpoint
    an edge falls back to when its port id resolves to nothing — which is how a
    wire stays attached to the card after its port is removed. Its id names no
    entry in ``node.ports``, so the canvas excludes it from pin detection and it
    carries no menu.

    A regular flex item, never absolutely positioned, so
    ``getBoundingClientRect()`` reports the coordinates the edge-drawing layer
    reads. The caller places it where its outward offset resolves against the
    card edge: in a horizontal layout the header row, vertically the matching
    edge strip.

    Args:
        node_id: The node this ghost stands for.
        is_inlet: Whether this is the inlet ghost (``root_in``) or the outlet
            one (``root_out``).
        offset: Pixels to pull the pin outward, resolved against the card's
            padding box — ``card_padding + GHOST_PIN_SIZE // 2 +
            pin_protrusion``, mirroring the arithmetic ``render_pin`` uses but
            with this pin's own (smaller) box, not ``pin_gutter``.
        order_last: Pushes the pin to the far end of a horizontal flex row,
            which is where an outlet ghost belongs beside the node title.
    """
    pin_id = "root_in" if is_inlet else "root_out"
    side = layout.inlet_side if is_inlet else layout.outlet_side
    dir_x, dir_y = layout.inlet_vector if is_inlet else layout.outlet_vector
    order = "order: 999; " if order_last else ""

    return (
        ui.element("div")
        .classes("connection-pin zoom-pan-lod0")
        .style(
            f"{order}width: {GHOST_PIN_SIZE}px; height: {GHOST_PIN_SIZE}px; "
            "border-radius: 50%; flex-shrink: 0; "
            "background: var(--hw-ghost-pin); border: 1px dashed var(--hw-ghost-pin); "
            f"cursor: default; {side}: -{offset}px;"
        )
        .props(
            f'id="{generate_pin_uuid(node_id, pin_id)}" data-node-id="{node_id}" '
            f'data-pin-id="{pin_id}" '
            f'data-pin-ghost data-pin-dir="{"inlet" if is_inlet else "outlet"}" '
            f'data-pin-dir-x="{dir_x}" data-pin-dir-y="{dir_y}" '
            f'data-hw-layout="{layout.value}" data-pin-color="#888888"'
        )
    )
