# Subgraph Input

Defines the inlets of the Graph-node that owns this Subgraph.

Carries only **outlets** — the values arriving from the parent graph.

Named for the side it represents on the Graph-node card, not for its own
ports: it is the card's *input* side, so inside the Subgraph it hands those
values out. Each outlet here becomes one inlet on the Graph-node.

Ships carrying only its growing slot. The collapse action stamps the
interface around it, and connecting an interior inlet to the slot grows one
more — so a Subgraph can gain an input at any time.

## Outlets

- **add** · `ADD` — Grows a new port from whatever connects to it

## Reference

- Key: `haywire-core:node:SubgraphInputNode` · kind: node · class: `SubgraphInputNode`
- Ports: `slot_0` (`haywire-core:type:ADD`)
