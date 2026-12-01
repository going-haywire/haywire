"""The docstring a component wrote itself, for Component Detail and describe_component."""

from __future__ import annotations

import inspect
from typing import Any


def own_docstring(component: Any) -> str:
    """The component class's own docstring, cleaned; ``""`` when it wrote none.

    Never one inherited through the MRO: ``inspect.getdoc`` would return a base
    class's docstring (for a node, ``BaseNode``'s) as if the component had written
    it. A document component (a macro, a catalog entry) is an instance, whose prose
    is its identity's description, so it has no docstring here either.
    """
    if not isinstance(component, type):
        return ""
    own_doc = component.__dict__.get("__doc__")
    return inspect.cleandoc(own_doc) if own_doc else ""
