---
serve: product
status: current
doc_template: canonical-example
scope: Read when working on haybale-marketplace, the optional library manager — its editors and states, and the optionality contract that lets the studio run without it
see-also:
  - haybale-marketplace-arch.md
  - ../haybale-canon.md
  - ../../architecture/library-system/library-system-arch.md
  - ../../adr/0001-haybale-marketplace-carveout.md
  - ../../reference/glossary.md
---

# Library Marketplace — Canonical Example

**haybale-marketplace** is the library that gives the studio its library manager: the
browser where a user finds, installs, enables, disables, inspects and uninstalls
libraries, and the Farmhand tools that do the same for an agent. It is optional: the
studio runs without it, and a build can leave it out or replace it
([ADR 0001](../../adr/0001-haybale-marketplace-carveout.md)); [`haywire init`](../../reference/cli/init.md) installs it,
so a new project has it. It is the *Library Manager*, meaning 4 of *library* in the
[glossary](../../reference/glossary.md#library-five-distinct-meanings). How its editors,
refreshes and installs work: [marketplace architecture](haybale-marketplace-arch.md).

## The contract

The marketplace is a library like any other, so what it writes follows the
[haybale canon](../haybale-canon.md) and the component canons. What it adds is one
contract with the rest of the studio:

| Who | Holds |
|---|---|
| `haybale-marketplace` | the library browser and a library's overview (editors), its states, its Farmhand tools; it depends on `haybale-studio` |
| every other package | no import of `haybale_marketplace`, and no dependency on it |
| core's library registry | which libraries are enabled, saved with the project; the marketplace calls it and keeps no copy |
| core's marketstall runtime | reading, refreshing and resolving the marketplace and marketstall files; the marketplace calls it, mostly through one of its app states |

## Example

```python
--8<-- "barn/haybale-marketplace/haybale_marketplace/__init__.py:marketplace_library"
```

from: `Library` — registry_key: `haybale-marketplace:library:Library`

It registers states, settings, Farmhand tools, editors and panels like any library, with
hot reload on. `tests/marketplace/test_optional_marketplace.py` checks that it fills the
state, editor and Farmhand registries, that it depends on `haybale-studio`, and that no
other package imports it or depends on it.

## Rules

- **Keep the dependency one way.** Nothing outside `haybale-marketplace` imports it or
  lists it as a dependency, and the studio has no branch for its absence: its editors
  register into slots like any editor, so without it the browser's icon is simply not
  there. `haybale-share` publishes without it, through core's library registry.
- **Persist nothing about which libraries are enabled.** Enabling and disabling call core's
  library registry, which saves the choice with the project.
- **Keep the installer a plain class.** `LibraryManager` needs the library registry and
  the project folder when it is built, which an app state's bare constructor cannot pass;
  the app state `LibraryManagerState` builds it in `on_enable()` and holds it. Another
  editor reaches it as `ctx.app_data[LibraryManagerState].manager`, and its `install` and
  `uninstall` are coroutines.
- **Publishing is not here.** Making a feed is `haybale-share`'s Share editor and
  [`haywire share`](../../reference/cli/share.md) ([sharing libraries](../../guides/sharing-libraries.md)); the marketplace
  only reads feeds.
- **Examples download from the Library Detail.** Its *Examples* row, in the header of an
  installed library, downloads the library's examples into the project's Examples volume, or
  updates an older download, through `example_download` in `haywire.api.workbench`; the rules
  (stamp, versions, all or nothing) are core's:
  [getting a library's examples](../../reference/files/library-index.md#getting-a-librarys-examples).
  A library not installed has no such row: its examples would place nodes nobody can run.
- **The *Examples* tab lists a library's examples**, by label and description, second after
  *Overview*, when there are any. For an installed library they are what its release ships (its
  library index) and what is on this machine (`NodeFactory.library_examples`); a click on one on
  this machine opens haybale-studio's graph-file menu (Load into Haystack, …, never an editor:
  the raw graph means nothing to a user), and the others are inert until downloaded. A library not
  installed shows *Overview* and *Examples* (and *Notes*, below): its examples come from its
  [library index](../../reference/files/library-index.md) in its repository at the catalog row's
  ref (`fetch_row_index` in `haywire.core.marketstall.row_index`, through the `fetch_doc` cache)
  and are inert. Without a tab the header links the example folder instead.
- **The *Notes* tab shows the author's notes page**, after *Examples*, when the library's row
  declares [`notes`](../../reference/files/haybale-toml.md#notes): a page beside the generated
  `OVERVIEW.md`, never in its place. For an installed library it is read from the module folder,
  and the tab opens it in the CodeEditor, a page not written yet included. For one not installed
  it is read like the overview, from the row's module directory at the row's release
  (`MarketplaceState.fetch_notes`, through the `fetch_doc` cache). The header has no notes link.
  `haybale-marketplace_get_library_docs` with `page=notes` gives an agent the same page.
- **Agents find nodes before installing.** `haybale-marketplace_find_nodes` takes node search's
  query (`in:IMAGE out:MASK face`, `lib:audio`;
  [node search tokens](../../reference/files/library-index.md#node-search-tokens)) over the
  installed libraries and the available ones, whose indexes it fetches the same way. Each node
  comes with its library, whether that library is installed, its ports and the examples of its
  library that place it. A node of an available library is known by its registry key only, so
  words match the key's name.
