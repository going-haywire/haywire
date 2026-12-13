---
name: graphs-are-picked-and-stored-by-volume
description: a haystack stores each graph as a volume path (a volume key beside the path, old files read unchanged); Load Graph, Save As and PathWidget share one volume browser; the Examples volume moves by the setting volumes.examples_location, and a project library's folder of it resolves to the library's examples_path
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
- **One volume browser** (`hui.volume_browser`) picks a file, a folder or a place to save in
  any volume: the volumes beside the folder tree of the chosen one, and a filter by name.
  `PathWidget`'s Browse, Load Graph and Save As open it; `save_as_modal` is gone. Save as
  Example keeps its own dialog, since the library decides where an example goes, and shows
  its target as the Examples volume names it.
- **The Examples volume moves by a setting**, `volumes.examples_location`
  (`VolumeSettings`): empty is `<project>/examples`, a relative path starts at the project.
  The project's settings move it for one project, `~/.haywire/settings.json` for every
  project. The Library Detail's Examples row moves it for the project. A change reaches every
  session as `VolumesChanged`. With no settings registry (`haywire volumes`), the two
  settings files are read directly.
- **`Examples:<haybale-name>/…` of a library of the open project resolves into that library's
  `examples_path`**, wherever the volume is; every other path resolves into the volume's
  folder. The lookup goes through the DI context, as the project folder's does, and reads
  only the matching library's `haybale.toml`.

**Considered.**

- *An inline table in the `VolumePath` shape* (`graph = { volume, relative }`): the same value
  as a path port, but a second shape the reader would carry for good.
- *A format version 2 with a migration that rewrites old haystacks*: a rewrite of committed
  files for nothing the extra key does not already give.
- *The Examples location in `volumes.toml`, keyed by project folder*: breaks when the
  project moves, and "every project" needs a second key. *In `pyproject.toml`*: committed,
  but a folder is a fact of one machine.
- *The volume as a select in the browser's header*: smaller, but hides where a graph can
  live, which is what the pickers are for.
- *The library system pushing the example folders into the volume store*: a second
  registration path for one map.
