# Library Detail: the Examples tab, for libraries installed and not

| | |
|---|---|
| Status | decided 2026-12-13 (1 a · 2 a · 3 b · 4/5 as below · 6 a · 7 a), 2026-12-14 (8 a); implemented on `feat/marketplace-index`; live-checked 2026-12-14 (round 2, 8 of 8 pass) |
| Issue | [#506](https://github.com/going-haywire/haywire/issues/506), PR [#516](https://github.com/going-haywire/haywire/pull/516) |
| Follow-ups | [#517](https://github.com/going-haywire/haywire/issues/517) a refresh deletes other projects' cached docs; [#519](https://github.com/going-haywire/haywire/issues/519) the model catalog claims `docs/index.json` on hot reload |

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
   machine opens the graph-file menu (Load into Haystack, …), the others are inert until
   downloaded. That menu has no editors, in Component Detail too: the raw graph means nothing
   to a user (see 8).
6. **a** — The *Examples* tab is second, after *Overview*.
7. **a** — The shared doc-cache collection is [#517](https://github.com/going-haywire/haywire/issues/517).
8. **a** — What can be done with a graph gets a menu of its own, haybale-studio's
   `GraphFileMenu`. The file browser's menu (`FileMenu`) hosts it on top for a `.haywire` file
   (`GraphFileSectionPanel`); the example rows of Component Detail and the Library Detail open
   it on its own (`SessionFileMenuProvider.on_graph_context`). haybale-haystack's *Load into
   Haystack* moves onto it and still registers once.
   - *Rejected:* a flag in the file menu's state for an example, which the file browser's
     editor entries checked to leave themselves out: it made them answer for a caller that is
     not theirs. The file menu as it was, *Open in File Viewer* included: an example is a file,
     but a file-management entry to come (rename, delete) would reach the example rows too. A
     panel on several surfaces: ADR 0029 gives a panel one surface, and its `poll` reads the
     state its surface sets, so two surfaces would mean one surface hosted twice, which the
     model already has (`hosts=`, as `EdgeStyle`).
   - The dependency chain holds: haybale-studio owns both menus and knows no haystack;
     haybale-haystack and haybale-marketplace depend on haybale-studio.

Rows look like component rows: label, then the file, then the description (wrapped); no key
line, no buttons.

## Choices made while building

- **A menu with one entry.** An example's menu holds only *Load into Haystack* today. It stays
  a menu: the menu is how haybale-studio and haybale-marketplace reach haybale-haystack's action
  without depending on it, and a later graph action from any library joins it.
- **Fetched once per catalog row.** The Library Detail keeps a library's fetched index and
  overview per row (name, version, coordinates), so the redraw after the fetch fetches nothing
  again; a catalog refresh (`LibraryCatalogChanged`) clears it, so a library first seen offline
  is fetched again.
- **The folder link only stands in for a missing tab**, installed or not.
