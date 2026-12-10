---
status: current
doc_template: tour
scope: A tour of the studio for a person — its five slots and the editors in each, the top bar, and what holds across them
see-also:
  - first-graph.md
  - ../reference/glossary.md
  - ../architecture/studio/studio-arch.md
---

# A tour of the studio

The [studio](../reference/glossary.md#ui-workspace-system) is Haywire in your browser: one
per project folder, started as [Install and run](install-and-run.md) says. It shows your
graphs, runs them, and holds the tools around them.

**Let your agent do it.** An agent session opened in your project folder works in the same
studio, through the tools it lists. Ask it what is on the screen, or to do any step of these
pages for you.

## The five slots

The window has five **slots**. Each slot shows one **editor** at a time, and its bar of icons
or tabs switches between them. Pointing at an icon shows the editor's name.

![The whole studio window with a graph open and four numbered marks: 1 on the Haystack listing the graph "hello" on the left, 2 on the graph's canvas in the middle, 3 on Properties on the right, 4 on the Errors and Log tabs below the canvas; an icon bar runs down each outer edge](../images/scenes/studio-tour.png)

1. **Haystack**, in the ACTION slot: the open graphs, here `hello`.
2. **The canvas** of the graph editor, in the EDIT slot: the graph's nodes and wires.
3. **Properties**, in the CONTEXT slot: the settings of what you selected.
4. **Errors** and **Log**, in the INFO slot: what went wrong, and what nodes print.

The table says what each slot holds.

| Slot | Where | Editors | What they are for |
|---|---|---|---|
| ACTION | left, with the icon bar on the far left | **Files**, **Haystack**, **Marketplace**, **Volumes** | **Files** browses the project folder. **Haystack** lists the open graphs; it makes, loads, saves, starts and stops them. **Marketplace** lists your libraries and the ones you can install ([Subscribe and install](subscribe-and-install.md)). **Volumes** shows where on this computer each named folder that graphs read and write lies. |
| EDIT | the middle | a tab per open graph (**Graph Editor**), and **Code Editor**, **File Viewer** and **Library Detail** when you open one | The graph editor is where you place nodes and draw wires ([Your first graph](first-graph.md)); its header switches between **Patch** and **Stage**, locks the graph, and holds undo and redo. Files open in the code editor or file viewer, a library from the Marketplace in Library Detail. |
| INFO | the bottom | **Errors**, **Log** | **Errors** lists what went wrong since the studio started; click one for its details. **Log** shows what nodes print and what the studio reports. |
| CONTEXT | right, with its icon bar on the far right | **Properties**, **Component Detail**, **Shortcuts**, **History**, **Component Source** | **Properties** holds the settings of what you selected, in tabs down its left edge: Application, Barns (each library's settings), Execution, Canvas & Nodes, Debug, then Graph, Node, Ports, Settings and Edge, which stay grey until a graph is open or a node or edge is selected. **Component Detail** and **Component Source** show the documentation and code of the selected component. **Shortcuts** lists every editor's keys. **History** is the undo history of the open graph. |
| ASIDE | between EDIT and CONTEXT, closed at first | **Questionnaire** | Checks an agent posts for you to try and answer. The aside toggle in the top bar opens and closes it. |

Installing a library can add editors: the Share library adds **Share** to the ACTION bar,
for instance.

## The top bar

From the left: **Save workspace layout** (keeps which editor sits where), **Check for Haywire
updates**, then on the right the Questionnaire's icon, the aside toggle and **Account**. The
bar along the bottom names your session.

## What holds everywhere

- **Several at once.** Each browser tab is a session of its own, and people and agents can
  work in one studio together: a change to a graph shows in every tab at once.
- **Undo** works per graph: Cmd+Z (Ctrl+Z), or the arrows in the graph editor's header.
- **Each graph runs on its own.** Its row in the Haystack starts it with the play button,
  stops it with the stop button, and shows which of the two it is doing.
- **Libraries bring the parts.** Nodes, editors and panels come from libraries; the
  Marketplace adds and removes them without a restart.

Next: [Subscribe and install](subscribe-and-install.md). The words used here, and many more:
the [glossary](../reference/glossary.md). Writing an editor or a panel of your own:
[Editors](../components/editors/editor-canon.md), [Panels](../components/panels/panel-canon.md).
