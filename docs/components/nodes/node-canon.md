---
serve: product
status: draft
doc_template: canonical-example
scope: Authoring node classes — BaseNode, @node decorator, lifecycle hooks, worker function, dynamic reconfiguration
see-also:
  - ../../guides/ports.md
  - ../datatypes/datatype-canon.md
  - ../settings/setting-canon.md
  - ../../guides/node-roles.md
  - ../../architecture/execution/virtual-machine/virtual-machine-arch.md
  - ../../reference/glossary.md
  - ../../reference/component-naming.md
---

# Node — Canonical Example

**Where you are.** This is the first chapter of *Make a node*. It assumes only
what you know from using the studio: cards on a canvas, the pins on them, the
edges you draw between pins.

**New terms in this chapter:** node class, [`@node`](../../reference/api/node.md), `init()`, `worker()`,
DATA and CONTROL nodes, lifecycle hooks, `rejig()`.

## 1. What a node is

Think of a guitar effects pedal: jacks to plug cables into, knobs to turn by
hand, and circuitry inside that turns what comes in into what goes out.

A **node** is the same idea in code. Its jacks are **ports** — *inlets* that
receive values, *outlets* that send them; a card's pins are its ports. Its
knobs are the **widgets** a port shows when nothing is connected to it. Its
circuitry is the **worker**, a method that computes outputs from inputs.

As a node author you write one Python class, and in it three things:

| You write | What it is | Where |
|---|---|---|
| the decorator | the node's name, menu entry and kind | [`@node(...)`](../../reference/api/node.md) above the class |
| the ports | what the node receives and sends | `init()` |
| the worker | the computation | `worker()` |

Everything else — the menu entry, placing the node on a canvas, saving it with
the graph, rebuilding it when you save the file (hot-reload), running it — the
framework does.

**Your node lives in a library.** A node class is found because the library it
belongs to registers its `nodes/` folder in `register_components()`. To start,
use a library you already have, or let the New Node wizard (canvas right-click
→ new-node icon) copy a template into one. Creating and shipping a library of
your own is the last chapter: [haybale](../../haybale/haybale-canon.md).

## 2. The class and the placed node

The class you write describes a kind of node. The node on a canvas is one
placed instance of it — a graph can hold three of your nodes, each with its
own values.

```text
you write                       the framework builds
─────────                       ────────────────────
BaseNode subclass  ──registers──►  NodeRegistry  ──places──►  NodeWrapper
(the node class)                   (every class,              (one placed node:
                                    by registry key)           live ports, lifecycle,
                                                               run by the VM)
```

You write only the left column. The framework builds a [`NodeWrapper`](../../reference/api/NodeWrapper.md) each time
a node is placed, loaded or hot-reloaded; you never create one yourself.

## 3. A complete node

```python
--8<-- "barn/haybale-example/haybale_example/nodes/math_operation.py:math_operation_node"
```
from: `MathOperationNode` — registry_key: `haybale-example:node:MathOperationNode`

**The decorator — [`@node(...)`](../../reference/api/node.md).** `label`, `description`, `menu` (the canvas
menu path), `search_tags`, `node_type`. Section 4 explains `node_type`.

**The ports — `init()`.** Each `self.add(...)` adds one port. [`FLOAT`](../../reference/api/types.md#float) is a
**datatype** — what kind of value the port carries; `as_inlet` / `as_outlet`
picks the side; `id` names the port; `widget=` and `default=` give an inlet its
widget and starting value. Here you *use* the built-in [`FLOAT`](../../reference/api/types.md#float) and
[`NumberWidget`](../../reference/api/NumberWidget.md); writing your own is the subject of the
[datatype](../datatypes/datatype-canon.md) and
[widget](../widgets/widget-canon.md) chapters. Everything a port accepts:
[guides/ports](../../guides/ports.md).

**Where the imports go.** Framework names ([`FLOAT`](../../reference/api/types.md#float), [`NumberWidget`](../../reference/api/NumberWidget.md), [`BaseNode`](../../reference/api/BaseNode.md))
are imported at the top of the file from `haywire.api`: they ship with the
framework and cannot be missing. A type or widget from **another library** is
imported inside `init()`:

```python
def init(self):
    from haybale_image.types.image import IMAGE   # another library's type

    self.add(IMAGE.as_inlet("image"))
```

If that library is not installed, the node's file still imports and the node
still registers. The failure happens when the node is placed, where the graph
can show it on that node, instead of in a stream of import errors at startup.

**The worker — `worker()`.** One rule: **a worker parameter named like an inlet
receives that inlet's value.** `value_a: float` gets the value of the port with
`id="value_a"`, already unwrapped. To send a result, call
`self.out('outlet_id', value)`.

That is a whole node. Most nodes override `init()` and `worker()` and nothing
else.

!!! note "Binding details"
    A parameter with a default is optional — the default applies when no port
    of that name exists. A required parameter (no default) with no matching
    port raises `ValueError` when the worker's signature is analysed. Outside
    the worker — in a callback, say — read an inlet with `self.value('inlet_id')`.

## 4. Data and control

The edges you draw in the studio come in two kinds, and so do ports.

**Data ports carry a value.** [`FLOAT`](../../reference/api/types.md#float), [`INT`](../../reference/api/types.md#int), an image — the value sits on the
port and anyone connected can read it.

**Control ports carry the moment to run.** Their type is [`EXEC`](../../reference/api/types.md#exec). An edge
between two control ports says "when this one finishes, run that one next".

Every node is one of two kinds, chosen by its ports:

**A DATA node has only data ports.** It computes outputs from inputs. `MathOperationNode`
is one. DATA nodes are *pulled, not pushed*: one runs only when a node
downstream needs its output, and if none of its inputs changed since its last
run, it skips its worker — the answer would be the same. Its worker returns
`None`.

**A CONTROL node has at least one [`EXEC`](../../reference/api/types.md#exec) inlet and one [`EXEC`](../../reference/api/types.md#exec) outlet.** It runs
when control reaches its inlet, reading whatever data ports it has at that
moment, and then decides where control goes next: **its worker returns the id
of the [`EXEC`](../../reference/api/types.md#exec) outlet to continue through.**

```python
def worker(self, context: ExecutionContext, condition: bool) -> str | None:
    return 'true' if condition else 'false'   # continue through one of two outlets
```

Returning `None` ends that path.

| Role | Ports | Runs when | Worker returns |
|---|---|---|---|
| **DATA** | data only | a consumer needs its output and an input changed | `None` |
| **CONTROL** | [`EXEC`](../../reference/api/types.md#exec) in *and* out, plus any data ports | control reaches it | the [`EXEC`](../../reference/api/types.md#exec) outlet id to follow, or `None` to stop |
| **EVENT / OUTPUT / LOOPBACK** | special CONTROL roles | where a flow starts, ends, or loops | as CONTROL |

[`@node(node_type=...)`](../../reference/api/node.md) sets the default role; the [`EXEC`](../../reference/api/types.md#exec) ports you declare in
`init()` decide the actual one. Worked examples of every role:
[guides/node-roles](../../guides/node-roles.md). Full taxonomy:
[reference/glossary](../../reference/glossary.md) (**NodeType**).

## 5. What `init()` means when a graph is loaded

`init()` is your node's **declaration**: the ports a node of this class comes
with. It runs every time a node is built: dropped fresh, loaded from a file,
pasted, or rebuilt.

On a load it runs first, and the saved node is then laid over it:

- **Which ports exist comes from the file.** A node may have changed its ports
  since it was dropped (Section 7), and the user may have grown some. The file
  has the last word, so a port your node removed stays removed. Only a change to
  `init()` itself moves that: a port you add there appears on saved nodes, and
  one you remove there goes.
- **What a declared port looks like comes from your code**, except where the
  user or the node changed it. A saved graph stores, for each port `init()`
  declares, only the value and what differs from the declaration. Correct a
  label, a description, a default or a widget in `init()`, and every saved graph
  shows it the next time it opens.
- **A port added later is stored whole.** A port a callback adds, or one grown
  from an [`ADD`](../../reference/api/types.md#add) pin, is not in the declaration, so the file keeps all of it.

That gives one rule with two parts:

- **`init()`** declares ports — and only that. It must give the same ports each
  time it runs, and must not read values the user sets: they are not loaded yet.
- **`post_init()`** runs after `init()` for a new node and after the saved node
  is laid over it for a loaded one. Put here what saving cannot carry —
  helper objects, a parser, a lookup table built in code.

See [ADR 0076](../../adr/0076-a-graph-file-stores-what-differs-from-the-code.md).

Neither hook is the place to open a camera or a file. That waits until the
graph runs — the next section.

### What a saved graph picks up when you change a node

A checklist for a change to a node that users already have in saved graphs.

**Nothing to do: saved nodes follow the change.**

| You change | What a saved node does |
|---|---|
| `worker`, `post_init`, or a callback that adds no ports | runs the new code |
| `init()`: a port's label, description, widget or default | shows it; a value the user set stays |
| `init()`: a port added | gets the port |
| `init()`: a port removed | loses the port, with its value and its edges |
| A settings field added, or its label, widget or default changed | shows it; a value the user set stays |
| A settings field removed | drops the saved value |
| A type's color, widget or default | shows it |

**Nothing to do, but the user may be asked.** The node is rebuilt fresh, shows
an amber badge and keeps its previous setup for **Restore**
([ADR 0078](../../adr/0078-a-node-follows-its-changed-code-where-nothing-conflicts.md)).

| You change | When the user is asked |
|---|---|
| `init()`: a port's type | the port holds a value the user set |
| `init()`: a field of a port | the user or the node changed the same field |
| `init()`: a port the node reshapes itself | always |

**Declare it: nothing detects these.** Add a compatibility warning in the
version that carries the change
([haybale canon, Section 7](../../haybale/haybale-canon.md#7-compatibility-warnings)).

| You change | What a saved node does without a warning |
|---|---|
| Ports added outside `init()`, from a callback or a setting (Section 7) | keeps the ports it was saved with until the callback runs again |
| A port id renamed | has a new empty port; the old one's value and edges are gone |
| A settings field or a settings bag renamed | is at the default; the saved value is dropped without notice |
| A settings field's type | holds the old value unchecked |
| What a value means (degrees to radians) | computes with the old value |
| How a type saves its value | may fail to read the old value |

**Avoid: renaming the node class or moving it to another library.** Its saved
nodes no longer find their class and load as stand-ins. Name it by the
[component naming](../../reference/component-naming.md) scheme from the start:
the class is its label plus `Node`.

### Where a node keeps its state

Saving, loading, copy and paste, undo of a delete, and a rebuild all recreate a
node from the same three things. A node whose state lives only there comes back
exactly as it was — whichever of these created it:

| State | Lives in | Carried by save, copy, undo |
|---|---|---|
| Values the user sets or wires | **ports** | yes |
| Configuration the user chooses | **settings** (your [`NodeSettings`](../../reference/api/NodeSettings.md) bags) | yes |
| Anything else the node must remember — a counter, a picked item, a recorded take | **`self.store`** (`NodeStore`) | yes |
| Objects built in code — helpers, parsers, lookup tables | **`post_init()`**, from the three above | rebuilt |
| Values derived from the graph's structure | **`on_assembly()`** | rebuilt |
| Devices, files, threads, loaded models | **`on_startup()`**, released in `on_shutdown()` | rebuilt per run |
| Buffers and anything recomputable | **`self.cache`** (`NodeCache`) | never kept |

The rule: **nothing the node relies on may exist only in a plain attribute.**
An attribute set in `worker()` or an `on_change` handler survives neither a save
nor a copy — the copy starts without it and behaves differently.

Three details a copy exposes that a save and reload hide:

- **A copy gets a new node id.** Do not store ids of nodes, your own included,
  where a pasted copy would keep pointing at the original.
- **A store value is copied, not shared.** Keep store values to plain data
  (numbers, strings, lists, dicts) so the copy cannot change the original.
- **Outlet values are not trusted after a copy.** They are recomputed: a data
  node runs its worker once on its first execution after it is created, loaded,
  pasted or rebuilt
  ([ADR 0070](../../adr/0070-a-data-node-runs-at-least-once-per-instance.md)).
  Your worker must therefore tolerate that extra run. To make a clean data node
  run once more with no dirty port, call `self.run_again()`: a model loader does
  it in `on_shutdown()` after releasing the model its outlet handed out, so the
  next run loads it again instead of passing on the released one.

**When you edit the class (hot-reload),** what happens to its placed nodes
depends on whether `init()` now declares other ports. If it declares the same,
each node keeps its values, settings and grown ports and simply runs your new
code. If it declares something else, each node takes over what you changed and
keeps the rest: a new label, default or widget shows, a port you added appears,
a port you removed goes, and the user's values and own changes stay
([ADR 0078](../../adr/0078-a-node-follows-its-changed-code-where-nothing-conflicts.md)).
The error ledger notes each node that changed this way.

A node is rebuilt through `init()` only where your change and the node's data
conflict: you and the user changed the same field of a port, you retyped a port
that holds a set value, or you changed a port the node had reshaped itself. It
is then fresh, with only its arrangement kept (position, stacking order, place
on stage). The same happens when a graph is opened after the class changed
([ADR 0077](../../adr/0077-a-changed-declaration-resets-the-node.md)).
The user's setup is not lost: a node the rebuild changed keeps its
**previous setup** and shows an amber badge ("Settings reset by a code change").
In the node's right-click menu, or the Node tab of the Properties editor,
**Restore** brings the earlier settings back on the new code and **Discard**
drops them; both are undoable, and the node stays where it is. This works in every
graph, a closed Group interior included, and each such node also gets a warning in
the Errors list. A reload records no undo step. A node that handles the reload
itself in `on_class_reloaded` keeps nothing; see
[ADR 0062](../../adr/0062-a-reload-keeps-the-previous-setup.md). Reset Node is
undoable and also drops a held previous setup
([ADR 0059](../../adr/0059-reload-and-reset-are-undoable.md)).

## 6. The lifecycle

From creation to removal, the framework calls these hooks in this order:

```text
created          flow starts        each frame                                     flow stops    saved       removed
───────          ───────────        ───────────────────────────────────────        ──────────    ─────       ───────
init()*          on_startup()       on_frame_start → on_validate → worker →        on_shutdown   on_saved    on_teardown
post_init()                                                         on_frame_end
* new nodes only — Section 5
```

| Hook | When | Use it to |
|---|---|---|
| `init(self)` | a node is created, reset or hot-reloaded — never on load | declare ports |
| `post_init(self)` | after `init()`, or after loading | build what saving cannot carry |
| `on_startup(self, context)` | once, before the node's first use in a run | acquire resources (devices, files) |
| `on_frame_start(self, context)` | at the start of each frame of each execution group that executes the node | per-frame setup |
| `on_validate(self, context)` | each frame, right before this worker | check inlet values |
| `worker(self, context, ...)` | each frame this node executes | compute |
| `on_frame_end(self, context)` | at the end of each frame of each execution group that executes the node | per-frame cleanup |
| `on_shutdown(self, context)` | after the node's last use in a run | release resources |
| `on_saved(self)` | the graph is saved, before serializing | capture last-moment state |
| `on_teardown(self)` | the node is removed or unloaded | clean up |

Override only what you need.

`on_startup` and `on_shutdown` run once per run, and more than once only if one execution group stops before another starts; calls always pair and never overlap. A node executed by several execution groups gets `on_frame_start`/`on_frame_end` from each of them; the calls never overlap, but may interleave between groups, so start and end are not guaranteed to pair.

`on_frame_end` also runs when the frame ended early: after a worker exception bailed the frame or the run (ADR 0066), and after a stop cancelled it. It is where a node closes state that spans several of its own runs in one frame, such as a loop that never got back control (core's For Each File closes its progress bar there).

**Threading contract.** A node never runs on two threads at once, but three things still reach it from outside its frames:

- A value written to an outlet crosses into other execution groups as written. Never mutate a value object in place once it is on an outlet; write a new one.
- Port `on_change` handlers and settings handlers apply immediately, from the UI, an edit route or Farmhand, and may run while `worker()` runs. Guard state such a handler shares with `worker()` with the node's own lock.
- A thread the node owns (a tick or capture loop) may emit callbacks and read inputs. It guards state shared with `worker()` and the lifecycle hooks with the node's own lock, and writes ports only through `self.post_value(port_id, value)`, never directly.

See ADR 0064.

## 7. Changing ports at runtime

So far a node's ports were fixed by `init()`. They need not be. A node can
change its ports *while placed, with edges connected* — and keep the edges that
still fit. This is what makes a "compare INTs or FLOATs" selector, or a node
with "N inputs", possible.

The tool is `rejig()`, and it rests on two things you already have: ports are
added with `self.add(...)` and named by `id` (Section 3), and the ports a node
has right now are what is saved (Section 5).

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/dynamic_port_probe.py:dynamic_port_probe_node"
```
from: `DynamicPortProbeNode` — registry_key: `haybale-testing:node:DynamicPortProbeNode`

Follow the chain:

1. `port_count` declares `on_change="hb_reconfigure"` — changing its value
   calls the method.
2. `hb_reconfigure` opens `with self.rejig(include=r"^dynamic_"):` — the ports
   whose id starts with `dynamic_` are up for replacement.
3. Inside the block it re-adds the ports it wants. **Flagged ports not re-added
   are destroyed; a port re-added under the same id keeps its edges** — ports
   are matched by id. `bool_inlet` / `bool_outlet` never match the pattern, so
   they are never touched.

### When you change this code later

Ports added outside `init()` do not follow your code on their own (the full
checklist is in [Section 5](#what-a-saved-graph-picks-up-when-you-change-a-node)). A saved graph
stores such a port whole (Section 5), and loading it does not run your callback
again. So after you change `hb_reconfigure` — a new label, another type, one more
port per item — a node placed earlier keeps the ports it was saved with until its
callback runs again, which is when the user changes `port_count`. Ports your
`init()` declares are different: they follow the code when the graph opens.

Announcing such a change is your job, not the framework's:

- **In a released library,** add a compatibility warning for the node in the
  version that carries the change
  ([haybale canon, Section 7](../../haybale/haybale-canon.md#7-compatibility-warnings)).
  Nodes saved with an older version then show a badge that tells the user what to
  do: usually **Reset**, after which **Restore** puts their values back on the new
  ports.
- **While developing,** change the value that drives the callback, or reset the
  node.

Two changes need the same care because nothing can detect them: a port you
rename (to the file it is one port gone and another new, so its value and edges
do not move), and a value whose meaning changes while the port stays the same.

### Choosing which ports are up for replacement

`rejig()` takes `include=` and `exclude=`. Each is a regex string, or a list
mixing exact port ids, [`PortOrigin`](../../reference/api/PortOrigin.md) values and compiled patterns (a list's
entries are OR'd). A port is flagged when it matches `include` and does *not*
match `exclude` — named by both, it is spared. `include=None` means every port;
`include=[]` means none.

A bare `rejig()` flags **every** port, including the ones `init()` declared.
To protect those, say so by origin rather than by name:

```python
with self.rejig(exclude=[PortOrigin.DECLARED]):
    for port in interface:
        self.add(port.spec())
```

[`PortOrigin`](../../reference/api/PortOrigin.md) records where a port came from; [`PortOrigin.DECLARED`](../../reference/api/PortOrigin.md#declared) means
"declared by the class itself". It is sturdier than an id pattern, which only
works as long as a naming convention holds.

### The growing slot

A **growing slot** is a port that, when the user connects an edge to it, turns
into a real port of the edge's type and adds a fresh empty slot below. Declare
a bare [`ADD`](../../reference/api/types.md#add) port in `init()`. A bare [`ADD`](../../reference/api/types.md#add) accepts data, control and callback
edges alike.

The two ports carry different origins — exactly what the previous subsection's
filter is for:

- the grown port is [`PortOrigin.RESOLVED`](../../reference/api/PortOrigin.md#resolved) — the user may remove it again;
- the slot itself stays `DECLARED` — it is part of what the node *is*, so it
  cannot be removed or renamed.

Code that rebuilds the grown set therefore spares the slot with
`exclude=[PortOrigin.DECLARED]`. The idiom ships in `AddPortProbeNode`
(`barn/haybale-testing/haybale_testing/nodes/testbed/add_port_probe.py`); the
Subgraph boundary nodes use it to make an interface growable. See
[ADR 0034](../../adr/0034-add-is-a-type.md) and **Growing slot** in the
[glossary](../../reference/glossary.md).

### Ports that come with a grown port

A node may add more than the grown port: the audio mixer gives each input a
`Gain` and a `Mute`. Add such a port with `owner=` set to the grown port's id,
and `origin=PortOrigin.RESOLVED`. It is then a **companion**:

- it goes with its owner, whichever way the owner is destroyed: the user's
  **Remove pin**, or a `rejig()` of yours that does not re-add the owner (one
  that does re-add it keeps the companions);
- the user cannot remove it on its own;
- a `RESOLVED` fold left with no ports when companions go is removed too, so
  the companions may sit in a fold of their own;
- undo of the user's removal brings the owner, its companions and their edges
  back at their places.

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/add_port_probe.py:companion"
```
from: `AddPortProbeNode` — registry_key: `haybale-testing:node:AddPortProbeNode`

`owner` is saved with the port. A graph saved before your node set it loads the
ports as free-standing ones; set `origin` and `owner` on them in `post_init()`
if they should follow their owner (the mixer's `_upgrade_saved_inputs()` does).

### When the user removes a grown port

Override `on_pin_removed()` if your node keeps a record of its grown ports that
the port list does not hold, such as a text setting that names them. It is
called once when the user removes a grown port (from the pin menu, the canvas,
the settings panel or Farmhand), after the port, its companions and their edges
are gone. Return whatever `on_pin_restored()` needs to reverse what you did;
the undo step keeps it and hands it back when the removal is undone, and a redo
calls `on_pin_removed()` again.

```python
--8<-- "barn/haybale-testing/haybale_testing/nodes/testbed/add_port_probe.py:pin-hooks"
```
from: `AddPortProbeNode` — registry_key: `haybale-testing:node:AddPortProbeNode`

The rules:

- Change the node's state and port values only. Adding, removing, retyping or
  reordering ports, or touching edges, is reported in the error ledger and is
  not undone; that is what companions are for.
- Writing a setting whose `on_change` rebuilds ports rebuilds them; suppress
  your own callback if the ports already match.
- A hook that raises is reported in the error ledger. The removal and its undo
  still go through, and `on_pin_restored()` then receives `None`.
- They run on the edit thread, possibly while the graph's workers still run;
  the graph stops for reassembly afterwards.
- Your own code removing a port (`remove_port()`, a `rejig()`) does not call
  them: you know of that removal already.

If you need nothing more than the list of grown ports, read it from the ports
(`[p for p in self.ports.values() if p.origin is PortOrigin.RESOLVED]`) and
override nothing. Why the hooks work this way:
[ADR 0082](../../adr/0082-a-removed-pin-reaches-its-node-through-the-undo-step.md).

A related pair covers the user deleting an edge: `release_pins()` lets a node
that grows a port per edge drop the ports the delete leaves bare, and
`restore_pins()` brings them back on undo. Annotation uses it.

### Folds

`with self.fold('Advanced'):` puts the ports declared inside it under a
collapsible header. It changes only the card, not the worker. Collapsed ports
keep their edges — they show as ghost pins. Every port in one fold faces the
same way, and a fold holds ports, not other folds (nesting raises). See
[guides/ports](../../guides/ports.md) and
[ADR 0035](../../adr/0035-fold-replaces-group-and-section.md).

## 8. How the node is offered — menu, hidden, templates

Three [`@node(...)`](../../reference/api/node.md) options decide how a node appears in the add-node menu:

- **`menu="a/b/c"`** — its path in the menu. An empty `menu=""` puts it under
  the top-level **Misc** category.
- **`hidden=True`** — registered and fully working (in code, in existing
  graphs, on hot-reload), but left out of the add-node menu and node search.
  Framework-internal nodes (the reroute node) and test/example nodes use it.
  It hides the node *as a choice* only — not from browsing or debug surfaces.
  See **Hidden component** in the glossary.
- **`template=True`** — the node becomes a **Node template**: a starting point
  that the New Node wizard and Farmhand's `haybale-studio_scaffold_component` *copy*
  into a library as a new class. It implies `hidden=True`.
  `NodeFactory.list_templates()` lists them.

The copy never follows its template later — it is new code the user edits. Two
rules keep the copy standalone, and
`tests/core/test_authoring/test_templates_and_targets.py` enforces both for
every registered template — **only absolute imports**, and **no module-level
names besides imports**. The copy's [`@node(...)`](../../reference/api/node.md) states `label`, `description`,
`menu` and `search_tags` explicitly and drops `template`, `hidden`,
`registry_id` and `deprecation_warning`; every other keyword (`node_type`, …)
is kept as written. Any library may ship templates in its `nodes/` folder.
Builtin ships the Data template; this whole file is what the copy starts from:

```python
--8<-- "packages/haywire-core/src/haywire/barn/builtin/nodes/templates/data_node.py"
```

## 9. Finer points — read when you need them

**Name your own additions with a prefix.** Methods and attributes you add start
with `hb_`, `my_`, `custom_` or `ext_`, so a future framework attribute cannot
collide with them. `hb_` is the project convention for "node-author hook".

**Settings instead of config ports.** A node can declare [`NodeSettings`](../../reference/api/NodeSettings.md) inner
classes ([`setting()`](../../reference/api/setting.md), [`shadow()`](../../reference/api/shadow.md), [`watch()`](../../reference/api/watch.md)) instead of config ports. See
[components/settings](../settings/setting-canon.md).

**The card redraws itself when its looks change.** Writing an appearance field
on `self.props` — `skin`, `layout_direction`, `collapsed`, `detail`, `locked`,
`comment`, `label` (the set is `NodeProperties.REDRAW_FIELDS`) — schedules a
debounced card redraw; never call `self.wrapper.redraw()` for these.
`collapsed` and `detail` decide what the card *contains*, so they rebuild it
([ADR 0032](../../adr/0032-node-detail-and-collapse.md)). Three groups are
deliberately *not* redraws:

- position (`posX` / `posY`) rides a cheaper path; a node's position lives only
  there ([ADR 0053](../../adr/0053-position-lives-in-props.md));
- `node_theme` and `color_override` become CSS custom properties on the node's
  host slot, which the browser re-resolves — redrawing for a colour used to
  destroy the input being typed into ([components/themes](../themes/theme-canon.md));
- size (`width` / `height` / `size_adapt`, below) restyles the slot.

This covers `self.props` only. If a field in your own settings bag affects the
card, subscribe yourself:
`self.settings._subscribe_field('field', lambda v, o: self.wrapper.redraw())`.

**`redraw()` rebuilds every view of the node.** `self.wrapper.redraw()` is safe
from any thread (it takes no node lock). It rebuilds:

- the card: its ports, config ports and promoted settings;
- in each session that has the node selected, the Properties editor's Node
  Settings and Node Ports panels.

Call it when state your widgets read when they are built changes: a library's
device list, a gate's health, a model index. Core does not watch a library's
state; the library's own listener redraws the node. `replace_warnings()`
redraws only when the warnings differ, so call `redraw()` as well when what the
widgets show changed and the warnings did not.

Two rules keep the panel the user is typing in intact:

- a batch in which a user edited one of the node's values rebuilds the card
  only, so typing a label keeps the field and its focus;
- the Properties editor rebuilds once per turn of the event loop, inside the
  layout it drew, so its scroll position stays.

Never redraw every frame. Each request restarts the graph's 50 ms validation
debounce, and requests closer than that postpone every batch of the graph until
they stop ([#309](https://github.com/going-haywire/haywire/issues/309)). News
that changes every frame belongs in a value the card binds to, such as a status
port or a progress field, which updates in place.

**Connecting or disconnecting an edge redraws both nodes.** `EdgeWrapper.link()`
/ `unlink()` / `detach()` mark source and sink `NODE_REDRAW_REQUESTED`. The
reason is the widget: a port's `show_widget` mode (inlet default `NOT_LINKED`)
is decided at render time from `is_linked()`, so a card not rebuilt on connect
would keep showing a widget for a port that now has an edge. The redraw goes
through `mark_node_dirty`, so a stronger reason in the same batch (`NODE_ADDED`
on paste, `NODE_REMOVED` on clear) wins. Anything else that reads link state
while rendering — a folded card's linked-pin set, for one — relies on this same
call.

**Size belongs to the host slot, not the skin.** `self.props` carries `width`,
`height` (default `200.0`) and `size_adapt` (`"auto"`, `"manual_width"`,
`"manual_height"`, `"manual"`; default `"auto"`). Per axis, `auto` *measures*
the rendered card (a `ResizeObserver` on the host slot writes it back into
`props`) and `manual` *uses* what the user dragged. A manual size is a
**minimum**: content that needs more room grows the node, so nothing — pins,
widgets, edges — is ever clipped. The size is written as `min-width` /
`min-height` on the host slot (`.ui-node-slot`), never as a card rebuild, so
measure → write cannot loop. Under a manual mode, CSS in `canvas.vue` (keyed
off the slot's `data-node-props-size-adapt`) releases the skin's own clamps
(`min-w-64 max-w-sm`). **A skin never sets card width or height.** Switching
back to `"auto"` clears the minimum and the observer refills `props`.

**Graph-nodes are created by the framework, not written.** The **Graph-node**
(a Group's card) and the two **boundary nodes** (`Subgraph Input` /
`Subgraph Output`) live in the framework's `builtin` library, are
`hidden=True`, and start with no ports — collapsing a selection stamps their
ports from the edges that cross it. The boundary pair carries
[`NodeType.BOUNDARY`](../../reference/api/NodeType.md#boundary), which is neither DATA nor CONTROL: one pair of classes
serves both kinds of crossing, and it keeps them out of the DATA shortcut from
Section 4, so they run even with nothing feeding them. The Graph-node *derives*
its role per instance — DATA when only data crosses, CONTROL otherwise — by
overriding the `behavior` property. If you are writing a node, none of this
applies to you; if you are changing how a Group runs, see
[ADR 0036](../../adr/0036-groups-execute-through-their-boundary-nodes.md).

## 10. Next

What the two embedded examples exercise:

| Concept | Where it shows up |
|---|---|
| [`@node(node_type=NodeType.DATA)`](../../reference/api/node.md) | both nodes |
| `init()` declaring ports with `self.add(...)` | both nodes |
| `worker()` with named inlet params | `MathOperationNode` — `value_a`, `value_b`, `operator` |
| `self.out('id', value)` to write outlets | `MathOperationNode` — `self.out("result", result)` |
| `on_change='hb_reconfigure'` on a config port | `DynamicPortProbeNode` — `port_count` |
| `with self.rejig(include=r'^dynamic_')` | `DynamicPortProbeNode` — regex-matched replacement |
| `hb_*` prefix for custom helpers | `DynamicPortProbeNode` — `hb_reconfigure` |
| `self.value('id')` inside a callback | `DynamicPortProbeNode` — `self.value("port_count")` |

**Next in *Make a node*:** [ports](../../guides/ports.md) — everything a port
accepts, and the edges the user connects to it. Then
[datatypes](../datatypes/datatype-canon.md),
[settings](../settings/setting-canon.md),
[widgets](../widgets/widget-canon.md) and
[adapters](../adapters/adapter-canon.md).

Worked examples of every node role: [guides/node-roles](../../guides/node-roles.md).
How the VM runs your worker:
[architecture/execution/virtual-machine](../../architecture/execution/virtual-machine/virtual-machine-arch.md).

---

## Worker function reference

| Return value | Meaning |
|---|---|
| `None` | DATA node, or no further control flow |
| `'outlet_id'` | continue control through that [`EXEC`](../../reference/api/types.md#exec) outlet |

Parameter binding: a `worker` parameter named like an inlet receives that
inlet's unwrapped value. Defaults make a parameter optional. A required
parameter with no matching port raises `ValueError`.

## Lifecycle hook reference

| Hook | Signature | Purpose |
|---|---|---|
| `init` | `(self)` | Declare ports via `self.add(...)` — new/reset nodes only |
| `post_init` | `(self)` | Setup saving cannot carry — runs after `init()` and after load |
| `on_startup` | `(self, context)` | Before the node's first use in a run |
| `on_frame_start` | `(self, context)` | Each frame, before workers |
| `on_validate` | `(self, context)` | Each frame, before this worker |
| `worker` | `(self, context, *args, **kwargs)` | Main computation; returns `None` or `'outlet_id'` |
| `on_frame_end` | `(self, context)` | Each frame, after workers |
| `on_shutdown` | `(self, context)` | After the node's last use in a run |
| `on_saved` | `(self)` | Just before graph is saved |
| `on_teardown` | `(self)` | When node is destroyed |
| `on_pin_removed` | `(self, port_id, spec)` | The user removed a grown port; return what undo needs |
| `on_pin_restored` | `(self, port_id, memento)` | Undo brought the port back; `memento` is what `on_pin_removed` returned |
| `release_pins` | `(self, port_ids)` | The user deleted edges into these ports; remove the bare ones, return their ids |
| `restore_pins` | `(self, port_ids)` | Undo of that delete; bring the ports back |
