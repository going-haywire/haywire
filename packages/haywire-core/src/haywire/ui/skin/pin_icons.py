"""Resolves the glyph a pin draws, across the port, the skin and the default."""

from __future__ import annotations

from typing import ClassVar

from haywire.core.types import CompoundType, DataPort, IType

from ..themes.icons import ICONS


class PinIconResolver:
    """Decides which glyph a pin draws.

    Three tiers, widest last: a glyph declared on the port or its type wins;
    otherwise this resolver's :attr:`ICONS` map answers by role; and any role
    the map omits degrades to its kind, then to ``"fallback"``. A pin
    therefore always gets an icon; only a port without a pin resolves to ``None``.

    A skin reskins every pin in the graph by subclassing and replacing the map.
    Keys are optional: one entry is a complete resolver, because every role
    falls through to it.

    ```python
    class MinimalPinIcons(PinIconResolver):
        ICONS = {"fallback": "circle"}

    class ArrowPinIcons(PinIconResolver):
        ICONS = {"data_in": "chevron_right", "data": "arrow_right", "fallback": "circle"}
    ```

    Roles are ``<kind>_<direction>``, where *kind* is the wire type's
    ``pin_kind`` (``data``, ``control``, ``callback`` for the builtin wire
    types), or ``compound`` for a container on a data wire, and *direction* is
    ``in``, ``out`` or ``swing`` (a swinglet, which draws its own glyph
    and takes the inlet's ``icon_in`` declarations). A pin accepting several links looks for a ``_multi``
    suffix first, so ``data_in_multi`` styles a pooled inlet without touching
    single-link ones.

    A pooled inlet (``POOLED[T]``) draws as a pin of its element ``T``, the type each
    edge delivers: a glyph the port declares wins, then ``T``'s ``icon_in_multi``, then
    the map by ``T``'s kind. So ``POOLED[FLOAT]`` draws ``data_in_multi``,
    ``POOLED[CALLBACK]`` ``callback_in_multi``, and a pooled container,
    ``POOLED[ARRAY[STRING]]``, ``compound_in_multi``. A pooled inlet narrowed with
    ``single_link`` draws ``T``'s single-edge inlet. The port is known as pooled by its
    field, which keeps one value per edge (``DataField.keeps_value_per_source``), and its
    element is the type that field stores (``DataPort.stored_type``).

    Override :meth:`resolve` only to change the tier order itself; override
    :meth:`role_of` to key the map differently.

    Note that a type inherits its parent's icons: ``@type`` copies the parent
    identity wholesale, so a type derived from one that declares an icon keeps
    that glyph even across wire types. Pass ``icon_in=None`` (and
    ``icon_out=None``) on the derived type to drop it, the way ``widget_key``
    is cleared.
    """

    #: Glyph per role. A role absent here falls back to its kind, then to
    #: ``"fallback"``, so a partial map is valid.
    ICONS: ClassVar[dict[str, str]] = {
        "data_in": ICONS.MY_LOCATION,
        "data_in_multi": ICONS.FIBER_SMART_RECORD,
        "data_out": ICONS.CIRCLE,
        "compound_in": ICONS.VIEW_DAY,
        "compound_in_multi": ICONS.WEB_STORIES,
        "compound_out": ICONS.VIEW_DAY,
        "control_in": ICONS.JOIN_LEFT,
        "control_out": ICONS.JOIN_RIGHT,
        "callback_in": ICONS.SWIPE_LEFT_ALT,
        "callback_out": ICONS.SWIPE_RIGHT_ALT,
        "data_swing": ICONS.RADIO_BUTTON_CHECKED,
        "compound_swing": ICONS.RADIO_BUTTON_CHECKED,
        "control_swing": ICONS.JOIN_INNER,
        "callback_swing": ICONS.SWAP_HORIZ,
        "fallback": ICONS.CIRCLE,
    }

    def resolve(self, pin: DataPort) -> str | None:
        """Return the glyph *pin* draws, or ``None`` for a port without a pin.

        The port answers first: ``icon_in``/``icon_out`` and their ``_multi``
        variants carry what the type declared, already resolved through
        ``DataTypeIdentity.__post_init__``, plus any per-port override. A pooled
        inlet's element answers next, then the map.
        """
        if not pin.has_pin():
            return None
        return self._declared(pin) or self._from_map(self._kind_of(pin), pin)

    def role_of(self, pin: DataPort) -> str:
        """Return the :attr:`ICONS` key for *pin*, e.g. ``"data_in_multi"``."""
        return self._role(self._kind_of(pin) or "data", pin)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _pooled_element(pin: DataPort) -> type[IType] | None:
        """The type each edge delivers to *pin* when its field keeps one value per edge, else ``None``."""
        data = pin.data
        if data is None or not data.keeps_value_per_source():
            return None
        return pin.stored_type

    def _kind_of(self, pin: DataPort) -> str | None:
        """The map's *kind* segment for *pin*, or ``None`` for a pin without a wire type."""
        wire = pin.wire_type
        if wire is None:
            return None
        shown = self._pooled_element(pin) or pin.type_cls
        if wire.pin_kind == "data" and shown is not None and issubclass(shown, CompoundType):
            return "compound"
        return wire.pin_kind

    @staticmethod
    def _direction_of(pin: DataPort) -> str:
        """The map's *direction* segment: a swinglet is neither plain in nor out."""
        if pin.is_swinglet():
            return "swing"
        return "in" if pin.is_inlet() else "out"

    def _role(self, kind: str, pin: DataPort) -> str:
        direction = self._direction_of(pin)
        suffix = "_multi" if pin.takes_many_links else ""
        return f"{kind}_{direction}{suffix}"

    def _declared(self, pin: DataPort) -> str | None:
        """The glyph the port or its type declared for this direction, else a pooled inlet's element's."""
        many = pin.takes_many_links
        if not pin.is_inlet():
            return (pin.icon_out_multi if many else pin.icon_out) or None
        own = pin.icon_in_multi if many else pin.icon_in
        if own:
            return own
        identity = getattr(self._pooled_element(pin), "class_identity", None)
        if identity is None:
            return None
        return (identity.icon_in_multi if many else identity.icon_in) or None

    def _from_map(self, kind: str | None, pin: DataPort) -> str:
        """This resolver's glyph for *kind*, narrowest key first."""
        icons = self.ICONS
        direction = self._direction_of(pin)
        keys = []
        if kind is not None:
            if pin.takes_many_links:
                keys.append(f"{kind}_{direction}_multi")
            keys += [f"{kind}_{direction}", kind]
        keys.append("fallback")
        for key in keys:
            icon = icons.get(key)
            if icon:
                return icon
        # A subclass replaced ICONS without a "fallback": the framework floor
        # keeps every pin drawable rather than rendering none.
        return PinIconResolver.ICONS["fallback"]


#: Shared default, used by any skin that does not supply its own.
DEFAULT_PIN_ICONS = PinIconResolver()
