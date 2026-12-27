---
serve: product
status: current
doc_template: canonical-example
scope: Read when adding a theme to a library — BaseTheme subclasses with @theme, registration, hot reload
see-also:
  - ../skins/skin-canon.md
  - ../../reference/design-guide.md
  - ../../haybale/haybale-canon.md
  - ../../reference/glossary.md
---

# Theme — Canonical Example

A **theme** gives the studio's CSS tokens (`--hw-*`) their values: colours, borders,
lengths. A **workbench theme** styles the whole studio; a **node theme** styles node
cards and is chosen for the studio, for one graph or for one node. You write one to give
your library a look of its own. You don't write one to change how a card is laid out or
drawn, which is a [skin](../skins/skin-canon.md). No Python code reads a theme: skins and
widgets name tokens in CSS (`var(--hw-node-bg)`), and the cascade does the rest
([ADR 0030](../../adr/0030-node-theme-cascade.md), [ADR 0031](../../adr/0031-theme-full-vocabulary-and-collapse.md)).

## The contract

| You write | What it is | Contract |
|---|---|---|
| the decorator | registers the theme as a workbench or a node theme | [`@theme`](../../reference/api/theme.md) |
| the class | one value per token, as plain string attributes | [`BaseTheme`](../../reference/api/BaseTheme.md) |

The tokens and what each is for are in the [design guide](../../reference/design-guide.md),
section 2. A library registers its themes by adding the folder that holds them to the
theme registry ([haybale canon](../../haybale/haybale-canon.md)); a changed theme file
reloads like any other component, and an open page shows the new values at once wherever the
theme is in use: as its workbench theme or the studio's node theme, as an open graph's node
theme, or as one node's.

## Examples

### A workbench theme

```python
--8<-- "barn/haybale-testing/haybale_testing/themes/workbench.py:dark_theme"
```

from: `TestDarkTheme` — registry_key: `haybale-testing:theme:TestDarkTheme`

### A node theme

```python
--8<-- "barn/haybale-testing/haybale_testing/themes/node.py:node_theme"
```

from: `TestNodeTheme` — registry_key: `haybale-testing:theme:TestNodeTheme`

`hidden=True` keeps the testing library's themes out of the theme picker.
`tests/ui/themes/test_theme_tokens.py` checks the tokens a theme emits, and
`tests/ui/themes/test_theme_registry.py` its registry key and the picker's choices.

## Rules

- **A subclass of a theme inherits its tokens.** It emits every token its parent themes
  set, and the ones it sets itself override them: derive a variant from a theme and set
  only what differs.
- **A workbench theme sets every token.** One it leaves out shows, after a switch, the
  value of the theme the page was loaded with, and has none at startup. A node theme sets
  only what it changes: whichever of the two is picked last, the studio's node theme stays
  over the workbench theme.
- **A pick reaches every open page.** The workbench theme and the studio's node theme are
  settings of the whole studio, so a pick in one window, or by an agent's tool, switches every
  open window at once, without a page load.
- **A misspelt token is silent.** A name that is not a token emits nothing and raises
  nothing; check each name against the design guide.
- **Lengths carry their unit.** Write `"3px"`, never `3`: the value is pasted into CSS
  as text, and `border: 3 solid` is invalid CSS that fails without a message.
- **Selection, active and shadow ignore a single node's theme.** `node_selected`,
  `node_active` and `node_shadow` style an element above the one a node's own theme
  writes to, so a theme chosen for one node cannot change them; set them in the graph's
  or the studio's theme.
- **`node_backdrop_blur` costs framerate.** It blurs what lies behind every card, each
  frame: panning a 200-node graph ran at about half the framerate with `blur(10px)`. It shows
  only through a translucent `node_bg`; leave it `none` otherwise.

Drawing a node card with these tokens: [skins](../skins/skin-canon.md).
