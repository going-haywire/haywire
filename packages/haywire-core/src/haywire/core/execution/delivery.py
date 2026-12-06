"""How a callback reaches its listeners, and what a pool's backlog does when full (ADR 0097)."""

from __future__ import annotations

from enum import Enum


class Delivery(Enum):
    """How an event node takes the callbacks it listens to.

    ``EVERY`` (the default) runs the node's flow for every callback. ``POOLED``
    shares the callbacks of one emit with the other pooled listeners of that
    emit: the next free one runs it, and while none is free it waits in the
    emitter's backlog.

    A pooled flow is busy until the frame it was handed ends, raised or not;
    its own queue mode has no effect, and callbacks lose their order across
    the pool. A stop or a recompile drops every pool and backlog.
    """

    EVERY = "every"
    POOLED = "pooled"


class BacklogFull(Enum):
    """What a pool's backlog does with a new callback when it is full.

    ``DROP_OLDEST`` loses the oldest waiting callback to make room. ``WAIT``
    holds the emitting thread up to 5 s for room, then loses the new callback;
    the runner thread of a pool member's group never waits and loses it at
    once. A lost callback counts as dropped on the queue of the member whose
    turn it was.
    """

    DROP_OLDEST = "drop_oldest"
    WAIT = "wait"
