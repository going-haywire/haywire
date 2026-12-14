---
name: an-open-type-takes-any-wire-and-search-follows-conversions
description: a type that leaves an item type unset (ARRAY, ADD[ARRAY]) is open; its port takes any wire and an edge into it passes any items, while the edge still needs the same shape; node search and auto-wiring grade a port exact, adapted or loose, where adapted follows the conversions an edge would build (adapters up to three hops, parent types, a container's items one level deep), read from each library's index; no rule names a type
status: accepted
see-also: ADR-0034, ADR-0043, ADR-0105
---

# An open type takes any wire, and search follows conversions

**Context.**

- Step Array's and Loop Array's `Array` inlet was a bare `ADD` slot. The library index records
  it as `ADD`, so the token Shift+A types during a drag from an array outlet
  (`in:ARRAY[FILE_PATH]`) did not find it (#510).
- Declaring it `ADD[ARRAY]` did not work. `ARRAY` declares no wire type on purpose: a container
  travels on its items' wire, so arrays of control and callback items keep their role
  ([ADR 0105](0105-how-an-edge-carries-a-value-to-a-port.md), [ADR 0043](0043-refuse-only-what-breaks.md)).
  A bare `ARRAY`'s items are the unset type parameter, so `ADD[ARRAY]` had no wire key and
  linked nothing, and building its port failed on the parameter.
- Node search and auto-wiring found a port only when the dragged type traveled there as it is,
  although a manual drop wires an `INT` into a `FLOAT` inlet and the edge builds the conversion
  (#509).
- Decided with the owner on 2026-12-14 (#509, #510; decisions 1 a, 2 a, 3 a), with the rule
  that no connection rule names a type.

**Decision.**

- **An open type.** A type that leaves an item type unset, at any depth (`ARRAY`, `ADD[ARRAY]`),
  is open (`is_open` in `haywire.core.types.wire`). The test is the unset type parameter, not
  a list of types.
  - Its port takes any wire: its wire key is the wildcard `*`, as a bare `ADD` slot's is. This
    amends *Connecting* in ADR 0105. Two wildcards still do not link.
  - An edge into it passes any items through. The edge still needs the same shape: a single
    value into a container fails to build, so the slot is never grown.
  - Its port's recipe leaves the unset items out and reads back as the open type.
- **Step Array and Loop Array declare `ADD[ARRAY]`** (`array_slot` in `haybale_core.array_ports`).
  `hb_adopt_array` retypes the slot from the wired array, as before.
- **Three grades.** Node search grades each port that takes the dragged type: **exact** (the
  value travels there as it is), **adapted** (an edge converts it), **loose** (the type occurs
  in the port's declared type). Search lists them in that order; auto-wiring takes an exact
  port, or else an adapted one, and the edge builds the chain as for a drop.
- **Adapted follows what an edge builds** (`Conversions` in `haywire.core.library.index`):
  - a type into one it derives from, with no adapter;
  - a chain of at most three adapters, from the type or from one it derives from;
  - a container's items, one level deep, when the container is the same at both ends and an
    adapter converts it into itself.
- **The index carries the data.** `haywire docs` writes each library's adapters as `[from, to]`
  registry-key pairs and each type's registered parents, read from what it already extracts.
  `NodeFactory` reads them through its `LibraryIndex`, with no new dependency injection.

**Considered.**

- *A wire type on `ARRAY`*: every array would travel on one wire, so arrays of control or
  callback items would lose their role.
- *A `grows` attribute in the index* (what a bare slot will become): an index field for one
  kind of slot, and auto-wiring would still skip the slot.
- *Every bare `ADD` inlet as a loose fit for every type*: the slot of every Add node would show
  for every drag.
- *Child to parent as exact*: the value does travel unchanged, but an exact fit means the
  type itself, and a drag lists the ports that take it as it is first.
- *A container converting into another* (`MAP[FLOAT]` into `ARRAY[STRING]`): the edge builds
  it, but decision 3 a asked for the same container at both ends. Left for a later change.
