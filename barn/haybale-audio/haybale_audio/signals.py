"""Signals published by haybale-audio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from haywire.api.workbench import Signal


@dataclass(frozen=True)
class AudioDevicesChanged(Signal):
    """The device list, the devices the sound system lists, or a device's health changed.

    Cross-session and payload-free: subscribers read ``AudioDevicesState`` again.
    """

    cross_session: ClassVar[bool] = True
