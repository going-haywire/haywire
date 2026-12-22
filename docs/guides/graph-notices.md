---
status: current
doc_template: guide
scope: Read when a library should tell the user something about an open graph — posting and retracting a graph notice, and what the Haystack row shows
see-also:
  - ../adr/0069-graph-notices-are-a-library-extensible-store.md
  - model-catalogs.md
  - ../reference/glossary.md
---

# Graph notices

## 1. What the user sees

A **graph notice** is a message a library posts about one open graph. In the **Haystack** editor, a row whose graph has notices shows one notice icon beside play, in the warning colour and without a count. When every notice on the row brings the same icon, the row shows that one (the models needs-list brings the models icon); otherwise it shows the generic notice icon. Hovering it lists the notices' texts; clicking it opens a popup that lists every notice. A notice with an action shows its button, such as **Show in Models**, but only to a session that meets the notice's `requires` tier. A notice marked `dismissable` has a dismiss button; dismissal hides it in that editor only.

Notices never disable play. Two producers exist today: the models **needs-list** (models the graph refers to that this machine does not have) and the load-time library compatibility findings (a library version differing from the one the graph was saved with).

## 2. Posting a notice

A notice is a frozen dataclass of haybale-graph-editor:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/notices.py:graph_notice"
```

The graph editor's app-wide state holds them, per open graph:

```python
--8<-- "barn/haybale-graph-editor/haybale_graph_editor/states/graph_app_state.py:post_and_retract_notice"
```

from: `GraphAppState` — registry_key: `haybale-graph-editor:state:GraphAppState`

- **Key the notice with your library id** (`haybale-models:needs`). Posting under a key
  that exists replaces that notice, so a producer posts again on every change without
  checking first, and retracts when the reason is gone.
- **Re-walk the graphs when one opens or closes.** The same state takes a listener for
  that (`add_graphs_listener`).
- **Notices are runtime state.** They are not saved with the graph and go when it closes.
  Every Haystack editor, in every session, redraws its rows when one changes.

Why the store lives in the graph editor's state and not in the Haystack:
[ADR 0069](../adr/0069-graph-notices-are-a-library-extensible-store.md).
