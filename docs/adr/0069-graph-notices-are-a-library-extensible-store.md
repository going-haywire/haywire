---
name: graph-notices-are-a-library-extensible-store
description: GraphAppState holds notices that any library posts about an open graph; the haystack row shows them as a warning-coloured icon and a popup with each notice's action
status: accepted
see-also: ADR-0067
---

# Graph notices are a library-extensible store on GraphAppState

**Context.**

- A library knows things about an open graph that the user should see before pressing play: models missing, a library version differing from the one the graph was saved with.
- The graph manager (haystack) must not know about each library, and haystack is baseline while haybale-models is not.
- Per-card warnings do not cover facts that belong to the whole graph.

**Decision.**

- **D1** `GraphAppState` keeps a notice store per open graph: `post_notice(binding_id, notice)` and `retract_notice(binding_id, key)`. A `GraphNotice` has a key namespaced by its producer, a text, and an optional action with a label and an access tier.
- **D2** Posting under an existing key replaces the notice.
- **D3** `GraphAppState` also offers a zero-argument listener fired when graphs open or close, so a producer can re-walk them.
- **D4** A payload-free cross-session signal, `GraphNoticesChanged`, tells editors to re-read the store.
- **D5** The haystack row shows an icon with the count beside play; its popup lists each notice and its action. The action shows only to sessions that meet `requires`.
  - **Amended 2026-11-01** (`6c69a604a`; recorded 2026-12-22, [#572](https://github.com/going-haywire/haywire/issues/572)): the count was dropped in the owner's live check of the models library (the commit's "live-check UX"). The icon now says what the notices are about instead of how many there are: a notice may carry its own icon (the needs-list's is the models icon), the row shows it in the warning colour, and its tooltip and popup list the texts. The commit records no other reason.
- **D6** Play is never disabled by a notice. A dismissable notice is dismissed per editor; the store keeps it.
- **D7** Two producers exist: the models needs-list, and the load-time library compatibility findings.

**Considered.**

- *Haystack depends on haybale-models.* It would make haybale-models baseline.
- *Per-card warnings only.* No place for a fact about the graph as a whole.
- *A notice strip inside the editor.* Takes canvas space and is absent in the haystack's list of graphs.

**Consequences.**

- Any library can tell the user about a graph without the graph manager knowing it.
- Notices are runtime state: they are not saved with the graph and are recomputed when it opens.
