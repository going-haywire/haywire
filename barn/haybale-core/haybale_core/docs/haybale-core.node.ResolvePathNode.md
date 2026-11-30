# Resolve Path

Gives the absolute location of a path on this machine, as text

Gives the absolute location of a path on this machine, as text.

Use it to hand a path to something outside the graph, or to see where a file
is. The result differs between machines, so keep paths as paths inside the
graph. A path wired straight to a text inlet arrives as `volume name:path`
instead, the same on every machine.

The file or folder need not exist. A path whose volume is not defined here,
or that leads outside its volume, is reported as an error.

## Inlets

- **Path** · `PATH` — Path to resolve

## Outlets

- **Resolved** · `STRING` — Absolute location of the path on this machine

## Reference

- Key: `haybale-core:node:ResolvePathNode` · kind: node · class: `ResolvePathNode`
- Ports: `path` (`haywire-core:type:PATH`), `resolved` (`haywire-core:type:STRING`)
