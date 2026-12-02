"""Device health: whether a device works now, and why not.

``AudioDevicesState.health`` works it out; every view reads it (the Audio Devices editor's rows and
icon), so they never disagree.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

HealthState = Literal["working", "closed", "not added", "not plugged in", "silent", "error"]

#: The states in which a device can be used: it plays or records, or it would open.
HEALTHY: frozenset[str] = frozenset({"working", "closed"})


@dataclass(frozen=True)
class DeviceHealth:
    """One device's state in one direction, and the reason shown to the user.

    - ``working``: a stream of it is open and plays or records.
    - ``closed``: it is plugged in; nothing uses it now.
    - ``not added``: the device list of this machine has no device by this name, or the device has
      no input (or output) here.
    - ``not plugged in``: the device is added, but the sound system does not list it now.
    - ``silent``: a stream of it is open, but it delivers or takes no audio; ``reviving`` while the
      manager revives it (its reason then says ``silent, reviving``, and ``silent, revive failed``
      with why once it failed).
    - ``error``: it cannot be used; ``reason`` says why (the device list cannot be read, no sound
      system).
    """

    state: HealthState
    reason: str
    reviving: bool = False

    @property
    def healthy(self) -> bool:
        return self.state in HEALTHY
