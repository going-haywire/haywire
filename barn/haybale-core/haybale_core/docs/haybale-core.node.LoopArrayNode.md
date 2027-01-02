# Loop Array

Runs the loop body once for each item of an array

Runs the loop body once for each item of an array.

Wire any array into `Array`: `Item` takes the type of its items, so a list of
file paths gives a file path, a list of numbers a number. For each item the loop
sets `Item`, `Index` (from 0) and `Total`.

- `On Error`: when an iteration fails and the graph's *On Exception* setting is
  `branch`, `continue` goes on with the next item and `stop` ends the loop through
  `Stopped`. With `frame` or `run` the loop ends at the first failure, without
  `Completed` or `Stopped`.

When the loop ends, `Failed` lists the items whose iteration failed. `Completed`
runs when every item was gone through, also at once for an empty array;
`Stopped` runs when `Break` (wired from the loop body) or `On Error` = `stop`
ended the loop early. The array is read when the loop starts.

```text
List Files → Loop Array (Array = Files) → Load Image → Save Image
```

## Inlets

- **Execute** · `EXEC` — Starts the loop over the array
- **Break** · `EXEC` — Ends the loop early, through Stopped
- **Array** · `ADD` — The items to go through

## Config

- **Progress** · `PROGRESS` — Progress bar: empty while the node is idle, else how far it is and what it is doing

## Outlets

- **Item** · `ADD` — The current item
- **Failed** · `ADD` — Items whose iteration failed
- **Loop Body** · `EXEC` — Runs once per item
- **Index** · `INT` — Position of the current item, from 0
- **Total** · `INT` — Number of items
- **Completed** · `EXEC` — Runs when every item was gone through
- **Stopped** · `EXEC` — Runs when Break or On Error = stop ended the loop early

## Settings

- **On Error** (errors) · default `'continue'` — After a failed iteration: continue with the next one, or stop
- **Progress** (progress) · default `PROGRESS(active=False, fraction=None, label='')` — Progress bar: empty while the node is idle, else how far it is and what it is doing

## Reference

- Ports: `execute` (`haywire-core:type:EXEC`), `break_loop` (`haywire-core:type:EXEC`), `array` (`haywire-core:type:ADD`), `item` (`haywire-core:type:ADD`), `failed` (`haywire-core:type:ADD`), `loop_body` (`haywire-core:type:EXEC`), `index` (`haywire-core:type:INT`), `total` (`haywire-core:type:INT`), `completed` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`), `progress.main` (`haywire-core:type:PROGRESS`)
- Settings: `errors.on_error`, `progress.main`
