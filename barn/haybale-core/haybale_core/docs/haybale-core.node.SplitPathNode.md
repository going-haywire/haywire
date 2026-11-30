# Split Path

Splits a path into its volume, base, subfolder, stem and extension

Splits a path into its volume, base, subfolder, stem and extension.

A path is read as

```text
<volume>/<base>/<sub>/<stem><ext>
```

`<base>` is the folder a path was listed from: List Files and For Each File
give every path their `Folder` as its base. `<sub>` is the rest of the folder
below it, empty unless `Subfolders` was on. A path typed in by hand has no
base, so `<sub>` is its whole folder.

| Outlet | Kind | Holds |
|---|---|---|
| `Volume` | path | `<volume>` |
| `Base` | path | `<volume>/<base>` |
| `Parent` | path | `<volume>/<base>/<sub>` |
| `Basefolder` | text | `<base>` |
| `Subfolder` | text | `<sub>` |
| `Folder` | text | `<base>/<sub>` |
| `Stem` | text | `<stem>` |
| `Extension` | text | `<ext>`, such as `.png`; empty when there is none |
| `Name` | text | `<stem><ext>` |
| `Base on Disk` | text | where `<volume>/<base>` is on this machine |
| `Parent on Disk` | text | where `<volume>/<base>/<sub>` is on this machine |
| `Path on Disk` | text | where the file is on this machine |

A new node shows `Folder`, `Stem` and `Extension`; show the others from the
Ports panel. Only connected outlets are worked out; connecting one makes the
node run again. The `on Disk` outlets
differ between machines, and are empty when the volume is not defined here.
Nothing is read from disk.

Rebuild a listed file in another folder, keeping its subfolders:

```text
For Each File.Path → Split Path
Split Path.Subfolder → Output Path.Subfolder
Split Path.Stem      → Output Path.Stem        Suffix = "_x4"
Split Path.Extension → Output Path.Extension
```

## Inlets

- **Path** · `PATH` — Path to split

## Outlets

- **Folder** · `STRING` — <base>/<sub>, inside the volume
- **Stem** · `STRING` — <stem>, the file name without extension
- **Extension** · `STRING` — <ext>, with the dot

## Reference

- Key: `haybale-core:node:SplitPathNode` · kind: node · class: `SplitPathNode`
- Ports: `path` (`haywire-core:type:PATH`), `folder` (`haywire-core:type:STRING`), `stem` (`haywire-core:type:STRING`), `extension` (`haywire-core:type:STRING`)
