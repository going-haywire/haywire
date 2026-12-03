"""The meters' route of an Audio Devices editor, and the canvas that draws one side's meters.

The level of a channel changes too often for NiceGUI's messages, each of which re-renders the
whole page (``.insights/project_browser_rendering_cost.md``). So, as haybale-image's viewer does,
the editor serves its meters on a route of its own, which a small JS component reads with
``fetch()`` and draws on a canvas, never touching NiceGUI's element tree.

- ``MeterStream``: one route per editor instance, made when the editor first draws and removed by
  its ``cleanup()``. Every ``FRAME_S`` it sends one binary frame with the peaks of every open
  fold-out's sides. The studio's login gate covers it, as every route.
- ``LevelMeter``: one side's canvas. Every ``LevelMeter`` of a page shares one ``fetch`` of its
  route, opened by the first one mounted and aborted when the last one goes, so the route streams
  only while a fold-out is open. The canvas does the ballistics (fast rise, slow fall, peak hold,
  clip mark) at the display's rate.

A frame is ``[length: u16 LE][entries]``, where ``length`` counts the entries' bytes and each
entry is ``[slot: u8][channels: u8][one byte per channel]``: 0 below -60 dBFS, up to 254 at full
scale, 255 clipping (``haybale_audio.io.meter.level_byte``). A side that neither plays nor records
sends no entry; its canvas falls to nothing.
"""

from __future__ import annotations

import asyncio
import logging
import struct
import uuid
from collections.abc import AsyncIterator, Callable

import numpy as np
from fastapi import Request
from fastapi.responses import StreamingResponse
from nicegui import app
from nicegui.element import Element

from haybale_audio.io.meter import level_byte

logger = logging.getLogger(__name__)

#: Seconds between frames: about 25 a second, enough for the canvas to follow speech.
FRAME_S = 0.04
#: The most slots a stream carries at once (a slot is one byte, 0 unused).
MAX_SLOTS = 255

#: Returns a side's peaks since the last call, or ``None`` while it neither plays nor records.
PeakSource = Callable[[], "np.ndarray | None"]


def encode_frame(entries: list[tuple[int, np.ndarray]]) -> bytes:
    """One frame of ``entries``, each a slot and its channels' peaks (linear, 0 to 1 and above)."""
    body = bytearray()
    for slot, peaks in entries:
        channels = min(255, len(peaks))
        body += bytes((slot, channels))
        body += bytes(level_byte(float(peak)) for peak in peaks[:channels])
    return struct.pack("<H", len(body)) + bytes(body)


def _remove_route(endpoint: str) -> None:
    app.routes[:] = [r for r in app.routes if getattr(r, "path", None) != endpoint]


class MeterStream:
    """The route of one editor's meters: the peaks of every slot ``add``-ed, as binary frames.

    ``add`` gives a fold-out side a slot, ``remove`` takes it back; ``cleanup`` removes the route.
    The sources are read on the event loop, in the route's generator, once per frame.

    Args:
        endpoint: The route's path; ``None`` makes a unique ``/haybale-audio/meters/<id>``.
        register: Whether to add the route to the app (tests read ``frame`` directly).
    """

    def __init__(self, endpoint: str | None = None, *, register: bool = True) -> None:
        self.endpoint = endpoint or f"/haybale-audio/meters/{uuid.uuid4().hex[:12]}"
        self._sources: dict[int, PeakSource] = {}
        self._next = 1
        self._registered = False
        self.frames_sent = 0
        """Frames sent since the route was made, for the measurements."""
        if register:
            self._register()

    @property
    def slots(self) -> list[int]:
        """The slots in use now."""
        return list(self._sources)

    def add(self, source: PeakSource) -> int:
        """Stream ``source``'s peaks under a new slot, and return the slot.

        Raises:
            RuntimeError: Every slot is taken (more than 255 sides folded out at once).
        """
        for _ in range(MAX_SLOTS):
            slot = self._next
            self._next = self._next % MAX_SLOTS + 1
            if slot not in self._sources:
                self._sources[slot] = source
                return slot
        raise RuntimeError("every meter slot is taken")

    def remove(self, slot: int) -> None:
        """Stop streaming ``slot``; an unknown slot is ignored."""
        self._sources.pop(slot, None)

    def frame(self) -> bytes:
        """The next frame: every slot's peaks since the last frame."""
        entries: list[tuple[int, np.ndarray]] = []
        for slot, source in list(self._sources.items()):
            try:
                peaks = source()
            except Exception:
                # Best effort: one side's failure leaves its meter still, not the others.
                logger.debug("meter source of slot %s failed", slot, exc_info=True)
                continue
            if peaks is not None:
                entries.append((slot, peaks))
        return encode_frame(entries)

    def _register(self) -> None:
        @app.get(self.endpoint)
        async def meters(request: Request) -> StreamingResponse:
            async def frames() -> AsyncIterator[bytes]:
                try:
                    while self._registered and not await request.is_disconnected():
                        self.frames_sent += 1
                        yield self.frame()
                        await asyncio.sleep(FRAME_S)
                except asyncio.CancelledError:
                    return

            # identity: the gzip middleware would hold back frames this small.
            headers = {"Cache-Control": "no-store", "Content-Encoding": "identity"}
            return StreamingResponse(frames(), media_type="application/octet-stream", headers=headers)

        self._registered = True

    def cleanup(self) -> None:
        """End every stream of the route, forget the slots and remove the route."""
        self._registered = False
        self._sources.clear()
        _remove_route(self.endpoint)


class LevelMeter(Element, component="level_meter.js"):
    """One side's meters, one bar per channel, drawn from ``stream``'s frames for ``slot``.

    Args:
        stream: The editor's route.
        slot: The side's slot in it.
        channels: The channels to draw before the first frame says.
    """

    def __init__(self, stream: MeterStream, slot: int, channels: int) -> None:
        super().__init__()
        self._props["endpoint"] = stream.endpoint
        self._props["slot"] = slot
        self._props["channels"] = max(1, channels)
