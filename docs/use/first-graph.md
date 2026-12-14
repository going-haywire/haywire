---
status: current
doc_template: tutorial
scope: A first graph in the studio, step by step — a Begin Play Event starts a Print node that a Text node feeds; run it, read the result in the Log, save it
see-also:
  - install-and-run.md
  - studio-tour.md
  - ../reference/glossary.md
---

# Your first graph

You build a graph that prints a line of your own when it runs. On the way you meet the two
kinds of wire every graph is made of: a **control** wire says *when* a node runs, a **data**
wire carries *what* it works on.

**Before you start:** the studio is open in your browser ([Install and run](install-and-run.md)).

**Let your agent do it.** In an agent session opened in your project folder (set up as
[Install and run](install-and-run.md) says), ask:

> In my Haywire studio, make a new graph: a Begin Play Event starts a Print node, and a Text
> node gives Print its message. Then run it.

Then follow from step 5 to see the result.

## 1. A new graph

1. In the icon bar on the far left, click **Haystack** (a play triangle; every icon names
   itself when you point at it). The Haystack lists your open graphs; it says *No graphs open*.
2. Click **+** below it, then **New Graph**. A graph called *Untitled 1* opens in the middle;
   its row in the Haystack says *not saved*.

## 2. Three nodes

A node appears with its top left corner where the pointer was, so leave room around each.

1. Click an empty spot of the graph, near its top left, and press **Shift+A**. The node
   search opens there, ready to type. Type `begin` and click **Begin Play Event** (Enter
   takes the highlighted result). This node starts the graph's work once, each time the
   graph starts.
2. Point at a free spot to the right of it, press **Shift+A**, type `print` and pick
   **Print**. Print writes its message to the studio's log. Its **String** field holds the
   message, *Hello, World!* for now.
3. Point at a free spot below Begin Play Event, press **Shift+A**, type `text` and pick
   **Text**. A Text node holds a line you type.

The words you type can come in any order. ↑ and ↓ move through the results, Esc closes the
search. Click an empty spot (or press Shift+A) while you drag a wire from a pin, and the
search opens there with `in:EXEC` or `in:IMAGE` already typed: it lists only the nodes the wire fits, those that take its type
through a conversion after the others (an `INT` wire into a `FLOAT` inlet), and the one you
pick is wired to it ([the search tokens](../reference/files/library-index.md#node-search-tokens)). Right-clicking an empty spot opens a menu that lists every node by category instead;
its magnifier icon opens the same search. To move a node, drag it by its title; Cmd+Z
(Ctrl+Z) undoes a step.

## 3. Two wires

The round dots on a node's edges are its **pins**: inlets on the left, outlets on the right.
A wire runs from an outlet to an inlet. Click the first pin, then click the second. A click
near a pin the wire fits connects to it; a click on an empty spot away from every such pin
opens the node search instead. Esc cancels a wire you started; with the search open, the first
Esc closes the search and hands the wire back.

1. Click **Execute** on Begin Play Event, then **Execution Signal** on the left of Print. A
   blue **control** wire joins them: Print runs after Begin Play Event.
2. Click **Value** on Text, then **String** on Print. A yellow **data** wire joins them: Text
   hands its text to Print. Print's own field is gone, since the wire feeds it now.

## 4. Your text

Click the field of the Text node, type `Hello from my first graph` and press Enter. Text sends
its text on Enter.

## 5. Run it

1. At the bottom of the window, click the **Log** tab.
2. In the Haystack, click the round play button at the start of the graph's row
   (*Start execution*). It turns into a stop button while the graph runs.
3. The Log shows `[stdout] Hello from my first graph`: Begin Play Event fired once, the
   control wire told Print to run, and Print read its message from the data wire.

   ![The Log tab while the graph runs: its last line reads "[stdout] Hello from my first graph", after the studio's own start-up lines](../images/scenes/first-graph-run.png)

4. Click the stop button (*Stop execution*). The Log adds a summary of the run.

## 6. Save it

1. Click the save icon on the graph's row. *Save Graph As* opens on the project's `graphs`
   folder, with the volumes listed on the left.
2. Change **File name** from `untitled.haywire` to `hello` and click **Save**. The tab and the
   row now say *hello*.

![The graph editor showing the saved graph "hello": Begin Play Event's Execute pin wired to Print's Execution Signal by a blue control wire, and the Text node, holding "Hello from my first graph", wired to Print's String pin by a yellow data wire](../images/scenes/first-graph.png)

To open it again another day: **+** in the Haystack, **Load Graph…**, click `hello.haywire`
in the `graphs` folder, **Open**, then click its row.

## What you learned

- A graph is nodes joined by wires: control wires decide when a node runs, data wires carry
  its values.
- An event node such as Begin Play Event starts the work.
- The Haystack starts, stops and saves graphs; the Log shows what nodes print.

Next: [A tour of the studio](studio-tour.md), for the rest of the screen, and
[Subscribe and install](subscribe-and-install.md), for nodes from other libraries. How a
graph runs: [Execution](../architecture/execution/execution-arch.md). Writing a node of your
own: [Nodes](../components/nodes/node-canon.md).
