# Tick Emit

Emits tick callbacks at a configurable framerate

Emits tick callbacks at a configurable framerate from an internal thread.

Wire from BeginPlayEventNode to start ticking. Connect TickEventNodes via
the callback inlet to receive ticks.

Inputs:
    start: Begin emitting ticks
    stop: Stop emitting ticks
    target_fps: Target frames per second (default 60)
    callback_names: Callback edge inlet for connected TickEventNodes

Outputs:
    started: Control flow after tick thread starts
    stopped: Control flow after tick thread stops

Tick Events set to Pooled share the ticks: the next free one runs each tick, and
Backlog Size ticks wait while all are busy (When Full decides the rest).

## Inlets

- **Start** · `EXEC` — Signal for controlling execution flow between nodes
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Target FPS** · `FLOAT` — Targeted Frames per second - needs a start signal to be applied
- **Trigger** · `POOLED` — Multi-source aggregation

## Outlets

- **Started** · `EXEC` — Signal for controlling execution flow between nodes
- **Stopped** · `EXEC` — Signal for controlling execution flow between nodes

## Settings

- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.

## Reference

- Key: `haybale-core:node:TickEmitNode` · kind: node · class: `TickEmitNode`
- Ports: `start` (`haywire-core:type:EXEC`), `stop` (`haywire-core:type:EXEC`), `target_fps` (`haywire-core:type:FLOAT`), `callback_names` (`haybale-core:type:POOLED`), `started` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`)
- Settings: `backlog.size`, `backlog.full`
