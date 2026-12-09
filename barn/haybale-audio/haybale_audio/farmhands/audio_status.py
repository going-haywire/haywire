"""haybale-audio_status: the Device In and Device Out nodes' counters, and each device's health."""

from __future__ import annotations

from typing import Any

from haybale_audio.io.lines import InputLine
from haybale_audio.manager.badge import AudioDeviceBadge
from haybale_audio.manager.monitor import side_numbers
from haybale_audio.states.devices_state import KINDS, AudioDevicesState
from haywire.api.workbench import AccessTier, Farmhand, FarmhandContext, ToolAnnotations, farmhand

_NODE = {"input": "Device In", "output": "Device Out"}
_BAG = {"input": "recording", "output": "output"}


def node_row(badge: AudioDeviceBadge, detail: bool) -> dict[str, Any] | None:
    """Return one Device In's or Device Out's row; ``None`` for one not running, unless ``detail``."""
    counters = badge.counters()
    if counters is None and not detail:
        return None
    node = badge.node
    row: dict[str, Any] = {
        "node_id": getattr(node, "node_id", None),
        "node": _NODE[badge.kind],
        "device": badge.device(),
        "running": counters is not None,
    }
    graph = getattr(getattr(node, "wrapper", None), "graph", None)
    if graph is not None:
        row["graph"] = getattr(graph, "filestem", None)
    settings = getattr(node, _BAG[badge.kind], None)  # a node half torn down may have none
    if settings is not None:
        row["status"] = settings.status
    health = badge.health
    if health is not None and not health.healthy:
        row["device_health"] = health.reason
    if counters is not None:
        row["counters"] = {key: value for key, value in counters.items() if value is not None}
    return row


def device_rows(state: AudioDevicesState, detail: bool) -> list[dict[str, Any]]:
    """Return each device side's health and, while its Line is open, its numbers.

    Without ``detail`` only the sides that are open or do not work.
    """
    rows = []
    for device in state.devices().values():  # System default first
        for kind in KINDS:
            if not device.built_in and device.system_name(kind) is None:
                continue
            health = state.health(device.name, kind)
            line = state.line_of(device.name, kind)
            running = line is not None and not line.paused
            if not detail and health.healthy and not running:
                continue
            row: dict[str, Any] = {"device": device.name, "side": kind, "state": health.state}
            if health.reason != device.name:
                row["reason"] = health.reason
            if running and line is not None:
                numbers = side_numbers(line)
                row["numbers"] = {
                    "sample_rate": numbers.sample_rate,
                    "channels": numbers.channels,
                    "period_frames": numbers.period_frames,
                    "latency_ms": round(numbers.latency_ms, 1),
                    "dropouts": numbers.dropouts,
                }
                if kind == "input":
                    row["numbers"]["missed_ms"] = round(numbers.missed_ms)
                    c_callback = isinstance(line, InputLine) and line.c_callback
                    row["numbers"]["callback"] = "C" if c_callback else "Python"
            rows.append(row)
    return rows


@farmhand(
    label="Audio status",
    description="The Device In and Device Out nodes' counters, and each audio device's health.",
    instructions="Reports live audio: each running Device In and Device Out node (node_id, device, its "
    "status line as its Diagnostics setting shows it, and its counters since it started, at every "
    "Diagnostics level: Device In lost, overflow, missed_ms, latency_ms, callback (C or Python); "
    "Device Out stalls, late, dropped_frames, dropped_blocks, queue_ms, period_frames, latency_ms, "
    "minimum_latency_ms, maximum_latency_ms, fixed, return_speed_ms_s, raised), and each device side "
    "that is open or does not work (state, reason, and while open "
    "its sample rate, channels, period, latency, dropouts, missed input and, for an input, its "
    "callback). Counters only grow while "
    "a node runs: call it before and after a run to compare. detail=true adds the nodes not running "
    "and every device side. Read-only.",
    registry_id="status",
    annotations=ToolAnnotations(read_only_hint=True),
    requires=AccessTier.VIEW,
)
class AudioStatusTool(Farmhand):
    """Reports the audio nodes' counters and the audio devices' health.

    For each running Device In and Device Out: its device, its status line and its counters since
    it started. Device In counts `lost` (blocks dropped because the graph ran behind), `overflow`
    and `missed_ms` (input the device lost or skipped while Haywire was busy), and names its
    `callback`: `C` (haywire-audiocore) or `Python`. Device Out counts
    `stalls` (the graph delivered late), `late` (the device ran dry), `dropped_frames` and
    `dropped_blocks`.

    For each device side that is open or does not work: its health, and while it is open the
    numbers the Audio Devices fold-out shows. Pass `detail=true` to add the nodes that are not
    running and every device side.
    """

    async def run(self, ctx: FarmhandContext, detail: bool = False) -> dict:
        state = ctx.state(AudioDevicesState)
        badges = [user for user in state.users() if isinstance(user, AudioDeviceBadge)]
        nodes = [row for badge in badges if (row := node_row(badge, detail)) is not None]
        devices = device_rows(state, detail)
        running = sum(1 for row in nodes if row["running"])
        dropping = sum(1 for row in nodes if str(row.get("status", "")).startswith("Dropouts"))
        broken = sum(1 for row in devices if row["state"] not in ("working", "closed"))
        result: dict[str, Any] = {
            "summary": f"{running} audio nodes running, {dropping} with dropouts; "
            f"{len(devices)} device sides listed, {broken} not working.",
            "nodes": nodes,
            "devices": devices,
        }
        if not detail:
            result["help"] = "Pass detail=true for the nodes not running and every device side."
        return result
