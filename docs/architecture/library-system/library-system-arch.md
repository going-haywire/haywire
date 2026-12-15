---
status: current
doc_template: system-reference
scope: How the framework finds, loads and tracks libraries — discovery in priority order, the builtin library, install types, enable and disable, the component registries and their registry keys, file watching, and loading libraries without the studio
see-also:
  - ../hot-reload/hot-reload-arch.md
  - ../session-and-state/session-and-state-arch.md
  - ../../haybale/haybale-canon.md
  - ../../haybale/marketplace/haybale-marketplace-arch.md
  - ../../reference/glossary.md
---

# Library System — Architecture

The **library system** is the layer between the Python environment and the component
registries. It finds the Haywire libraries installed or placed on this machine, loads each
one's `Library` class, and lets the library fill the registries (nodes, types, adapters,
widgets, skins, themes, settings, states, panels, editors, macros, Farmhand tools) when it
is enabled. It runs at startup and stays up for [hot reload](../hot-reload/hot-reload-arch.md).
It installs nothing: packages come from uv or pip, and the optional
[marketplace](../../haybale/marketplace/haybale-marketplace-arch.md) asks it to scan again
after an install. How to write a library is the [haybale canon](../../haybale/haybale-canon.md).

## Parts

| Part | Responsibility |
|---|---|
| [`BaseLibrary`](../../reference/api/BaseLibrary.md) and [`@library`](../../reference/api/library.md) | One per library: the `Library` class in the package's `__init__.py`. [`register_components()`](../../reference/api/BaseLibrary.md#register_components) claims the library's folders for registries; enable and disable add and remove what they hold. |
| `haybale.toml` | The library's identity and metadata, beside `__init__.py`, read from disk when the class is decorated ([ADR 0025](../../adr/0025-haybale-toml-is-canon.md)). |
| Library registry | Finds libraries in priority order, instantiates them, enables every one the user has not disabled, and keeps the disabled set in the host store (`<workspace>/.haywire/host.toml`). Scans again on request, loading what is new and dropping what has gone. |
| Builtin library | `haywire.barn.builtin`, named `haywire-core`: the primitive types, their adapters and widgets, and the reroute node. It ships inside the `haywire-core` package and is found by a folder scan, not an entry point. |
| Component registries | One per kind of component ([`NodeRegistry`](../../reference/api/NodeRegistry.md), [`TypeRegistry`](../../reference/api/TypeRegistry.md), [`StateRegistry`](../../reference/api/StateRegistry.md), …), behind one contract. A class registry imports Python modules; a document registry ([`MacroRegistry`](../../reference/api/MacroRegistry.md)) parses files of one suffix. Both report the same lifecycle events. |
| File watcher | Watches a library's folders and routes each saved file to the registries that claimed its folder, in debounced batches ([hot reload](../hot-reload/hot-reload-arch.md)). |
| Library system service | The DI-built whole. `create_library_system_service()` in `haywire.core.di.config` builds and loads it outside the studio, for a script or a test; its docstring lists the switches. |

## Loading

A scan looks in three places, in this order, and the first library found under a name wins:

1. the builtin library;
2. pip installs, regular or editable, through the `haywire.libraries` entry-point group;
3. the folders passed as `library_paths`, each subfolder a library.

Every library found is instantiated, the disabled set is read back, and every other library
is enabled. Enabling one scans the folders it claimed, registry by registry in a fixed order
(themes, settings, states, types, adapters, widgets, nodes, macros, catalogs, skins, panels,
editors, Farmhand tools), so what a later kind needs is registered first. An AppState's
[`on_enable`](../../reference/api/LibraryState.md#on_enable) waits until every library has enabled
([session and state](../session-and-state/session-and-state-arch.md#invariants)).

## Install types

How a library is installed decides what the studio offers for it:

| Install type | Where the library is | Source edited in the studio |
|---|---|---|
| Regular | in `site-packages` | no |
| Editable | anywhere else, through a pip `-e` install | yes |
| Folder | the builtin library, or a `library_paths` folder | no |

A fourth value, *not installed*, marks a catalog row the user could install.

The library registry decides which libraries are watched for hot reload. The studio turns
file watching on and forces it, which watches every editable and folder library. Off,
which is the default of a library system built for a test, a script or a command such as
`haywire docs`, nothing is watched. A host that turns watching on without forcing it
watches only the libraries whose `@library(file_watcher=True)` asks. A regular install is
never watched.

## Invariants

- A library's `name` in `haybale.toml`, its pip distribution name, is its one identifier.
  The `@library` decorator takes no metadata of its own.
- Every component's registry key is `<library>:<kind>:<id>` (glossary: *Registry key*),
  and its library part is the library whose package holds the component's module: moving a
  file into another library moves its key, with no code changed ([ADR 0107](../../adr/0107-a-components-key-names-the-library-that-holds-its-module.md)). A class in no library gets
  the builtin library inside the `haywire` package, and `__system__` anywhere else. A
  component decorated before its `Library` class is refused with an `ImportError`; until
  [#460](https://github.com/going-haywire/haywire/issues/460) is fixed, one in a library
  inside the `haywire` package silently gets the builtin key instead.
- The builtin library is always loaded before any other, so a library uses its types
  without declaring it. A folder library, the builtin one included, cannot be disabled
  until [#404](https://github.com/going-haywire/haywire/issues/404) is fixed.
- A library that fails to load (an import error, a broken `haybale.toml`) is logged and
  skipped; the others load and the studio starts.
- Every library loads eagerly at startup, with all its imports.
- A library's enabled state is per workspace, kept by the library registry, never by the
  marketplace ([ADR 0001](../../adr/0001-haybale-marketplace-carveout.md)).
- File watching never watches a regular install, since `site-packages` changes whenever
  another package installs, and a library system built with watching off starts no
  watcher at all.

## Links

Decisions: [0001](../../adr/0001-haybale-marketplace-carveout.md),
[0025](../../adr/0025-haybale-toml-is-canon.md),
[0037](../../adr/0037-macros-are-node-kind-components.md),
[0081](../../adr/0081-libraries-from-other-repositories-run-from-an-umbrella-environment.md),
[0084](../../adr/0084-a-library-imports-the-framework-through-the-author-api.md),
[0107](../../adr/0107-a-components-key-names-the-library-that-holds-its-module.md).
API: [`BaseLibrary`](../../reference/api/BaseLibrary.md),
[`library`](../../reference/api/library.md),
[`library_storage_dir`](../../reference/api/library_storage_dir.md),
[`CompatibilityWarning`](../../reference/api/CompatibilityWarning.md),
[`NodeRegistry`](../../reference/api/NodeRegistry.md),
[`MacroRegistry`](../../reference/api/MacroRegistry.md),
[`StateRegistry`](../../reference/api/StateRegistry.md),
[`get_workspace_root`](../../reference/api/get_workspace_root.md).
