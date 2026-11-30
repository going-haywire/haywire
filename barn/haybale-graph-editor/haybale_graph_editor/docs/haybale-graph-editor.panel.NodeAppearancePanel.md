# Appearance

The selected node's appearance props, or a form applying to every selected node.

The appearance slice of the selected node's props, or a form applying to every selected node.

The ``hw-panel`` wrapper is load-bearing. A dropdown is a ``QMenu`` and
portals to ``<body>``, outside the toolbar popup's own ``hw-panel``, so
without it every ``.hw-panel``-scoped field rule in the shell CSS misses
these rows — the same portal trap that gave menus three different colours.

## Reference

- Key: `haybale-graph-editor:panel:NodeAppearancePanel` · kind: panel · class: `NodeAppearancePanel`
- surface: `node-appearance`
- order: `10`
