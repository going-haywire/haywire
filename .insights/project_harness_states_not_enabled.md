---
name: Harness states that read the workspace root are never enabled
description: the browser harness sets the workspace root after the library boot, so every AppState whose on_enable reads get_workspace_root() fails it there and stays unresolved; a harness route that uses one runs its on_enable itself
type: project
---

# Harness states that read the workspace root are never enabled

**Symptom:** a harness route that uses a library state fails on a `None` dependency, e.g.
`HaystackState.create_new()` with `on_enable must run before _make_graph_and_editor`,
although the state is in `ctx.app_data` and the page shows no error.

**Cause:** [tests/ui/harness/app.py](../tests/ui/harness/app.py) calls `set_workspace_root`
after `create_library_system_service`, whose boot already ran every state's `on_enable`
(`LibrarySystemService.initialize`). A state whose `on_enable` calls `get_workspace_root()`
raises there (`HaystackState`, `MarketplaceState`). The container logs the failure
(`LibraryStateContainer._wrap_hook_failure`) and the state stays unresolved for the rest of
the run. The studio sets the root first (`HaywireApp.__init__`), so it does not have this problem.
Nor does the session `library_system` fixture of the pytest process (`tests/conftest.py`): it sets
a root of its own, a session temp folder, for its boot alone (#742).

**Rule:** a harness route that needs such a state calls its `on_enable()` before using it, as
`/shell?graph=1` does for `HaystackState`. Do not move `set_workspace_root` before the boot:
`MarketplaceState.on_enable` would then, when the developer's global marketplace has
subscriptions, refresh the catalog over the network into the repo root's
`.haywire/marketplace.toml` (the harness's workspace root is the real repo root, see
[project_tests_wrote_workspace_settings.md](project_tests_wrote_workspace_settings.md)).
