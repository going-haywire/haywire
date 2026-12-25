"""WidgetModel — the structural contract a widget binds to.

A ``DataPort`` satisfies it natively; the properties panel supplies a
``SettingWidgetModel`` adapter so the same widgets render settings. Defined here
(alongside ``DataField``/``DataPort``) so both the widget base and the binding
layer can reference it without an import cycle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from .fields import DataField

if TYPE_CHECKING:
    from haywire.core.node.node_wrapper import NodeWrapper


@runtime_checkable
class WidgetModel(Protocol):
    """Minimal model surface a ``BaseWidget``/``PropertyBinding`` requires."""

    id: str
    widget_config: dict[str, Any]

    @property
    def data(self) -> DataField: ...

    @property
    def node(self) -> NodeWrapper | None:
        """The ``NodeWrapper`` of the node the model's port is on, or ``None`` for no port on a node.

        See ``DataPort.node``.
        """
        ...

    def get_value(self) -> Any: ...

    def set_value(self, value: Any) -> bool | None:
        """Write a value the widget produced.

        Returns ``False`` if the model refused the write; the widget then shows
        ``get_value()`` again. ``True`` or ``None`` means the write was accepted.
        """
        ...
