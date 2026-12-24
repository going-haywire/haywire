---
status: current
doc_template: reference
scope: Read when a tool needs a library's nodes, their ports, its adapters or its examples without loading the library — docs/index.json, what writes it, its fields, and how a library ships examples
see-also:
  - haybale-toml.md
  - ../docs-pipeline.md
  - ../../architecture/volumes/volumes-arch.md
---

# `docs/index.json` — the library index

**Location:** `<module>/docs/index.json`, beside the component pages, in the wheel.

**Owner:** `uv run haywire docs`. Regenerated with the library docs; never hand-edited.
CI's docs job fails when it is out of date, and `haywire share` regenerates it with the
version it publishes.

A node declares its ports only once it is built, and building every node inside the studio
is unsafe: some grab a camera or a device. `haywire docs` builds them in its own process
and writes what it finds here, so the studio and agents can ask which nodes fit a port, or
which examples use a node, without building anything.

## Who reads it

| Reader | What for |
|---|---|
| Node search (Shift+A, or a click on empty canvas during a drag) | `in:T`, `out:T` and `type:T` keep the nodes with a port of type `T` that takes the wire the way auto-wiring would, directly or through the adapters of the loaded libraries; during a drag the search opens with the token for the dragged type ([node search](#node-search-tokens)) |
| Auto-wiring | the adapters, to wire a port the dragged type reaches through them when none fits exactly |
| Component Detail | the *Examples* panel: every example of every loaded library that places the component |
| Library Detail (marketplace) | the *Examples* tab: what an installed library ships beside what is on this machine; for a library not installed, the examples of the catalog row's release, fetched from the library's repository ([not installed yet](#a-library-not-installed-yet)) |
| `haybale-marketplace_find_nodes` | node search's query over installed and available libraries, for an agent: each node with its library, whether it is installed, its ports and its examples |
| Share preflight | none: it reads the example graphs itself, with the same checks |

## The fields

```json
{
  "schema": 1,
  "library": "haybale-example",
  "version": "0.6.11",
  "source": {
    "origin": "https://github.com/going-haywire/haywire",
    "ref": "v0.6.11",
    "path": "barn/haybale-example",
    "examples": "examples/haybale-example/"
  },
  "nodes": {
    "haybale-example:node:PathDemoNode": {
      "ports": [
        {"id": "image", "direction": "inlet", "wire": "haywire-core:wire:DataWire",
         "type": ["haywire-core:type:FILE_PATH"],
         "data_type": ["haywire-core:type:FILE_PATH"], "hidden": false}
      ],
      "examples": ["path_demo.haywire"]
    }
  },
  "adapters": [
    ["haybale-example:type:TEMPERATURE", "haywire-core:type:FLOAT"]
  ],
  "parents": {
    "haybale-example:type:TEMPERATURE": ["haywire-core:type:FLOAT"]
  },
  "examples": {
    "path_demo.haywire": {
      "label": "Resolve an example's file",
      "description": "…",
      "uses": {"haybale-example:node:PathDemoNode": ["path_resolved"]},
      "libraries": ["haybale-core", "haybale-example"]
    }
  },
  "files": [
    {"path": "assets/swatch.png", "size": 79},
    {"path": "path_demo.haywire", "size": 13444}
  ]
}
```

| Field | Meaning |
|---|---|
| `schema` | The format version. A reader skips a file with another one. |
| `library`, `version` | The library's id and the version its docs render. |
| `source.origin` | `origin` from `haybale.toml`, never the git remote (a fork's would differ). |
| `source.ref` | The release tag, `v<version>`: every publish path tags so. |
| `source.path` | The package's folder in the repository; empty for a library without a package of its own. |
| `source.examples` | The library's example folder in the repository; empty without examples. |
| `nodes` | Every node and macro, by registry key. |
| `nodes.*.ports` | The ports the node has when built with its defaults, in declaration order. Missing when the node could not be built: its ports are unknown, not none. |
| `ports[].direction` | `inlet`, `outlet`, `swinglet` (both) or `config`. |
| `ports[].wire` | The wire key: the wire type's id, `*` for a slot whose wire is not known yet (a bare `ADD`, or an open type such as `ADD[ARRAY]`, [ADR 0112](../../adr/0112-an-open-type-takes-any-wire-and-search-follows-conversions.md)), `null` without a wire type. |
| `ports[].type` | The port's type written out, outermost first, as registry keys: `[POOLED, ARRAY, STRING]` for a `POOLED[ARRAY[STRING]]` port. Every `ARRAY[…]` has the key `ARRAY`, so the list is what tells them apart. |
| `ports[].data_type` | The type a value travels on an edge as, the one auto-wiring compares, written out the same way: `[ARRAY, STRING]` for that port, `[INT]` for an `OPTIONAL[INT]` one. |
| `nodes.*.examples` | The library's examples that place the node. |
| `adapters` | Every adapter of the library as `[from, to]`, the registry keys of the types it converts, sorted. Read from the adapter records `haywire docs` extracts, so nothing is built. An index without the field has none. |
| `parents` | Each type of the library that derives from registered types, with their registry keys, nearest first. An edge passes a value into a port of a type it derives from, and converts it through that type's adapters. |
| `examples` | The library's example graphs, by path below its example folder. |
| `examples.*.uses` | Every registry key the graph places (any library, subgraphs included), with the ports an edge connects. |
| `files` | Every file of the example folder, with its size in bytes, for a download. |

Keys are sorted, so the same library always writes the same text.

## How a library ships examples

A library keeps its examples in its project, outside the package, at
`examples/<haybale-name>/`: `.haywire` graphs anywhere below it, and the files they use under
`assets/`. `examples_path` in [`haybale.toml`](haybale-toml.md) names the folder; share
preflight offers to set it when it does not.

The project's built-in **Examples** volume is `<project>/examples` unless the Volumes editor
points it elsewhere for the project, so an example refers to its files as Examples volume
paths (`haybale-example/assets/swatch.png`), and they resolve wherever the folder is copied to.
For a library of the open project, `<haybale-name>/` resolves into its `examples_path`,
wherever the volume is.

What an example writes (an upscaled image, a saved file) goes to the library's `outputs/`
folder, `haybale-example/outputs/result.png` in the Examples volume. The folder is made on
the machine that runs the graph: save nodes create the folders they write to, the
`.gitignore` of this repository and of a project `haywire init` makes holds
`examples/*/outputs/`, and `haywire docs`, share preflight and the download leave it out
(`files` never lists it).

An example may:

- place nodes of its library, of the libraries its `pyproject.toml` depends on, and of the
  builtin library;
- refer to its own folder of the Examples volume, or to a library's volume.

The project volume and a user's volumes do not exist where the library is installed. A path
into the library's own folder must also name a file that is there, or it would be missing
from every download; a path into its `outputs/` need not, since the graph writes it. Only
the paths a graph sets count (an inlet, a setting): a path a run left on an outlet (List
Files' `files`, Loop Array's `item`) is not checked. `haywire docs` reports an example that breaks a rule as a coverage gap,
and share preflight refuses to publish it.

**Save as Example**, in a haystack graph's ⋮ menu below *Save as…*, saves the graph into the
example folder (`examples_path`) of one of the project's own libraries (picked in the dialog,
with nothing preselected, when the project has more than one), and then lists whatever in it would not travel. The file
stays where it was saved. Every later save of a graph in such a folder, from the haystack, the
graph editor or an agent's `save_graph`, runs the same check: the graph's row in the haystack
carries a warning triangle until a save comes back clean, and a click on it opens the same list, and `save_graph` returns
them as `example_problems`.

## Getting a library's examples

The *Examples* row of the Library Detail (the marketplace) shows how many files an installed
library's examples have and their size, and downloads them into the library's folder of the
Examples volume, `<Examples>/<haybale-name>/`, wherever the Volumes editor points that volume.
After it is pointed elsewhere, a library whose folder is not there shows the download again.
Each file comes from its raw URL in
`source.origin` at `source.ref`, through the host's provider (GitHub, GitLab, or a self-hosted
one configured as one of them), so no tree API is needed. A library whose index names no
origin, or whose host has no provider, has no row. The examples' own volume paths then
resolve unchanged.

The download is all or nothing: the files go to a hidden staging folder, and the library's
folder is replaced only once every file arrived with the size `files` gives. It writes two
files into the folder:

| File | Holds |
|---|---|
| `.haywire-examples.json` | The stamp: `schema` (1), `library`, `version`, `source` and `files`, the same keys in the same shape as the index. |
| `.gitignore` | `*`: a download stays out of the project's repository. |

The stamp's `version`, against the installed library's, sets what the row offers:

| The folder holds | The row |
|---|---|
| nothing | *Download* |
| an older release | *Update*, which asks first: it overwrites. Files the new release dropped go; files someone added stay. |
| the installed release | nothing to do |
| a newer release | nothing: an older release never replaces a newer one |
| files but no stamp | nothing: an author's own examples are never written over |

Component Detail lists the examples on this machine that place a node, read from the graph
files themselves: a library of the project from its `examples_path`, any other installed
library from its folder of the Examples volume. Each row shows the graph's label, its library
and author, and its file; hovering shows its description, its version and the node's ports it
wires (from the graph's metadata). A click opens the graph-file menu, what can be done with
a graph (Load into Haystack, …), without the file browser's entries for the file: the raw
graph means nothing to a user. The Library Detail's
*Examples* tab lists the same graphs of one library, beside those of its release not downloaded
yet, which stay inert. A download newer than the installed library says so: its
examples may use what the installed version lacks.

**Known gap:** a raw URL serves a file kept in Git LFS as its pointer file. The size check
catches it, names the file, and the download fails as a whole.

## A library not installed yet

A library only in the catalog has no index on disk, but its repository has one: the file is
committed with the library. `fetch_row_index` (`haywire.core.marketstall.row_index`) fetches
it from the catalog row's `origin` at the row's ref, the release the row would install: the
tag `install_spec` names, or, for a PyPI row, its `ref`, with the module folder below its
`path` ([marketstall.toml](marketstall-toml.md)). It goes through the documentation cache, so
a library fetched once is read again offline. An index whose `version` is not the row's is
not read, so what is shown is always what would be installed.

The Library Detail of such a library shows an *Examples* tab beside its *Overview* that lists
its examples from it, by label and description; the rows are inert, since the examples place
nodes nobody can run before the library is installed. Without a readable index, or without
examples, there is no tab and the header links the example folder instead.
`haybale-marketplace_find_nodes` searches its nodes; their labels are not in the index, so
words match the name in the registry key (`FaceMask` reads as "Face Mask"). A port fits
through the conversions of the loaded libraries and of the library's own index, as it would
once the library is installed.

## Node search tokens

| Token | Keeps the nodes with |
|---|---|
| `in:T` | an inlet (or swinglet) of type `T` |
| `out:T` | an outlet (or swinglet) of type `T` |
| `type:T` | a port of type `T`, either way |
| `lib:x` | a library whose id, id after its first `-`, or label starts with `x` |

`T` is a type's registry id (`IMAGE`) or key (`haybale-image:type:IMAGE`), in any case, with
its items in brackets or without: `ARRAY[STRING]`, `POOLED[ARRAY]`, `ARRAY`. A type without
its items takes any, on either side: `in:ARRAY[FILE_PATH]` finds Step Array's `ADD[ARRAY]`
slot exactly. During a drag, Shift+A or a click on empty canvas away from every pin the wire
fits opens the search there, with the dragged pin's type written out (`in:ARRAY[FILE_PATH] `).

A port fits `T` in one of three ways:

- **exactly**, when its `data_type` is `T`: a wire of type `T` fills it. `in:STRING` finds a
  `STRING`, a `POOLED[STRING]` and an `ADD[STRING]` inlet this way. Auto-wiring takes these
  first.
- **adapted**, when an edge converts the type the value leaves into the type it arrives at,
  as the loaded libraries' indexes (`adapters`, `parents`) tell it:
  - into a type it derives from, with no adapter: `in:TEMPERATURE` finds a `FLOAT` inlet;
  - through at most three adapters, from the type or one it derives from: `in:INT` finds a
    `FLOAT` inlet, and `out:FLOAT` an `INT` outlet;
  - a container's items, one level deep, when the container is the same at both ends and an
    adapter converts it into itself: `in:ARRAY[INT]` finds an `ARRAY[FLOAT]` inlet.

  Auto-wiring takes the first such port when none fits exactly, and the edge builds the
  conversion. An adapter converts one way only: `INT → FLOAT` lets an `INT` drag fill a
  `FLOAT` inlet, not the other way round.
- **loosely**, when `T` occurs anywhere in its `type`: `in:STRING` also finds an
  `ARRAY[STRING]` inlet, and `in:POOLED` every pooled one. The rule reads the type from the
  inside out and knows no wrapper by name, so it also holds for a wrapper added later.

The nodes that fit exactly come first, then the adapted ones, then the loose ones; the other
words rank within each group. A hidden port
never counts. A node of a library without an index drops out of a token search, and the adapters of a
library without an index or without a node or macro are not followed.
