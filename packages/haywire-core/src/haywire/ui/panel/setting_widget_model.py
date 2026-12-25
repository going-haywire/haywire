"""SettingWidgetModel — adapts a settings field to the ``WidgetModel`` surface.

Lets the framework's port-bound ``BaseWidget`` subclasses render a *setting*.
The adapter ALWAYS binds the field's shared ``DataField`` cell: the bag's
instance cell (``bag._cell_for(descriptor)``) or, for a persistent setting
rendered from the registry, the registry-owned cell
(``registry.cell_for(key)``) — so any write into that cell (descriptor set,
registry write-through, edge drive) shows live via ``on_changed``. Writes are
NOT applied raw to the cell: the model forwards them verbatim to an injected
``on_edit`` callback, which implements whatever write policy applies
(instance: validate → setattr; registry: set_global → debounced save) — see
``render_utils._bag_on_edit`` / ``_registry_on_edit``. The model
itself carries no policy at all; it is a thin adapter.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from haywire.core.access import LevelMode
from haywire.core.types.fields import DataField

if TYPE_CHECKING:
    from haywire.core.node.node_wrapper import NodeWrapper


class SettingWidgetModel:
    """A ``WidgetModel`` backed by a settings field.

    Satisfies the ``WidgetModel`` protocol (``id``, ``widget_config``, ``data``, ``node``,
    ``get_value``, ``set_value``) so a ``BaseWidget`` binds to it exactly as it
    would to a ``DataPort``.
    """

    def __init__(
        self,
        field_id: str,
        widget_config: dict[str, Any],
        cell: DataField,
        on_edit: Callable[[Any], bool | None],
        requires: LevelMode | None = None,
        node: NodeWrapper | None = None,
        settings: Any = None,
    ) -> None:
        """Initialize the model.

        Args:
            on_edit: Called with each raw value the widget produces. Returns ``False`` to
                refuse the write; any other result counts as accepted.
            requires: The level mode a write needs, which the widget's element is stamped
                with (``stamp_requires``); ``None`` when no route takes the writes.
            node: The ``NodeWrapper`` of the node the port this model stands for is
                on (``DataPort.node``); ``None`` for a settings field.
            settings: The ``Settings`` bag that owns the field, so a widget can read the
                field's siblings (``MenuWidget`` hands it to a one-argument ``options``
                callable); ``None`` when the model stands for no bag field.
        """
        self.id = field_id
        self._node = node
        self.settings = settings
        self.requires = requires
        self.widget_config = widget_config or {}
        # ALWAYS the shared cell — the bag's instance cell or the registry-owned
        # cell. Any write into it shows live via on_changed; there is no
        # throwaway-field fallback.
        self._cell: DataField = cell
        self._on_edit = on_edit

    @property
    def data(self) -> DataField:
        return self._cell

    @property
    def node(self) -> NodeWrapper | None:
        """The ``NodeWrapper`` of the node the model's port is on, or ``None`` for a settings field.

        See ``DataPort.node``.
        """
        return self._node

    def get_value(self) -> Any:
        return self._cell.get_value()

    def set_value(self, value: Any) -> bool:
        """Hand *value* to ``on_edit``; return ``False`` only if ``on_edit`` returned ``False``."""
        # Widget → model. Forward the raw value verbatim to the injected
        # on_edit policy (descriptor setattr / registry set_global). The
        # model never writes the cell itself: the write lands in the SHARED
        # cell only if on_edit's policy accepts it (validate passes), and
        # doing it here too would flip the value while leaving the field
        # "unset", and the next registry sync would clobber the edit.
        return self._on_edit(value) is not False
