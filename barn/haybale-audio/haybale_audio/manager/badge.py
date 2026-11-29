"""The device badge: a Device In or Device Out node shows why its device does not work.

One ``NodeWarning`` with the health reason of the node's device while it does not work, kept up to
date while the node exists: when its Device setting changes, when its graph assembles or starts,
and on every health change (a device unplugged, plugged back in or added). Health is the manager's
(``AudioDevicesState.health``), so the badge and the Audio Devices editor never disagree; the
node's status keeps its own numbers. A change that leaves the badge but changes the Device menu
redraws the node, so its card and the panels showing it draw the menu again.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from nicegui import core

from haybale_audio.io.devices import Kind
from haybale_audio.states.devices_state import AudioDevicesState
from haywire.api import NodeWarning
from haywire.api.workbench import get_library_state_container

logger = logging.getLogger(__name__)

#: The ``NodeWarning.kind`` of the device badge.
DEVICE_WARNING = "audio-device"


class AudioDeviceBadge:
    """Keeps a node's device badge in step with its device's health; the node owns one.

    The node calls ``start()`` in ``post_init``, ``refresh()`` when its Device setting changes or its
    graph assembles or starts, and ``stop()`` in ``on_teardown``. The state holds ``refresh`` weakly,
    so a node that is gone without ``stop()`` is not kept alive by it.

    Args:
        node: The node; its badge goes on ``node.wrapper``.
        kind: The direction the node uses its device in.
        device: Returns the device the node names now, as saved.
        state: Returns the app's ``AudioDevicesState``; the app's own by default.
    """

    def __init__(
        self,
        node: Any,
        kind: Kind,
        device: Callable[[], str],
        state: Callable[[], AudioDevicesState | None] | None = None,
    ) -> None:
        self._node = node
        self._kind: Kind = kind
        self._device = device
        self._get_state = state or audio_devices_state
        self._unwatch: Callable[[], None] | None = None
        self._menu: dict[str, str] | None = None
        """The Device menu the node's views were last drawn with; ``None`` before the first badge."""
        self._refreshing = threading.RLock()
        """One refresh at a time: the watch thread's and the event loop's would otherwise interleave."""

    def start(self) -> None:
        """Follow the device's health from now on, and draw the first badge on the event loop.

        The first badge reads the devices, which starts the manager's watch. It is scheduled onto
        the event loop, as ``AudioDevicesState`` publishes its changes, so a node made where no
        loop runs (the docs command, a test) opens no sound-system client. A graph the studio opens
        shows its badges at once; its assembly draws them again.
        """
        state = self._get_state()
        if state is None:
            return
        if self._unwatch is None:
            self._unwatch = state.watch_health(self.refresh)
        loop = core.loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(self.refresh)

    def stop(self) -> None:
        if self._unwatch is not None:
            self._unwatch()
            self._unwatch = None
        state = self._get_state()
        if state is not None:
            state.note_use(self, None, self._kind)

    def refresh(self) -> None:
        """Set the node's device badge from its device's health now; does nothing without a wrapper.

        Redraws the node when its badge stays but its Device menu reads differently (a device
        added, or one that now delivers other channels), so its views never show an older menu.
        """
        wrapper = getattr(self._node, "wrapper", None)
        state = self._get_state()
        if wrapper is None or state is None:
            return
        # Read and drawn under one lock: a refresh that read the devices before a change must not
        # draw its older badge and menu after the refresh that read them since (a second redraw).
        with self._refreshing:
            self._draw(wrapper, state)

    def _draw(self, wrapper: Any, state: AudioDevicesState) -> None:
        """Set the badge from the devices as they read now; redraw the node if only its menu changed."""
        try:
            name = self._device()
            state.note_use(self, name, self._kind)
            health = state.health(name, self._kind)
            menu = state.menu(self._kind, name)
        except Exception:
            # Best effort: a node half torn down, or the device list mid-write: try again next change.
            logger.debug("audio device badge refresh failed", exc_info=True)
            return
        warnings = [] if health.healthy else [NodeWarning(health.reason, None, kind=DEVICE_WARNING)]
        drawn, self._menu = self._menu, menu
        if not wrapper.replace_warnings(DEVICE_WARNING, warnings) and drawn is not None and drawn != menu:
            # The warnings stayed, but what the Device and Channels menus show did not: the node's
            # card and the panels showing it read the devices again when they are rebuilt.
            wrapper.redraw()


def audio_devices_state() -> AudioDevicesState | None:
    """The app's ``AudioDevicesState``; ``None`` outside an app (a node made by a test or the docs)."""
    try:
        return get_library_state_container().get(AudioDevicesState)
    except RuntimeError:  # no app: no library states
        return None
