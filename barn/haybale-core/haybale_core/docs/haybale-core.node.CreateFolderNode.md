# Create Folder

Creates a folder inside a volume, including any folders above it

Creates a folder inside a volume, including any folders above it.

A folder that already exists is left as it is. `Folder` passes `Path` on, so
the next node can use it.

The volume's own location must already exist: a volume whose drive is not
mounted is reported as an error and nothing is created. An error is also
reported when the path leads outside its volume or a file is in the way.

Save Image creates the folders it writes to; Create Folder is for a folder that
must exist before anything is written into it.

## Inlets

- **Execute** · `EXEC` — Creates the folder
- **Path** · `FOLDER_PATH` — Folder to create

## Outlets

- **Next** · `EXEC` — Runs once the folder exists
- **Folder** · `FOLDER_PATH` — The folder, now created

## Reference

- Ports: `exec` (`haywire-core:type:EXEC`), `path` (`haywire-core:type:FOLDER_PATH`), `next` (`haywire-core:type:EXEC`), `folder` (`haywire-core:type:FOLDER_PATH`)
