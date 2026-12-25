---
serve: product
status: current
doc_template: canonical-example
scope: Read when creating a library (haybale) or changing its package — layout, haybale.toml, the @library class, registries, hot reload, compatibility warnings, the compliance contract
see-also:
  - ../reference/files/haybale-toml.md
  - ../reference/files/pyproject-toml.md
  - metadata-flow.md
  - ../architecture/library-system/library-system-arch.md
  - ../architecture/hot-reload/hot-reload-arch.md
  - marketplace/marketplace-canon.md
  - ../reference/glossary.md
  - ../reference/component-naming.md
---

# Haybale — Canonical Example

A **haybale** is a library as a Python package: the distribution you install
(`haybale-image`) and, inside it, the one [`BaseLibrary`](../reference/api/BaseLibrary.md)
subclass that registers its nodes, types, widgets, editors and the rest with a running
studio. It is meanings 1 and 3 of *library* in the
[glossary](../reference/glossary.md#library-five-distinct-meanings). You make one to give
your components a home: to develop them with hot reload, and to share them by git, by
PyPI or on a marketstall. What discovers and loads it is the
[library system](../architecture/library-system/library-system-arch.md); what installs it
in the studio is the [marketplace](marketplace/marketplace-canon.md).

## The contract

```text
haybale-image/                the distribution: a git repository, a pip package
├── pyproject.toml            dependencies, the entry point, the build
├── README.md                 generated; not in the wheel
└── haybale_image/            the module
    ├── __init__.py           the Library class
    ├── haybale.toml          everything that describes the library
    ├── NOTES.md              written by you; introduces README.md and OVERVIEW.md
    ├── OVERVIEW.md, QUICKREF.md, docs/   generated
    └── nodes/, types/, widgets/, …       one folder per kind of component
```

| You write | What it is | Contract |
|---|---|---|
| `haybale.toml` | name, version, label, description, tags, platforms, linked libraries, URLs, authors; read from disk, so an edit needs no reinstall | [haybale.toml](../reference/files/haybale-toml.md) |
| `pyproject.toml` | dependencies, the `haywire.libraries` entry point naming `<module>:Library`, the build | [pyproject.toml](../reference/files/pyproject-toml.md) |
| the decorator | hot reload on or off, and nothing else | [`@library`](../reference/api/library.md) |
| the class | named `Library`, in `__init__.py` | [`BaseLibrary`](../reference/api/BaseLibrary.md) |
| `register_components()` | one call per folder | [`BaseLibrary.register_components`](../reference/api/BaseLibrary.md#register_components), [`BaseLibrary.add_folder_to_registry`](../reference/api/BaseLibrary.md#add_folder_to_registry) |
| `validate()` | required by the base class | [`BaseLibrary.validate`](../reference/api/BaseLibrary.md#validate) |
| compatibility warnings | notices for graphs saved by an older version | [`BaseLibrary.compatibility_warnings`](../reference/api/BaseLibrary.md#compatibility_warnings), [`CompatibilityWarning`](../reference/api/CompatibilityWarning.md) |

Each folder goes to one registry: `nodes/` to [`NodeRegistry`](../reference/api/NodeRegistry.md),
`types/` to [`TypeRegistry`](../reference/api/TypeRegistry.md), `adapters/` to
[`AdapterRegistry`](../reference/api/AdapterRegistry.md), `widgets/` to
[`WidgetRegistry`](../reference/api/WidgetRegistry.md), `skins/` to
[`SkinRegistry`](../reference/api/SkinRegistry.md), `themes/` to
[`ThemeRegistry`](../reference/api/ThemeRegistry.md), `settings/` to
[`SettingsRegistry`](../reference/api/SettingsRegistry.md), `macros/` to
[`MacroRegistry`](../reference/api/MacroRegistry.md), `catalog/` to
[`CatalogRegistry`](../reference/api/CatalogRegistry.md); and `states/` to
[`StateRegistry`](../reference/api/StateRegistry.md), `editors/` to
[`EditorRegistry`](../reference/api/EditorRegistry.md), `panels/` to
[`PanelRegistry`](../reference/api/PanelRegistry.md), `farmhands/` to
[`FarmhandRegistry`](../reference/api/FarmhandRegistry.md). A library imports the
framework from `haywire.api` (stable: a name leaves only after a release that deprecated
it) and `haywire.api.workbench` (provisional: it may change in any minor release); every
other path under `haywire` is internal
([ADR 0084](../adr/0084-a-library-imports-the-framework-through-the-author-api.md),
[ADR 0085](../adr/0085-a-name-leaves-the-author-api-through-a-deprecation-window.md)).

## Example

```python
--8<-- "barn/haybale-example/haybale_example/__init__.py:example_library"
```

from: `Library` — registry_key: `haybale-example:library:Library`

```toml
--8<-- "barn/haybale-example/haybale_example/haybale.toml"
```

The example library registers six folders and keeps everything that describes it in
`haybale.toml`, beside `__init__.py`; its `pyproject.toml` names it with
`example = "haybale_example:Library"`. `tests/barn/test_example_library.py` checks that
the entry point loads the class, that the identity comes from `haybale.toml`, and that
the folders filled their registries.

## Rules

### Names

| Name | Form | Example |
|---|---|---|
| The distribution, `name` in `haybale.toml` | `haybale-` and words joined by hyphens | `haybale-image-tools` |
| The module | `haybale_` and words joined by underscores | `haybale_image_tools` |
| `label` | words for people | `Image Tools` |

- **`name` does not change once you share.** It prefixes the registry key of every
  component (`haybale-image-tools:node:Resize`), and saved graphs store those keys; a
  rename goes through [renaming a library](../guides/rename-library.md).
- **`hay-` is for local libraries.** [`haywire init`](../reference/cli/init.md) scaffolds a library
  named `hay-…`, which [`haywire share`](../reference/cli/share.md) refuses: rename it before you
  share it.
- **Component classes** follow [component naming](../reference/component-naming.md).

### Hot reload

- **An editable install, in the studio.** The studio watches every editable and folder
  library, whatever `@library(file_watcher=…)` says; a script or test that builds its own
  library system watches none. A wheel installed into `site-packages` is never watched.
  `file_watcher=True` asks to be watched only by a host that turns watching on without
  forcing it ([library system](../architecture/library-system/library-system-arch.md#install-types)).
- **List what you build on in `linked_libraries`**, as module names: every sibling library
  whose classes you subclass, import or subscribe to. Without it your library is outside
  that library's reload, and keeps its old classes after the library reloads.
- **A file that fails to import keeps its old class registered,** and the error goes to
  the error ledger: look there after you save.
- **An edit to `haybale.toml` reloads no module;** the next read sees it.

Every step of a reload: [hot reload](../architecture/hot-reload/hot-reload-arch.md).

### Compatibility warnings

Declare one in the version that changes something a saved graph cannot pick up by itself:
ports a node adds outside `init()`, a renamed port id, a renamed or retyped settings
field, another meaning with the same ports. The node canon's checklist says which changes
need one ([nodes](../components/nodes/node-canon.md#what-a-saved-graph-picks-up-when-you-change-a-node)).
A warning names the version the change landed in, explicitly, and the list only grows:
never remove or re-date an entry ([ADR 0005](../adr/0005-compatibility-warnings.md)). A
library that should no longer be used carries `[deprecated]` in `haybale.toml` instead,
which concerns installed libraries, not saved graphs.

### Before you share

- **Required:** `pyproject.toml` with `name`, `version`, `requires-python` and the entry
  point; `haybale.toml` inside the package with a `label`, and the `name` and `version`
  it cannot load without; `@library` with nothing but `file_watcher`. A missing or
  malformed `haybale.toml` stops that library alone, and the error names the file.
- **Recommended:** a `description`, `tags` and URLs, a `NOTES.md`, docs generated with
  [`haywire docs`](../reference/cli/docs.md), versions by SemVer. The library manager
  points out what is missing and installs the library anyway.
- **`NOTES.md` is the library's introduction:** what it is about, what it adds, how to
  start. `haywire docs` copies the page `haybale.toml` names in
  [`notes`](../reference/files/haybale-toml.md#notes) (`NOTES.md` when it names none) into
  `README.md`, after the title, and into `OVERVIEW.md`, between the description and the
  component catalog, so the Library Detail's *Overview* tab opens with it.
- **Some fields are written for you.** `version` (by publishing, or by the monorepo's
  release, then synced into `pyproject.toml`) and `origin`; the
  `[project]` fields of `pyproject.toml` that `haybale.toml` describes are generated, and
  publishing overwrites an edit to them.
- **Examples** live in the project at `examples/<haybale-name>/`, with the files they use
  under `assets/`, referred to through the Examples volume. What an example writes goes to
  `examples/<haybale-name>/outputs/`, which the project's `.gitignore` leaves out
  (`examples/*/outputs/`) and no index, share or download carries; save nodes create its
  folders. `haywire docs` lists them in
  the library's index, Component Detail shows them under each node they place, and
  preflight refuses one that places nodes of a library you do not depend on or refers to a
  file that would not travel with it. *Save as Example* in a haystack graph's menu saves a
  graph into the folder; users download the folder from the Library Detail: [the library
  index](../reference/files/library-index.md#how-a-library-ships-examples).
- **A private repository needs its subscribers' own git credentials;** say which in
  `NOTES.md`.
- **A library that does not appear:** check that its entry point is installed
  (`importlib.metadata.entry_points(group="haywire.libraries")`), then look for its load
  error in the error ledger.

Publishing it: [sharing libraries](../guides/sharing-libraries.md).
