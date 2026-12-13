---
status: current
doc_template: system-reference
scope: Volumes — named per-machine roots that graphs reference as (volume key, relative) instead of absolute paths; the volumes file, keys and who owns a volume, how a library adds one, resolution and escape refusal, the Examples volume's location, the volume browser and the path widget, haystacks by volume, the Volumes editor and the CLI
see-also:
  - ../../adr/0065-named-volumes-instead-of-absolute-paths.md
  - ../../adr/0111-graphs-are-picked-and-stored-by-volume.md
  - ../settings/settings-arch.md
  - ../../components/states/state-canon.md
  - ../../reference/glossary.md
---

# Volumes — Architecture

A **volume** is a named root folder. A graph never stores an absolute path: it stores a
[`VolumePath`](../../reference/api/VolumePath.md), the pair *(volume key, relative path)*,
and each machine says where each volume lives. The same graph then runs on another machine
once that machine has the volume: a models folder on an external drive, a scanner's share,
the project itself ([ADR 0065](../../adr/0065-named-volumes-instead-of-absolute-paths.md)).

## Parts

| Part | Responsibility |
|---|---|
| Volumes file | `~/.haywire/volumes.toml`: one entry per volume on this machine, with its label, description, location and, for a library's volume, the location its library suggests. Per machine, never in a project. A project's own `.haywire/volumes.toml` (local, never committed) holds only its Examples volume's location. |
| Volume store | Reads and writes the file, safely from several threads, and tells listeners after each write; the studio turns that into [`VolumesChanged`](../../reference/api/VolumesChanged.md) in every session. |
| Volume key | `<owner>:volume:<name>`. The owner is the library that added the volume, `user` for one a person added, or `haywire-core` for the project and Examples volumes. |
| Project volume | Built in: the open project's folder, never stored, never changed. |
| Examples volume | Built in, one folder per library (`<haybale-name>/`): the open project's `examples` folder, unless a `[volumes."haywire-core:volume:examples"]` table with only a `location` says otherwise. The project's own volumes file, written by the Volumes editor's Edit and dropped by its Reset, wins over the machine's, written by hand for every project. Its label and description never change. `<haybale-name>/` of a library of the open project resolves into that library's `examples_path`, wherever the volume is. A library's examples refer to their files through it ([the library index](../../reference/files/library-index.md#how-a-library-ships-examples)); the Library Detail downloads an installed library's examples into it ([getting a library's examples](../../reference/files/library-index.md#getting-a-librarys-examples)). |
| [`VolumePath`](../../reference/api/VolumePath.md) | The value a graph stores, carried by the [`PATH`](../../reference/api/types.md#path), [`FILE_PATH`](../../reference/api/types.md#file_path) and [`FOLDER_PATH`](../../reference/api/types.md#folder_path) types. |
| Resolution | [`volume_location`](../../reference/api/volume_location.md) and [`resolve_volume_path`](../../reference/api/resolve_volume_path.md): where a volume or a path is on this machine; [`volume_path_of`](../../reference/api/volume_path_of.md) the other way, the deepest volume that holds an absolute path; [`list_volumes`](../../reference/api/list_volumes.md) lists them with their [`VolumeStatus`](../../reference/api/VolumeStatus.md). |
| Volume browser | `volume_browser` (`haywire.ui.modals`, in the Author API through `haywire.api.workbench`): the one modal that picks a file, a folder or a place to save inside any volume, the volumes beside the folder tree of the chosen one, with a filter: text a path inside the volume contains, or a pattern as in a `.gitignore` (`*.png`, `*/results/*.png`; a leading `/` holds it to the top of the volume). A line under its title says what it picks (*A .haywire file*, *A folder*). A click selects; below, the selection's folder (as a volume path, then on this machine) and its name, large; *Open*, *Select* or *Save* picks it. The filter's text stays when another volume is chosen, which is then searched. Folders are read in a worker thread, two levels at a time, with a spinner meanwhile; the filter searches a bounded number of folders and says when it stopped early. An empty list says what was looked for, where (`empty_text` lets the caller say it). A volume whose folder is missing is listed greyed. A `Popup` like the other modals, dragged by its title bar. |
| [`PathWidget`](../../reference/api/PathWidget.md) | Picks a volume and a path inside it, typed or with the volume browser, and says where the path points here, or what is wrong. |
| Haystacks | A haystack stores each graph as a volume key beside its path ([ADR 0111](../../adr/0111-graphs-are-picked-and-stored-by-volume.md)); Load Graph and Save As pick with the volume browser. A graph outside every volume keeps an absolute path and opens only on this machine. |
| Volumes editor | In `haybale-studio`, for `admin` sessions: lists the volumes, adds, changes, deletes and resets them, and answers [`RevealAddVolume`](../../reference/api/RevealAddVolume.md). The Examples volume's Edit changes only its location, for the open project. |
| [`haywire volumes`](../../reference/cli/volumes.md) | The same edits from the command line, on the server. |

## Invariants

- A volume's key never changes; renaming a volume means adding a new one. Pointing the
  Examples volume elsewhere changes where its key resolves, never the key a graph stores,
  and moves no file: a library whose folder is not there offers its download again. Its label,
  description and location can change.
- A library adds its own volume with [`ensure_volume`](../../reference/api/ensure_volume.md)
  from its AppState's [`on_enable`](../../reference/api/LibraryState.md#on_enable). It adds the entry only when the key is absent, records the
  suggested location every time, and never changes a volume the user has set. A library's
  volume cannot be deleted, only reset to its suggested location, and stays in the file
  when the library is uninstalled.
- A library never adds a user volume. It asks the user with `RevealAddVolume`, and the user
  makes it in the Volumes editor, or nothing happens.
- Resolution never creates a folder, and a volume whose folder is missing (an unplugged
  drive) still resolves.
- A volume path never leaves its volume: a `..` segment, an absolute path, or a symlink
  inside the volume that leads outside it is refused with a
  [`VolumeError`](../../reference/api/VolumeError.md). A root that is itself a symlink is
  used as configured.
- A value whose volume is not on this machine keeps its key, so the graph still opens; the
  path widget names the missing volume.
- The volumes file is not a setting: settings travel with a workspace, volumes stay with the
  machine. A write from another process (the CLI) reaches an open editor on its next redraw.

## Links

Decisions: [0065](../../adr/0065-named-volumes-instead-of-absolute-paths.md),
[0068](../../adr/0068-the-hugging-face-cache-is-a-volume.md),
[0073](../../adr/0073-framework-caches-are-removable-for-fetched-files.md),
[0111](../../adr/0111-graphs-are-picked-and-stored-by-volume.md).
API: [`VolumePath`](../../reference/api/VolumePath.md),
[`VolumeStatus`](../../reference/api/VolumeStatus.md),
[`ensure_volume`](../../reference/api/ensure_volume.md),
[`list_volumes`](../../reference/api/list_volumes.md),
[`volume_location`](../../reference/api/volume_location.md),
[`resolve_volume_path`](../../reference/api/resolve_volume_path.md),
[`volume_path_of`](../../reference/api/volume_path_of.md),
[`volume_name`](../../reference/api/volume_name.md),
[`VolumeError`](../../reference/api/VolumeError.md),
[`VolumesChanged`](../../reference/api/VolumesChanged.md),
[`RevealAddVolume`](../../reference/api/RevealAddVolume.md),
[`PathWidget`](../../reference/api/PathWidget.md).
CLI: [`haywire volumes`](../../reference/cli/volumes.md).
