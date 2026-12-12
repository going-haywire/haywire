---
status: current
doc_template: reference
scope: Read when a tool needs a library's nodes, their ports or its examples without loading the library — docs/index.json, what writes it, its fields, and how a library ships examples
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
| Node search (Shift+A) | `in:T`, `out:T` and `type:T` keep the nodes with a port of type `T` that takes the wire the way auto-wiring would; during a drag the search opens with the token for the dragged type ([node search](#node-search-tokens)) |
| Component Detail | the *Examples* panel: every example of every loaded library that places the component |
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
| `ports[].wire` | The wire key: the wire type's id, `*` for a bare `ADD` slot, `null` without a wire type. |
| `ports[].type` | The port's type written out, outermost first, as registry keys: `[POOLED, ARRAY, STRING]` for a `POOLED[ARRAY[STRING]]` port. Every `ARRAY[…]` has the key `ARRAY`, so the list is what tells them apart. |
| `ports[].data_type` | The type a value travels on an edge as, the one auto-wiring compares, written out the same way: `[ARRAY, STRING]` for that port, `[INT]` for an `OPTIONAL[INT]` one. |
| `nodes.*.examples` | The library's examples that place the node. |
| `examples` | The library's example graphs, by path below its example folder. |
| `examples.*.uses` | Every registry key the graph places (any library, subgraphs included), with the ports an edge connects. |
| `files` | Every file of the example folder, with its size in bytes, for a download. |

Keys are sorted, so the same library always writes the same text.

## How a library ships examples

A library keeps its examples in its project, outside the package, at
`examples/<haybale-name>/`: `.haywire` graphs anywhere below it, and the files they use under
`assets/`. `examples_path` in [`haybale.toml`](haybale-toml.md) names the folder; share
preflight offers to set it when it does not.

The project's built-in **Examples** volume is `<project>/examples`, so an example refers to
its files as Examples volume paths (`haybale-example/assets/swatch.png`), and they resolve
wherever the folder is copied to.

An example may:

- place nodes of its library, of the libraries its `pyproject.toml` depends on, and of the
  builtin library;
- refer to its own folder of the Examples volume, or to a library's volume.

The project volume and a user's volumes do not exist where the library is installed.
`haywire docs` reports an example that breaks either rule as a coverage gap, and share
preflight refuses to publish it.

## Node search tokens

| Token | Keeps the nodes with |
|---|---|
| `in:T` | an inlet (or swinglet) of type `T` |
| `out:T` | an outlet (or swinglet) of type `T` |
| `type:T` | a port of type `T`, either way |
| `lib:x` | a library whose id, id after its first `-`, or label starts with `x` |

`T` is a type's registry id (`IMAGE`) or key (`haybale-image:type:IMAGE`), in any case, with
its items in brackets or without: `ARRAY[STRING]`, `POOLED[ARRAY]`, `ARRAY`. A type without
its items takes any. During a drag the search opens with the dragged pin's type written out
(`in:ARRAY[FILE_PATH] `).

A port fits `T` in one of two ways:

- **exactly**, when its `data_type` is `T`: a wire of type `T` fills it. `in:STRING` finds a
  `STRING`, a `POOLED[STRING]` and an `ADD[STRING]` inlet this way. Auto-wiring takes only
  these.
- **loosely**, when `T` occurs anywhere in its `type`: `in:STRING` also finds an
  `ARRAY[STRING]` inlet, and `in:POOLED` every pooled one. The rule reads the type from the
  inside out and knows no wrapper by name, so it also holds for a wrapper added later.

The nodes that fit exactly come first; the other words rank within each group. A hidden port
never counts. A node of a library without an index drops out of a token search.
