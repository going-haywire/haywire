---
name: generate_docs() cannot run in-process in the studio — it hijacks the global injector
description: The docs generator builds a second LibrarySystemService whose initialize() repoints the live app's global injector and settings registry, and it instantiates every node. Shell out instead.
type: project
---

`generate_docs()` / `generate_all_docs()` (`packages/haywire-studio/src/haywire_studio/packaging/docs/generate.py`) each call `create_library_system_service(...)`, which builds a **complete second library system**. That is fine from the CLI, where the process does nothing else. It is **not** safe to call from inside the running studio, for two independent reasons.

## 1. It repoints the live app's globals

`LibrarySystemService.initialize()` calls `set_library_system(self)` and `set_global_injector(self.injector)` (`packages/haywire-core/src/haywire/core/di/config.py:488-489`). The DI context is **module-level globals, not `ContextVar`** (see [project_di_context.md](project_di_context.md)), so there is no scoping escape — the throwaway system silently becomes the app's global system, and never gets restored.

Constructing the injector also builds a fresh `SettingsRegistry` (`config.py:144`), which is not inert: it repoints `FrameworkSettings._registry` and drains the global `_pending_global` queue (see [project_settings_registry_construction_side_effects.md](project_settings_registry_construction_side_effects.md)).

## 2. It instantiates every node

`_node_record` (`packaging/docs/extract.py`) builds each node in a throwaway `BaseGraph` via `create_node_wrapper`, because ports and settings only exist on a live instance. In-process that means constructing real node instances against the live registries — including nodes that acquire hardware in `__init__` (the visiongraph/OAK-D camera nodes are the obvious case).

The instantiation is wrapped in an `except Exception` that degrades to `ports, settings = [], []`: a node that cannot build still gets a page, without ports, and the run does not fail. The error reaches only the coverage report (`no ports, building it failed: …`).

## What to do instead

Shell out: `haywire docs --all <project_root>` as a subprocess. Total isolation, and hardware grabs die with the process. Use `--all` rather than one subprocess per library — it does the whole barn in **one** library-system load, and its root-relative filter (`generate.py:221`) naturally excludes site-packages installs and `--dev` mode's out-of-tree dev-repo libraries.

Note the boot prints freely to stdout and not all of it is ours (library `on_enable` hooks print too), so don't parse coverage results off stdout — the share wizard's design adds a `--json <path>` file sink for exactly this reason.

**If you ever do need an in-process path**, the seam already exists: `_generate_one(service, library_id, module_dir)` and `extract_library(service, library_id)` take a service and only use `service.get_library_registry()` and `service.injector.get(...)`, both of which the live `LibrarySystemService` provides. The blocker is the node instantiation above, not the plumbing.

Files:
- `packages/haywire-studio/src/haywire_studio/packaging/docs/generate.py`
- `packages/haywire-studio/src/haywire_studio/packaging/docs/extract.py`
- `packages/haywire-core/src/haywire/core/di/config.py`
