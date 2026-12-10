"""Audio's icons that core's ``AppIcon`` (``hui.icon``) does not name.

Everything ``hui.icon`` has a meaning for is taken from there; this registry only adds the audio
ones, so the library still uses names rather than raw Material strings.
"""

from __future__ import annotations

from typing import Final


class AudioIcon:
    """Material icon names for Audio: the Audio Devices editor and the Audio settings panel."""

    devices: Final[str] = "graphic_eq"


icon = AudioIcon
