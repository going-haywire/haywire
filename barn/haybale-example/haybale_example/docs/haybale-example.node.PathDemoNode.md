# Path Demo

Picks files and folders inside volumes and shows where they are on this machine.

Picks files and folders inside volumes and shows where they are on this machine.

Each inlet stores a volume and a path inside it, never an absolute path, so
the graph works on any machine that has the same volumes. Each `… resolved`
outlet gives the absolute path on this machine, or nothing when the path
cannot be resolved; `problems` says why, one line per inlet.

- `Path`: any file or folder.
- `File`: an existing file.
- `Image`: a file, with the browser showing only PNG and JPEG files.
- `Folder`: a folder.
- `Save to`: a folder plus a file name typed in the browser.

Volumes are added and moved in the Volumes editor.

## Inlets

- **Path** · `PATH` — A file or a folder
- **File** · `FILE_PATH` — An existing file
- **Image** · `FILE_PATH` — A PNG or JPEG file
- **Folder** · `FOLDER_PATH` — A folder
- **Save to** · `FILE_PATH` — A file to save to; it need not exist yet

## Outlets

- **Path resolved** · `STRING` — Where Path is on this machine
- **File resolved** · `STRING` — Where File is on this machine
- **Image resolved** · `STRING` — Where Image is on this machine
- **Folder resolved** · `STRING` — Where Folder is on this machine
- **Save to resolved** · `STRING` — Where Save to is on this machine
- **Problems** · `STRING` — Why an inlet could not be resolved, one line each

## Reference

- Key: `haybale-example:node:PathDemoNode` · kind: node · class: `PathDemoNode`
- Ports: `path` (`haywire-core:type:PATH`), `file` (`haywire-core:type:FILE_PATH`), `image` (`haywire-core:type:FILE_PATH`), `folder` (`haywire-core:type:FOLDER_PATH`), `save_to` (`haywire-core:type:FILE_PATH`), `path_resolved` (`haywire-core:type:STRING`), `file_resolved` (`haywire-core:type:STRING`), `image_resolved` (`haywire-core:type:STRING`), `folder_resolved` (`haywire-core:type:STRING`), `save_to_resolved` (`haywire-core:type:STRING`), `problems` (`haywire-core:type:STRING`)
