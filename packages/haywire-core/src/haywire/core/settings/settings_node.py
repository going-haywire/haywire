# haywire/core/settings/settings_node.py
"""NodeSettings — base class for node-local settings.

Subclass inside a @node class body and declare fields with ``setting()``:

    @node(node_type=NodeType.DATA)
    class FilterNode(BaseNode):
        class Settings(NodeSettings):
            strength = setting[FLOAT](0.5, min=0.0, max=1.0, label='Strength')
            mode     = setting[CHOICES]('fast', widget_config={'options': ['fast', 'precise']})

NodeSettings are:
- Purely local — values never enter the registry
- Instantiated once per node instance by the @node framework
- Registry-injected at instantiation, so mirror fields resolve
- Never auto-registered; field keys are assigned by _wire_settings_schemas()

Nodes access their settings via self.<inner_class_name>:
    self.settings.strength = 0.8
    self.settings._reset('strength')
"""

from __future__ import annotations

from typing import dataclass_transform

from .descriptor import graph, setting, shadow, watch
from .settings import Settings


@dataclass_transform(field_specifiers=(setting, shadow, watch, graph))
class NodeSettings(Settings):
    """Base class of a node's settings bag: values each node holds, saved with the graph.

    Declare one as an inner class of a ``@node`` class, or attach a shared one with
    ``bag()``; the attribute name is the accessor (``self.filter``), and a field is
    keyed ``'<accessor>.<field>'``. ``@node`` collects bags along the node's MRO, so
    a bag on a shared base reaches every node derived from it, and a bag shared
    under several accessor names gets its own keyed fields under each.

    The graph saves only the fields set locally. Each field shows in the node's
    settings panel and can be promoted to a port (``promote_setting``).
    ``NodeSettings`` bags are never registered with ``SettingsRegistry``.

    Example::

        @node(label="Blur")
        class BlurNode(BaseNode):
            class filter(NodeSettings):
                radius = setting[FLOAT](2.0, min=0.0, max=50.0, label="Radius")

            def worker(self, context, image):
                self.out("image", blur(image, self.filter.radius))
    """

    pass
