---
status: current
doc_template: system-reference
scope: Volumes — named per-machine roots that graphs reference as (volume key, relative) instead of absolute paths; the volumes file, keys and who owns a volume, how a library adds one, resolution and escape refusal, the path widget, the Volumes editor and the CLI
see-also:
  - ../../adr/0065-named-volumes-instead-of-absolute-paths.md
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
| Volumes file | `~/.haywire/volumes.toml`: one entry per volume on this machine, with its label, description, location and, for a library's volume, the location its library suggests. Per machine, never in a project. |
| Volume store | Reads and writes the file, safely from several threads, and tells listeners after each write; the studio turns that into [`VolumesChanged`](../../reference/api/VolumesChanged.md) in every session. |
| Volume key | `<owner>:volume:<name>`. The owner is the library that added the volume, `user` for one a person added, or `haywire-core` for the project and Examples volumes. |
| Project volume | Built in: the open project's folder, never stored, never changed. |
| Examples volume | Built in: the open project's `examples` folder, one folder per library (`<haybale-name>/`), never stored, never changed. A library's examples refer to their files through it ([the library index](../../reference/files/library-index.md#how-a-library-ships-examples)); the Library Detail downloads an installed library's examples into it ([getting a library's examples](../../reference/files/library-index.md#getting-a-librarys-examples)). Moving it per project: [#507](https://github.com/going-haywire/haywire/issues/507). |
| [`VolumePath`](../../reference/api/VolumePath.md) | The value a graph stores, carried by the [`PATH`](../../reference/api/types.md#path), [`FILE_PATH`](../../reference/api/types.md#file_path) and [`FOLDER_PATH`](../../reference/api/types.md#folder_path) types. |
| Resolution | [`volume_location`](../../reference/api/volume_location.md) and [`resolve_volume_path`](../../reference/api/resolve_volume_path.md): where a volume or a path is on this machine; [`list_volumes`](../../reference/api/list_volumes.md) lists them with their [`VolumeStatus`](../../reference/api/VolumeStatus.md). |
| [`PathWidget`](../../reference/api/PathWidget.md) | Picks a volume and a path inside it, and says where the path points here, or what is wrong. |
| Volumes editor | In `haybale-studio`, for `admin` sessions: lists the volumes, adds, changes, deletes and resets them, and answers [`RevealAddVolume`](../../reference/api/RevealAddVolume.md). |
| [`haywire volumes`](../../reference/cli/volumes.md) | The same edits from the command line, on the server. |

## Invariants

- A volume's key never changes; renaming a volume means adding a new one. Its label,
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
[0073](../../adr/0073-framework-caches-are-removable-for-fetched-files.md).
API: [`VolumePath`](../../reference/api/VolumePath.md),
[`VolumeStatus`](../../reference/api/VolumeStatus.md),
[`ensure_volume`](../../reference/api/ensure_volume.md),
[`list_volumes`](../../reference/api/list_volumes.md),
[`volume_location`](../../reference/api/volume_location.md),
[`resolve_volume_path`](../../reference/api/resolve_volume_path.md),
[`volume_name`](../../reference/api/volume_name.md),
[`VolumeError`](../../reference/api/VolumeError.md),
[`VolumesChanged`](../../reference/api/VolumesChanged.md),
[`RevealAddVolume`](../../reference/api/RevealAddVolume.md),
[`PathWidget`](../../reference/api/PathWidget.md).
CLI: [`haywire volumes`](../../reference/cli/volumes.md).
