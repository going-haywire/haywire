# CSS-var theming: four ways to fail silently

The rules: [ADR 0030](../docs/adr/0030-node-theme-cascade.md) (the cascade, and the rules
for consumers and skins) and [ADR 0031](../docs/adr/0031-theme-full-vocabulary-and-collapse.md)
(the full token vocabulary); the token map in the
[theme canon](../docs/components/themes/theme-canon.md).

Every failure of the cascade is quiet: no exception, no log, no CSS parse error. Before
debugging a node that renders wrong:

1. **The card loses its colour.** A token holding a gradient is an `<image>`, so
   `background-color: var(--hw-node-bg)` is invalid at computed-value time and vanishes,
   with no fallback. Every consumer of a colour token uses the `background` shorthand.
2. **A theme change has no visible effect.** `to_css_vars()` walks `_CSS_TOKEN_MAP`, not the
   class's fields, so a field missing from the map (a new token, a typo like
   `node_backgruond`) emits nothing. Check the map first.
3. **A node-tier `node_selected`, `node_active` or `node_shadow` does nothing.** Custom
   properties inherit downward only, and `canvas.vue`'s rules for them sit on
   `[data-node-id]`, above `.ui-node-slot` where the node tier writes. The graph and global
   tiers reach them; every other token works at the node tier.
4. **Nothing can restyle a skin.** A skin that defines a var on its own card shadows every
   tier above it. Its own look goes in as a fallback: `background: var(--hw-node-bg, <its
   gradient>)` (`example_skin.py`).
