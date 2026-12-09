# Audio status

The Device In and Device Out nodes' counters, and each audio device's health.

Reports the audio nodes' counters and the audio devices' health.

For each running Device In and Device Out: its device, its status line and its counters since
it started. Device In counts `lost` (blocks dropped because the graph ran behind), `overflow`
and `missed_ms` (input the device lost or skipped while Haywire was busy), and names its
`callback`: `C` (haywire-audiocore) or `Python`. Device Out counts
`stalls` (the graph delivered late), `late` (the device ran dry), `dropped_frames` and
`dropped_blocks`.

For each device side that is open or does not work: its health, and while it is open the
numbers the Audio Devices fold-out shows. Pass `detail=true` to add the nodes that are not
running and every device side.

## Agent Instructions

Reports live audio: each running Device In and Device Out node (node_id, device, its status line as its Diagnostics setting shows it, and its counters since it started, at every Diagnostics level: Device In lost, overflow, missed_ms, latency_ms, callback (C or Python); Device Out stalls, late, dropped_frames, dropped_blocks, queue_ms, period_frames, latency_ms, minimum_latency_ms, maximum_latency_ms, fixed, return_speed_ms_s, raised), and each device side that is open or does not work (state, reason, and while open its sample rate, channels, period, latency, dropouts, missed input and, for an input, its callback). Counters only grow while a node runs: call it before and after a run to compare. detail=true adds the nodes not running and every device side. Read-only.

## Reference

- input_schema: `{'type': 'object', 'properties': {'detail': {'type': 'boolean', 'default': False}}, 'required': []}`
- annotations: `{'read_only_hint': True, 'destructive_hint': False, 'idempotent_hint': False, 'open_world_hint': False}`
