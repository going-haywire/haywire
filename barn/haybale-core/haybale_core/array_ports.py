"""Ports that take their type from the array wired into a node."""

from __future__ import annotations

from typing import Any

__all__ = ["array_element_type", "array_of", "array_slot"]


def array_element_type(edge_wrapper: Any) -> Any | None:
    """Return ``T`` when the edge comes from an ``ARRAY[T]`` outlet, else ``None``."""
    from haybale_core.types import ARRAY

    outlet = getattr(edge_wrapper, "_outlet_port", None)
    incoming = getattr(outlet, "stored_type", None)
    if isinstance(incoming, type) and issubclass(incoming, ARRAY):
        return getattr(incoming, "element_type_cls", None)
    return None


def array_of(element: Any) -> Any:
    """Return ``ARRAY[element]``."""
    from haybale_core.types import ARRAY

    return ARRAY[element]


def array_slot() -> Any:
    """Return ``ADD[ARRAY]``: a slot that takes any array, before its items are known.

    Its wire is the wired array's, and node search finds it for any array type
    (``in:ARRAY[FILE_PATH]``).
    """
    from haybale_core.types import ARRAY
    from haywire.api import ADD

    return ADD[ARRAY]
