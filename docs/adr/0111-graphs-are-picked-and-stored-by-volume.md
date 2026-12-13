---
name: graphs-are-picked-and-stored-by-volume
description: a haystack stores each graph as a volume path (a volume key beside the path, old files read unchanged); Load Graph, Save As and PathWidget share one volume browser; the Examples volume's location is a volumes-file entry, the project's own .haywire/volumes.toml over the machine's, changed in the Volumes editor; a project library's folder of it resolves to the library's examples_path
status: accepted
see-also: ADR-0065, ADR-0096
---

# Graphs are picked and stored by volume

**Context.**

- File nodes address a file as a volume path ([ADR 0065](0065-named-volumes-instead-of-absolute-paths.md)),
  but a haystack stored each graph relative to the project folder, Load Graph listed only
  `graphs/`, and Save As took a project-relative path typed by hand. A graph outside the
  project could not join a haystack except by an absolute path of one machine.
- `PathWidget` had a browser of its own; the graph pickers had none.
- The Examples volume (#505) was fixed at `<project>/examples`. People with several projects
  want one examples folder for all of them (#507, decision D1 a). A library of the project
  keeps its examples at its `examples_path`, which need not be that folder (decision 9 a).
- Decided with the owner on 2026-12-13 (#507, plan `workbench/plans/2026-12-13-volume-pickers.md`).

**Decision.**

- **A haystack stores a volume key beside each path.** `[[graphs]]` holds `volume` and `path`,
  the path inside that volume; `[haystack]` holds `active_volume` beside `active_graph`. A
  graph is written with the deepest volume that holds it (`volume_path_of`). Without
  `volume`, `path` is relative to the project folder or absolute: every haystack written
  before is a valid file, read unchanged, with no format version and no migration. A graph
  outside every volume keeps its absolute `path`, and its haystack row says it opens only on
  this machine.
- **An open graph keeps its absolute path.** The volume path is what is stored and what is
  picked; the editor, rename and macros keep working on the file on this machine.
- **One volume browser** (`volume_browser` in `haywire.ui.modals`, in the Author API through
  `haywire.api.workbench`) picks a file, a folder or a place to save in any volume: the volumes
  beside the folder tree of the chosen one, and a filter by path or pattern. It is a `Popup`
  like the other modals, dragged by its title bar.
  `PathWidget`'s Browse, Load Graph and Save As open it; `save_as_modal` is gone. Save as
  Example keeps its own dialog, since the library decides where an example goes, and shows
  its target as the Examples volume names it.
- **The Examples volume's location is a volumes-file entry.** A
  `[volumes."haywire-core:volume:examples"]` table holds only its `location`. The project's own
  `<project>/.haywire/volumes.toml` (local, never committed: ADR 0096) moves it for that project;
  the same table in `~/.haywire/volumes.toml`, written by hand, gives every project one folder;
  the project's wins. Without either it is `<project>/examples`. It is changed in the Volumes
  editor's Edit, which writes the project's file; its Reset drops the project's entry. Label and
  description stay built in. A change reaches every session as `VolumesChanged`, like any write
  to the volumes store. Nothing moves with it: a library whose folder is not in the new place
  offers its download again.
- **`Examples:<haybale-name>/…` of a library of the open project resolves into that library's
  `examples_path`**, wherever the volume is; every other path resolves into the volume's
  folder. The lookup goes through the DI context, as the project folder's does, and reads
  only the matching library's `haybale.toml`.

**Considered.**

- *An inline table in the `VolumePath` shape* (`graph = { volume, relative }`): the same value
  as a path port, but a second shape the reader would carry for good.
- *A format version 2 with a migration that rewrites old haystacks*: a rewrite of committed
  files for nothing the extra key does not already give.
- *A framework setting* (`volumes.examples_location`, per project or global): built first. A
  location then lived outside the volumes files, needed its own bridge to `VolumesChanged` and
  its own reading for the command line, and was changed from a button on a library's Examples
  row, which exists only when an installed library ships examples.
- *The Examples location in the machine's `volumes.toml`, keyed by project folder*: breaks when
  the project moves. *In `pyproject.toml`*: committed, but a folder is a fact of one machine.
- *Any volume per project* (the project's file adding or overriding any volume): more power,
  but every row of the Volumes editor would need a scope and its own rules for delete and
  reset. The file's format leaves room for it.
- *The volume as a select in the browser's header*: smaller, but hides where a graph can
  live, which is what the pickers are for.
- *The browser as a NiceGUI `ui.dialog` in `hui`*: built first, from `PathWidget`'s dialog. It
  needed a drag of its own beside the `Popup`'s, outside the package every other modal is in.
  A `Popup` shows behind an open `ui.dialog`, which none of its callers opens it from.
- *The library system pushing the example folders into the volume store*: a second
  registration path for one map.
