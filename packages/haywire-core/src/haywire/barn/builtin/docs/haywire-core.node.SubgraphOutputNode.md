# Subgraph Output

Defines the outlets of the Graph-node that owns this Subgraph.

Carries only **inlets** — the values leaving for the parent graph.

Named for the side it represents on the Graph-node card, not for its own
ports: it is the card's *output* side, so inside the Subgraph it collects
those values in. Each inlet here becomes one outlet on the Graph-node.

Ships carrying only its growing slot. The collapse action stamps the
interface around it, and connecting an interior outlet to the slot grows one
more — so a Subgraph can gain an output at any time.

## Inlets

- **add** · `ADD` — Grows a new port from whatever connects to it

## Reference

- Key: `haywire-core:node:SubgraphOutputNode` · kind: node · class: `SubgraphOutputNode`
- Ports: `slot_0` (`haywire-core:type:ADD`)
