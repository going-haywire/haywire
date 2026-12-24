# NiceGUI tasks of another event loop (haywire#599)

`foreign_loop_probe.py` is a pytest plugin that records the NiceGUI background tasks of
another event loop: each one created, with the test and the stack, and each one still
pending after a test's teardown. NiceGUI 3.18 and 4.0 end a user simulation by waiting for
every task in their global set. A task of another loop that never finishes made three
teardowns of `test_graph_editor_levels.py` hang to the 120 s timeout in one `floors` run
(#599). NiceGUI 4.1 skips such tasks (zauberzeug/nicegui#6509), and core requires 4.1.

Use it if a teardown hangs again with `The future belongs to a different loop` in its log.
The plugin finds which test makes the task.

## Running

```sh
OUT=$(mktemp -d)/probe
FOREIGN_LOOP_OUT=$OUT PYTHONPATH=workbench/playground/foreign-loop-tasks \
  uv run pytest -m "not browser and not perf" -n 4 --dist worksteal -q -p foreign_loop_probe
cat $OUT.create.* $OUT.left.* 2>/dev/null   # empty on a clean run
```

Each worker writes its own files (`<out>.create.gw0`, `<out>.left.gw0`, ...), one JSON
object per line.

## Results, 2026-12-24

No run hung, and the probe recorded nothing: no test created a task on another loop or
left one behind.

| Code | NiceGUI | Runs |
|---|---|---|
| master 5f0f6e773 | 4.2.0 | 2 of the selection |
| master 5f0f6e773 | 4.0.0 | 13 of the selection, 1 of the whole tier |
| master 5f0f6e773 | 3.18.0 | 1 of the selection |
| aa55ed1 (the failing run's head) | 3.18.0 | 1 of the selection, 1 of the whole tier |

The selection is `tests/graph_editor`, `tests/studio` and `tests/farmhand`, without the
browser and perf tests (1189 tests). The whole tier is every test except those, as
`floors` runs it. All runs used `-n 4 --dist worksteal`.
