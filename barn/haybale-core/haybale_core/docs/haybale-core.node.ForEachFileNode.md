# For Each File

Runs the loop body once for each file in a folder that matches the pattern

Runs the loop body once for each file in a folder that matches the pattern.

- `Pattern`: one or more file-name patterns separated by `;`, such as
  `*.png;*.jpg`. Upper and lower case are not told apart; empty matches every file.
- `Subfolders`: also go through every subfolder.
- `Limit`: only the first files, in name order; 0 takes all of them.
- `On Error`: when an iteration fails and the graph's *On Exception* setting is
  `branch`, `continue` goes on with the next file and `stop` ends the loop through
  `Stopped`. With `frame` or `run` the loop ends at the first failure, without
  `Completed` or `Stopped`.

Pattern shows as a row on the card; the others are in the properties. Promote
one to a row, or to an inlet to drive it from the graph. `Total` can be
promoted to an outlet.

Files and folders whose names start with `.` are skipped, folders reached
through a link are not entered, and a linked file pointing outside the folder
is skipped. The list of files is taken when the loop starts.

For each file the loop sets `Path`, `Subfolder` (its folder relative to `Folder`,
empty at the top), `Stem` (its name without extension), `Extension` (such as
`.png`), `Index` (from 0) and `Total`. `Path` remembers `Folder` as its base, so
Split Path gives the same `Subfolder`. When the loop ends, `Failed` lists the
files whose iteration failed. `Completed` runs when every file was gone through;
`Stopped` runs when `Break` (wired from the loop body) or `On Error` = `stop`
ended the loop early.

Resume a batch by skipping files whose result is already saved:

```text
For Each File → Path Exists? (Path = Output Path) → Missing → Save
```

A folder that cannot be listed (its volume is not defined, it does not exist,
or it is a file) is reported as an error.

## Inlets

- **Execute** · `EXEC` — Starts the loop over the folder's files
- **Break** · `EXEC` — Ends the loop early, through Stopped
- **Folder** · `FOLDER_PATH` — Folder to go through

## Config

- **Pattern** · `STRING` — File names to match, such as *.png  
    
  Separate patterns with ; as in *.png;*.jpg  
  * any characters,   
  ? one character,   
  [abc] one of a, b or c  
  Upper and lower case match alike;   
  empty matches every file
- **Progress** · `PROGRESS` — Progress bar: empty while the node is idle, else how far it is and what it is doing

## Outlets

- **Loop Body** · `EXEC` — Runs once per file
- **Path** · `FILE_PATH` — The current file
- **Subfolder** · `STRING` — The current file's folder below Folder; empty at the top
- **Stem** · `STRING` — The current file's name without extension
- **Extension** · `STRING` — The current file's extension, such as .png
- **Index** · `INT` — Position of the current file, from 0
- **Failed** · `ARRAY` — Files whose iteration failed
- **Completed** · `EXEC` — Runs when every file was gone through
- **Stopped** · `EXEC` — Runs when Break or On Error = stop ended the loop early

## Settings

- **Pattern** (listing) · default `'*'` — File names to match, such as *.png  
    
  Separate patterns with ; as in *.png;*.jpg  
  * any characters,   
  ? one character,   
  [abc] one of a, b or c  
  Upper and lower case match alike;   
  empty matches every file
- **Subfolders** (listing) · default `False` — Also list the files of every subfolder
- **Limit** (listing) · default `0` — Only the first files, in name order; 0 takes all
- **Total** (listing) · default `0` — Number of files found
- **On Error** (errors) · default `'continue'` — After a failed iteration: continue with the next one, or stop
- **Progress** (progress) · default `PROGRESS(active=False, fraction=None, label='')` — Progress bar: empty while the node is idle, else how far it is and what it is doing

## Reference

- Ports: `execute` (`haywire-core:type:EXEC`), `break_loop` (`haywire-core:type:EXEC`), `folder` (`haywire-core:type:FOLDER_PATH`), `loop_body` (`haywire-core:type:EXEC`), `path` (`haywire-core:type:FILE_PATH`), `subdir` (`haywire-core:type:STRING`), `stem` (`haywire-core:type:STRING`), `extension` (`haywire-core:type:STRING`), `index` (`haywire-core:type:INT`), `failed` (`haybale-core:type:ARRAY`), `completed` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`), `listing.pattern` (`haywire-core:type:STRING`), `progress.main` (`haywire-core:type:PROGRESS`)
- Settings: `listing.pattern`, `listing.recursive`, `listing.limit`, `listing.total`, `errors.on_error`, `progress.main`
