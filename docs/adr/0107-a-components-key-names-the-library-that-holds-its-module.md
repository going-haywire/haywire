---
name: a-components-key-names-the-library-that-holds-its-module
description: a component's registry key takes its library part from the library whose package holds the component's module, found by walking up the module path at decoration time; no decorator names its library, so moving a file into another library moves its key with no code changed
status: accepted
see-also: ADR-0025, ADR-0091
---

# A component's key names the library that holds its module

**Context.**

- Every component (node, type, adapter, setting, editor, panel, …) is registered under a key
  `<library>:<kind>:<id>`, and saved graphs store those keys.
- The library's name lives once, in `haybale.toml`
  ([ADR 0025](0025-haybale-toml-is-canon.md)); the `@library` class reads it.
- The key's library part was once set by the registry as it scanned a library; on
  2025-11-13 (`214461b17`) the decorators took it over.
- Recorded on 2026-12-10 from the code (#405); the concept page is
  [the library system](../architecture/library-system/library-system-arch.md#invariants).

**Decision.**

- **Where the module lives decides the library.** When a component is decorated, its
  module path is walked up to the nearest already-imported package that has a `Library`
  class; that library's name is the key's library part. No component decorator takes a
  library argument.
- **Moving a file moves its key.** A component moved into another library's package gets
  that library's key, with no code changed.
- **A class in no library** gets the builtin library inside the `haywire` package, and the
  synthetic `__system__` library anywhere else.
- **The `Library` class comes first.** A package's components must be decorated after its
  `Library` class is defined; one keyed `__system__` before it is refused with an
  `ImportError` when the `Library` is defined. Until
  [#460](https://github.com/going-haywire/haywire/issues/460) is fixed, a component in a
  library inside the `haywire` package that is decorated early silently gets the builtin
  key instead.

**Considered.**

- *The registry sets the key while it scans*: a component imported outside a scan (a test,
  another library importing it) had no key, or the wrong one.
- *Each decorator names its library*: the name would be written in every component and could
  disagree with `haybale.toml`; copying a component into another library would keep the old
  key.

**Consequences.**

- Moving a component between libraries is a rename for every saved graph that uses it; a
  release migrates them ([ADR 0091](0091-a-release-that-renames-components-migrates-graphs-on-load.md))
  or `haywire rename` does.
- A library's `name` must not change once it is shared: it prefixes every key.
