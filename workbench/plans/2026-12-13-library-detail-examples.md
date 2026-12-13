# Library Detail: the Examples tab, for libraries installed and not

| | |
|---|---|
| Status | decided 2026-12-13 (1 a · 2 a · 3 b · 4/5 as below · 6 a · 7 a); implemented on `feat/marketplace-index`; live check owed |
| Issue | [#506](https://github.com/going-haywire/haywire/issues/506), PR [#516](https://github.com/going-haywire/haywire/pull/516) |
| Follow-ups | [#517](https://github.com/going-haywire/haywire/issues/517) a refresh deletes other projects' cached docs |

## Before

The first version of #506 listed a library's remote examples in the Library Detail's header,
each linked to GitHub. The owner's design round replaced it.

## Decided

1. **a** — A library not installed shows two tabs, *Overview* and *Examples*. No *Nodes* tab:
   its OVERVIEW already lists the nodes.
2. **a** — The *Examples* tab appears once the library index is read and lists examples; without
   it the header keeps the link to the example folder. While the index is fetched there is
   neither, so the link does not flash.
3. **b** — A row of a library not installed is inert: its examples cannot run before the
   library is installed.
4. and 5. — Examples download only once the library is installed, from the *Examples* row in the
   header (where it was). An installed library's *Examples* tab lists what its release ships
   (its index) beside what is on this machine (`NodeFactory.library_examples`); a row on this
   machine opens the file menu for an example (Load into Haystack, …), the others are inert
   until downloaded. The file menu for an example leaves out the editors
   (`FileBrowserState.right_clicked_example`), in Component Detail too: the raw graph means
   nothing to a user.
6. **a** — The *Examples* tab is second, after *Overview*.
7. **a** — The shared doc-cache collection is [#517](https://github.com/going-haywire/haywire/issues/517).

Rows look like component rows: label over description, no key line, no buttons.

## Choices made while building

- **One file-menu entry.** With the editors left out, an example's menu holds only *Load into
  Haystack*. It stays a menu: the menu is how haybale-studio and haybale-marketplace reach
  haybale-haystack's action without depending on it, and a later graph action from any library
  joins it.
- **Fetched once per catalog row.** The Library Detail keeps a library's fetched index and
  overview per row (name, version, coordinates), so the redraw after the fetch fetches nothing
  again; a catalog refresh (`LibraryCatalogChanged`) clears it, so a library first seen offline
  is fetched again.
- **The folder link only stands in for a missing tab**, installed or not.
