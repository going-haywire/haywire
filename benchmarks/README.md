# Haywire benchmark suite

A drift-tracking performance suite for node execution. Two flavours of case —
**graph** (nodes running in a real assembled graph) and **micro** (one isolated
operation) — measured the same way and logged to a commit-stamped file so you can
watch numbers move across the codebase's development.

Run it:

```
uv run python benchmarks/run.py               # all cases
uv run python benchmarks/run.py graph_loop    # only cases whose name contains "graph_loop"
```

Each run appends rows to `results/results.jsonl` and prints a table comparing each
case to its last comparable prior run. **The runner never commits** — fold the new
rows into whatever commit you were measuring.

## Why it's measured the way it is

These choices are deliberate; they're what make the recorded numbers trustworthy
enough to call a move a "regression" instead of noise.

### Min-of-N, not mean

Each case runs `N` times after warmup; we record the **minimum** per-operation
time. For deterministic CPU-bound work the fastest sample is the one with the
least scheduler/GC/background interference — i.e. closest to the true cost. Mean
and median drag in whatever else the machine was doing. We still store `median`
and `p90` as *spread* fields so a reader can tell when a row is too jittery to
trust — but the headline, and the thing drift is computed against, is `min`.

### Absolute per case, never deltas

We log each scenario as its own absolute case (`graph_loop`,
`node_execute_bare`, …) and **never** store a derived delta (e.g. "with X −
without X"). A delta is a small difference of two large noisy numbers; we watched one
such delta swing **330 → 754 → 1119 ns across three identical runs** while the
absolute per-case numbers it was derived from stayed stable to ~±2%. To compare
two scenarios, add both as cases and read them side by side in the log — each is
independently stable, so each drifts honestly.

### Stable inputs

Every graph and node a case touches is held **stable** so a moved number means the
*framework* moved, not the fixture:

- graphs are **built fresh** each run from an explicit node-key + edge list in
  [`cases.py`](cases.py) (`_LOOP_NODES` / `_LOOP_EDGES`). Same nodes, same edges,
  same loop bound every time — deterministic, but tracking the live registry so a
  node/type moving library can't silently break the load (a frozen `.haywire` file
  did exactly that when the primitive types were hoisted into the `builtin`
  library and the serialized port type keys went stale).
- nodes live in `barn/haybale-testing/haybale_testing/nodes/benchmark/` and are
  marked *DO NOT EDIT*.

If a benchmark reused a general testbed node and someone added a port to it, the
number would "drift" for a reason that has nothing to do with framework
performance — which is why the case builds an explicit, fixed topology.

### Host + dirty filtering

Absolute timings are only comparable within the same machine and from a clean
tree. So every row records `host` and `dirty`, and the drift comparison only ever
baselines against rows with the **same `host`** and **`dirty=false`**. A run from
a dirty working tree is still recorded (marked `dirty=true`) but never used as a
baseline and never masquerades as a clean, commit-attributable datapoint.

## Result schema (`results/results.jsonl`)

One JSON object per line, one line per (run × case):

| field | meaning |
|---|---|
| `timestamp` | UTC ISO-8601 of the run |
| `commit` | short hash of `HEAD` at run time |
| `dirty` | was the working tree dirty? (if so, not a valid baseline) |
| `branch` | current branch |
| `host` | machine name (only same-host rows are comparable) |
| `python` | interpreter version |
| `case` / `category` | case name and `graph` \| `micro` |
| `min` / `median` / `p90` | per-operation time; `min` is the headline, the others are spread |
| `n` | number of timed repeats |
| `unit` | `ns` per operation (one node execution for graph cases, one call for micro) |

Append-only and long-format, so tracking one case over time is a one-liner:

```
jq 'select(.case=="graph_loop" and .host=="<your-host>" and .dirty==false) | .min' \
   benchmarks/results/results.jsonl
```

## Known shifts in `graph_loop`

`graph_loop` on `MB-41545` went from ~2650 ns/op (June 2026) to ~2850–2920
(October), measured interleaved on 2026-10-28, each commit with its own
harness. Where the ~7–10% came from:

| step | share | cause |
|---|---|---|
| `214c7b38` (2026-07-01) | ~2.3% | harness, not code: the loop graph is built in code instead of loaded from `loop_bench.haywire`. Same code, saved vs code-built graph: 2667 vs 2729 ns/op. The code-built graph uses the switch's defaults (`int`) where the file had `float`, so MathOP's float result is converted per iteration; setting it back to `float` measured under 1% in `run.py`, so that is not the whole difference |
| `3d2e9fe..adaa50b`, code | ~1.5% | not attributed |
| `adaa50b..79be47e` (745 commits) | ~2.5% | not attributed; same size with either switch setting |
| `78a1b0f` (edge kinds, step 2) | ~2.7% | each field read checks for a linked value (~12 ns × 4.7 reads per node execution) |

The unattributed steps were accepted as the baseline: each is spread over many
commits and is close to the run-to-run noise (back-to-back runs of one commit
differ by up to ±2% at the minimum, ±4% across sessions). Compare commits
interleaved and side by side, never against an old row.

## Baseline resets

`node_execute_bare`, `graph_data_chain_ok`, `graph_data_chain_root_fails` and
`graph_loop_half_failing` run on `BenchDispatchNode` and `BenchControlSinkNode` since
#767, because a control node needs a control or callback inlet and outlet, which
`BenchBareNode` and `BenchSinkNode` lack. Rows of these cases in
`results/results.jsonl` recorded before that change measure the old nodes: the first
run after it reports drift against them that is not a framework change.

## Image cases (`img_*`)

The `img_*` cases time `ImageValue` storage conversions from `haybale-image` on a
fixed-seed 1080p BGR uint8 frame. `img_wrap_1080p` and `img_cpu_f32_1080p` always
run. The GPU cases (`img_gpu_up_f16_1080p`, `img_gpu_down_u8_1080p`,
`img_gpu_trip_1080p`) register only when torch imports and CUDA or MPS is
available, and `img_sr2x_540p` also needs spandrel and `HAYWIRE_BENCH_SR_MODEL`
pointing at the sha256-pinned Real-ESRGAN v2 animevideo xsx2 model. Torch is not
in the workspace lock, so run them with an overlay:

```
HAYWIRE_BENCH_SR_MODEL=/path/to/RealESRGANv2-animevideo-xsx2.pth \
  uv run --with torch --with spandrel python benchmarks/run.py img_
```

## Failure-path cases

These cases measure what a raising node costs (ADR 0066). All
use frozen nodes from `nodes/benchmark/`:

| case | what it runs |
|---|---|
| `graph_data_chain_ok` | one control node (`BenchControlSinkNode`) whose data flow is a 32-node chain of `BenchDataPassNode` plus a fan-in; every node succeeds. The root's inlet is set before each frame, so the whole chain evaluates. Measures the per-node check in the happy path |
| `graph_data_chain_root_fails` | the same topology with `BenchDataRaiseNode` as the root: the exception path, the inlets marked dirty again, and the bail |
| `graph_loop_half_failing` | a ForLoop (500 iterations) whose body's data node (`BenchLoopRaiseNode`) raises on every odd index |
| `node_execute_raises` | micro: `_execute` on a `BenchDataRaiseNode` with a dirty inlet, 2000 calls |

## Adding a case

1. If it needs a node or graph, add a **frozen** one (new file in
   `nodes/benchmark/`, or a copy under `graphs/`) — never reuse a mutable one.
2. Add a `_prepare_*()` returning a `Prepared(run, ops, repeats, warmup)` and an
   entry in `CASES` in [`cases.py`](cases.py). `ops` is how many operations one
   `run()` performs (node execs for a graph run, inner-loop count for a micro).
3. The smoke test (`tests/core/test_execution/test_benchmarks_smoke.py`) picks it
   up automatically and asserts it produces a positive number.
