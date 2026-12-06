---
status: current
doc_template: system-reference
scope: Haywire as one system — the framework, the libraries that supply every component, the graph, the runtime and the studio, how they meet, the rules that hold across all of them, and which concept page covers each part
see-also:
  - ../graph/graph-arch.md
  - ../execution/execution-arch.md
  - ../library-system/library-system-arch.md
  - ../studio/studio-arch.md
  - ../../reference/glossary.md
---

# Overview — Architecture

Haywire is a visual programming system: a user wires nodes into a **graph** in the
**studio**, and the graph runs live while they edit it. It follows a dual-flow model:
control edges decide what runs next, data edges carry values. The framework itself ships
almost no content: nodes, datatypes, adapters, widgets, editors, panels, states, settings,
themes, skins and Farmhand tools all come from **libraries** (haybales), core's own
included, through one registration path. This page is the map; each part has its own
concept page.

```mermaid
flowchart LR
    L[Libraries] -->|components| R[Registries]
    R --> G[Graph]
    S[Studio: editors, panels, canvas] -->|edits| G
    A[Agents through Farmhand] -->|tools| S
    G -->|assembly| F[Flows]
    F --> VM[VM and execution groups]
    VM -->|values, errors| S
```

## Parts

| Part | Responsibility | Page |
|---|---|---|
| Library system | Finds installed libraries, enables them, routes their components into the registries, and reloads them when their files change. | [Library system](../library-system/library-system-arch.md), [hot reload](../hot-reload/hot-reload-arch.md) |
| Graph | The document a user edits: nodes, edges, Subgraphs, Variables; validated in batches as it changes. | [Graph](../graph/graph-arch.md) |
| Execution | Assembles a graph into flows and runs them on execution groups' runner threads. | [Execution](../execution/execution-arch.md) |
| Settings | Values with a default in code that a user, a project, a graph or a node can override. | [Settings](../settings/settings-arch.md) |
| Session and state | A library's runtime data, app-wide or per browser session. | [Session and state](../session-and-state/session-and-state-arch.md) |
| Errors | Every failure on a main pathway lands in the error ledger; expected rejections go back to the caller. | [Errors](../errors/errors-arch.md) |
| Studio | The NiceGUI app: its shell, slots, editors and panels, the canvas, sessions and signals. | [Studio](../studio/studio-arch.md) |
| Volumes | Named per-machine roots that graphs reference instead of absolute paths. | [Volumes](../volumes/volumes-arch.md) |
| Sharing | Publishing libraries, and the marketplace that installs them. | [Share pipeline](../sharing/share-pipeline-arch.md), [marketplace](../../haybale/marketplace/haybale-marketplace-arch.md) |
| Farmhand | Agents use the studio through tools libraries contribute, and read these docs through the Farmhand bridge. | [Farmhand canon](../../components/farmhands/farmhand-canon.md) |

The code splits the same way: `haywire-core` holds the framework and the author API,
`haywire-studio` the app, and the libraries live in `barn/` and in their own repositories.

## Invariants

- A component is known by its registry key, `<library>:<kind>:<name>`, never by a Python
  path; a graph file stores keys ([glossary](../../reference/glossary.md)).
- A library reaches the framework only through the author API,
  [`haywire.api`](../../reference/api/index.md)
  ([ADR 0084](../../adr/0084-a-library-imports-the-framework-through-the-author-api.md)).
- Every user edit takes one route and is undoable, whether a person or an agent makes it
  ([ADR 0055](../../adr/0055-every-user-edit-takes-the-edit-route.md)).
- A graph runs app-wide: every session sees the same run.
- Code changes take effect live: a changed file reloads its component, and the graphs that
  use it rebuild the affected nodes.
- A broken component never loses the user's work: its node becomes a stand-in that keeps
  its data ([ADR 0058](../../adr/0058-a-broken-node-keeps-its-data.md)).
- The docs say what the code can't: contracts live in docstrings and are generated into the
  [API reference](../../reference/api/index.md)
  ([ADR 0098](../../adr/0098-docs-say-what-the-code-cant.md)).
