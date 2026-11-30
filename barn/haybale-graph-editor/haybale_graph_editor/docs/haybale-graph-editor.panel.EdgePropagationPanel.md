# Propagation

Switch the edge between eager and lazy propagation, or show the mode it is fixed to.

Switch the active edge between eager and lazy propagation, or show the mode it is fixed to.

Writes `EdgeWrapper.propagation` directly, like `EdgeStatsPanel` and
`EdgePathPanel` read it — `EdgeInspector` declares no `provides`, so its
panels have no action host to route the write through.

The switch writes only while the session may edit the graph on screen, lock
included; a refused switch shows the edge's mode again.

## Reference

- Key: `haybale-graph-editor:panel:EdgePropagationPanel` · kind: panel · class: `EdgePropagationPanel`
- surface: `edge`
- order: `10`
