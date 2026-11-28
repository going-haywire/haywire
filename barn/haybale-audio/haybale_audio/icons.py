"""Icons of the Audio Devices editor that core's ``AppIcon`` (``hui.icon``) does not name.

Everything ``hui.icon`` has a meaning for is taken from there; this registry only adds the audio
ones, so the editor still uses names rather than raw Material strings.
"""

from __future__ import annotations

from typing import Final


class AudioIcon:
    """Material icon names for the Audio Devices editor."""

    devices: Final[str] = "speaker"


icon = AudioIcon
