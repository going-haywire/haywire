# Volume pickers: graphs and files by volume, one picker (#507)

Issue: https://github.com/going-haywire/haywire/issues/507 · Branch: `feat/volume-pickers` ·
Context: #505 / PR #511 (Examples volume, Save as Example), the decisions D1 a and 9 a in the
issue's comment.

Status: **done 2026-12-13, PR #514; decided 1 a (Save as Example: a) · 2 a · 3 a, then 5 a, 4 c,
6 a · 4 a · 5 a.** Both test tiers green; live check rounds 1 to 5 passed (each round's failures
fixed and checked again in the next). Follow-up: file info and previews in the browser, #515.

The browser after round 2, decided with the owner (1a 2a 3a 4a): the selected volume and the
selected tree node are marked in accent; a chosen folder stays selected; the dialog is dragged
by its title; a line under the title says what it picks, and the filter's placeholder too; the
tree's empty text names what was looked for, the search and the volume, and a caller can set it
(`empty_text`); the filter text stays across volumes; the selection shows its folder small and
its name large; the volume list and the tree share one height; tree lines in a dialog use
`--hw-border-strong`. The worker-thread read and its spinner moved into the shared folder tree
(`hui.draw_folder_tree`), so the Files editor reads the project off the event loop too, and both
load deeper folders in a worker thread. After round 3: the filter matches the path inside the
volume, and patterns as in a `.gitignore` (`*.png`, `*/results/*.png`, `/top/*`); the volume
list starts level with the filter. Decided after round 3 (a): the browser is a `Popup` in
`haywire.ui.modals`, dragged by its title bar like the other modals, exported through
`haywire.api.workbench`; `hui.volume_browser` is gone. The API reference now lists `volume_browser` and
`folder_tree` (the generator skipped a function named like its module). Round 4 found two Popup bugs that
every modal had: Escape was lost when a menu opened the popup, and a drag made the backdrop
click-through at the next redraw; both fixed in core's `Popup`.

Changed after the first build (2026-12-13, with the owner): the Examples volume's location is
no setting. It is a `[volumes."haywire-core:volume:examples"]` entry holding only `location`, in
the project's own `.haywire/volumes.toml` (over the same entry in `~/.haywire/volumes.toml`, by
hand, for every project), changed only in the Volumes editor's Edit and Reset. Nothing moves with
it: a library whose folder is not there offers its download again. The button on the Library
Detail's Examples row and `VolumeSettings` are gone.

Left out, judged with the owner: a warning for Save As into an installed library's folder of the
Examples volume (the Update already warns); listing project libraries inside a pointed-elsewhere
Examples volume (they live in the Project volume).

Save as Example keeps its own dialog (the library decides where an example goes) and shows its
target as a volume path (`Examples:haybale-image/blur.haywire`). Saving into
`Examples:<haybale-name>/` through Save As lands in the same folder by 9 a, and the save already
runs the example check there.

## What is there today

| Part | Today | Source |
|---|---|---|
| Haystack file | `[[graphs]] path = "graphs/foo.haywire"`, relative to the project; a graph outside it falls back to an absolute path (this machine only). `active_graph` the same. | [persistence.py:96-157](../../barn/haybale-haystack/haybale_haystack/persistence.py#L96) |
| Load Graph | A searchable flat list of the `.haywire` files under `graphs/` only. | [haystack_state.py:678](../../barn/haybale-haystack/haybale_haystack/states/haystack_state.py#L678), [haystack_editor.py:1006](../../barn/haybale-haystack/haybale_haystack/editors/haystack_editor.py#L1006) |
| Save As | `save_as_modal`: a project-relative path typed by hand behind a fixed project prefix; overwrite confirm. Its only caller is the graph Save As. | [graph_save_as.py](../../barn/haybale-graph-editor/haybale_graph_editor/editors/graph_save_as.py), [save_as_modal.py](../../packages/haywire-core/src/haywire/ui/modals/save_as_modal.py) |
| File nodes | `PathWidget`: an inline row (volume select, relative path field, Browse) plus its own 480 px dialog with a `folder_tree` of one volume; modes `file`, `folder`, `save`. | [path_widget.py](../../packages/haywire-core/src/haywire/barn/builtin/widgets/path_widget.py) |
| Examples volume | Built in, fixed at `<project>/examples`. | [store.py:432](../../packages/haywire-core/src/haywire/core/volumes/store.py#L432) |
| A project library's examples | At its `examples_path` (default `examples/<name>/`); the factory's listing already uses it, the Examples volume's resolution does not. | [factory.py:445](../../packages/haywire-core/src/haywire/core/node/factory.py#L445), [examples.py:101](../../packages/haywire-core/src/haywire/core/library/examples.py#L101) |

What stays: `GraphEntry.path` stays an absolute `Path` for the session (open graphs, rename,
macros, `get_by_path` all key on it). A `VolumePath` is what is **stored** and **picked**; the
conversion happens at the haystack file and at the pickers. That keeps the change at its
edges, and nothing in the graph editor's runtime moves.

## Decisions for the owner

### 1. The picker (one, shared by PathWidget, Load Graph, Save As)

- **a. One volume browser dialog, volumes beside the tree** (recommended). A dialog of
  about 640 px: on the left the volumes (label, owner, a warning mark for a missing
  folder); on the right the folder tree of the chosen one with a filter field (file names,
  recursive, the default excluded folders left out); below, the picked path as
  `Examples:haybale-image/blur.haywire` and where it points here; in save mode a name field
  with the suffix. PathWidget keeps its inline row and opens this dialog from *Browse*.
  Load Graph opens it in file mode for `.haywire` at `Project:graphs/`, open graphs shown
  greyed; Save As opens it in save mode at the graph's folder (or `Project:graphs/`), with
  today's overwrite confirm. `save_as_modal` retires (no other caller).
- **b. The same dialog with the volume as a select in its header**, 480 px as today. Less
  change, but the volumes are hidden behind a select, and where a graph can live is the
  point of the issue.
- **c. No shared dialog**: a volume select added to Save As, a volume column in Load
  Graph's list, PathWidget unchanged. Does not meet "one picker, redesigned".

```
┌ Load Graph ───────────────────────────────────────────────────┐
│ Volumes          │ [filter ……………………]                         │
│ ▸ Project        │ ▾ graphs                                    │
│   Examples       │     camera.haywire                          │
│   Models (h-mod) │     mixer.haywire   (open)                  │
│ ⚠ Scans (user)   │ ▸ sketches                                  │
│──────────────────┴─────────────────────────────────────────────│
│ Project:graphs/camera.haywire   → /Users/…/proj/graphs/cam…    │
│                                         [Cancel]  [Open]       │
└────────────────────────────────────────────────────────────────┘
```

Recommendation: **a**. It shows every place a graph or file can live at once, and the
same dialog serves all three callers.

### 2. The haystack file and the old ones

- **a. A `volume` key beside `path`** (recommended): `path` becomes the path inside the
  volume; a missing `volume` means the project volume, as `VolumePath.from_dict` already
  reads it. Every existing haystack is a valid file of the new form, no migration, no
  version field. `active_graph` gets `active_volume` the same way. An old absolute `path`
  with no `volume` still loads as an absolute path; on the next save it is written as a
  volume path when it is inside a volume, else kept absolute and its row says
  "outside every volume: this machine only".

  ```toml
  [[graphs]]
  volume  = "haywire-core:volume:examples"
  path    = "haybale-image/blur.haywire"
  execute = false
  ```

- **b. An inline table in the `VolumePath.to_dict` shape**: `graph = { volume = "…",
  relative = "…" }`, legacy `path` read as before. Same value as a graph's path port, but
  two shapes in the reader for good.
- **c. A format version 2 with a migration** that rewrites each old file on load. Explicit,
  but a rewrite of files people commit, for no gain over a.

Recommendation: **a**. Old files are already new files.

### 3. Where the Examples location is kept (D1 a)

- **a. A framework setting, `VolumeSettings.examples_location`** (namespace `volumes`,
  recommended): empty means `<project>/examples`; a relative path resolves against the
  project. The workspace tier (`<project>/.haywire/settings.json`, local since ADR 0096)
  makes it per project; the global tier (`~/.haywire/settings.json`) gives the "one central
  folder for every project" of D1 a with no extra code. *Change…* in the Library Overview's
  Examples section writes the workspace tier. A change of the setting tells the volume
  store's listeners, so `VolumesChanged` reaches every session as for any volume edit.
- **b. A table in `~/.haywire/volumes.toml` keyed by the project folder.** Keeps every
  location in the volumes file, but breaks when the project folder moves, and "every
  project" needs a second key.
- **c. `[tool.haywire] examples` in `pyproject.toml`.** Committed and shared, but a location
  is a fact of one machine.

Recommendation: **a**. It is per project, per machine, and the tiers already give the
all-projects case. Risk to settle in implementation: `haywire volumes` and the example
download must read the setting with no studio running (the settings file read directly).

### 4. How the Examples volume finds a project library's folder (9 a)

9 a is decided; this is the mechanism. Resolution of `Examples:<haybale-name>/…` for a
library of the open project must reach that library's `examples_path`.

- **a. `resolve_volume_path` asks for the project's example folders through the DI context**,
  lazily, as `_built_in_entries` already gets the workspace root
  ([store.py:434](../../packages/haywire-core/src/haywire/core/volumes/store.py#L434)):
  `{haybale-name: folder}` from `example_targets`, cached until the library registry
  changes (recommended). Applied whether the volume is moved or not, so a library with
  its own `examples_path` resolves right in the default layout too.
- **b. The library system pushes the map into the volume store** on every library
  refresh (a setter, as `set_volume_store`). No lookup at resolution, but a second
  registration path for one map.
- **c. A resolver hook a library registers.** General, and nothing else needs it.

Recommendation: **a**. It follows the one path the volume store already takes into the
context, and adds no registration.

### 5. New public names

- `volume_path_of(path: Path) -> VolumePath | None` in `haywire.core.volumes`: the most
  specific volume that holds an absolute path (so `<project>/examples/x` is the Examples
  volume, not the project), `None` outside every volume. Used by the haystack writer and
  the pickers.
- `volume_browser(...)` in `haywire.ui.elements`: the dialog of decision 1 (mode `file`,
  `folder`, `save`; extensions; start path; `disabled` paths; `on_pick(VolumePath)`).
- `VolumeSettings` with `examples_location` (decision 3).

Options: **a.** these names (recommended); **b.** other names, given by the owner.

Recommended: 1 a · 2 a · 3 a · 4 a · 5 a

## Plan (after the decisions; written for the recommendations)

Each step: a test first or with it, run, then the next (CS-V; `tests/README.md`).

1. **`volume_path_of`** in `core/volumes/resolve.py`, exported; tests: project, Examples
   inside the project (most specific wins), a library volume, outside every volume, a
   missing folder.
2. **Examples location**: `VolumeSettings.examples_location`; `_built_in_entries` resolves
   it; a settings change notifies the store's listeners; the CLI path reads the settings
   file. Tests: default, relative, absolute, global vs workspace tier, `VolumesChanged`.
3. **9 a resolution**: the project's `{haybale-name: examples folder}` through the context,
   cached; `resolve_volume_path` and `list_volumes` unchanged for every other volume. Make
   `example_download` and the factory's `_examples_of` use the same rule, so the listing
   and resolution cannot disagree. Tests: a project library with a custom `examples_path`,
   a moved volume, an installed library's folder.
4. **Haystack file**: `dump_haystack` writes `volume` + `path` via `volume_path_of`;
   `load_haystack` reads both forms (legacy relative, legacy absolute). Tests with an old
   file verbatim from master, a round trip per volume, an entry outside every volume, a
   graph whose volume is missing here (skipped with a warning, as a missing file is today).
5. **`volume_browser`** element (decision 1), from `PathWidget`'s dialog code, with the
   volume list and filter. Tests with the NiceGUI `User` fixture: pick a file, a folder,
   save with a name, a missing volume, the filter, a disabled entry.
6. **PathWidget** opens `volume_browser`; its inline row stays. Existing widget tests stay
   green; `haybale-audio` and `haybale-example` callers unchanged.
7. **Load Graph** and **Save As** open `volume_browser`; `HaystackState.list_graph_files`
   goes (the browser lists); `save_as_modal` is removed with its tests; overwrite confirm
   kept. Haystack rows show `Label:path`; Save as Example shows its target the same way. Save As into an installed library's folder of the
   Examples volume warns that an update of the examples replaces it.
8. **Library Overview, Examples section**: *Change…* writes the workspace tier, *Reset*
   drops it; shows where the volume points.
9. **Docs**: `volumes-arch.md` (Examples volume row, 9 a rule, the setting), the haystack
   file format (haybale-haystack docs / `persistence.py` docstring), `PathWidget` and the
   browser, `library-index.md` (getting examples into a moved volume), glossary if a term
   is new; an ADR for decisions 2–4 (`domain-modeling` skill).
10. **Live check** in the studio (`python3 dev/scripts/studio.py start`): load an old
    haystack, open a graph from Examples, Save As into a user volume, move the Examples
    volume and reload, a File node's Browse.
11. Mark the slice done: tick this plan's status and the issue's checklist.

## Out of scope

- Macros addressed by volume (they open by absolute path, as today).
- Moving `GraphEntry.path` itself to a `VolumePath`.
- Searching every volume at once for graphs (a models volume can hold millions of files).
