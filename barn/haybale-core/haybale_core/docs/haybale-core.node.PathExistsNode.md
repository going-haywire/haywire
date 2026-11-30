# Path Exists?

Continues on Exists or Missing, depending on whether a file or folder is there

Continues on `Exists` or `Missing`, depending on whether a file or folder is there.

Any file or folder at the path counts as there. A path that cannot be found on
this machine at all, because its volume is not defined or the path leads outside
its volume, is reported as an error.

Resume a batch by skipping files whose result is already saved:

```
For Each File → Path Exists? (Path = Output Path) → Missing → Save
```

## Inlets

- **Execute** · `EXEC` — Checks the path
- **Path** · `PATH` — File or folder to look for

## Outlets

- **Exists** · `EXEC` — Runs when it is there
- **Missing** · `EXEC` — Runs when it is not there

## Reference

- Key: `haybale-core:node:PathExistsNode` · kind: node · class: `PathExistsNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `path` (`haywire-core:type:PATH`), `exists` (`haywire-core:type:EXEC`), `missing` (`haywire-core:type:EXEC`)
