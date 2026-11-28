"""Which sound system reaches this computer's devices: one approach per operating system.

- Linux: JACK (``jack_system``), which PipeWire serves through its JACK layer (pipewire-jack),
  or a JACK server. PortAudio's JACK host API would hold one JACK client for the whole process and
  wait for the server's cycle on every open, start and stop, so one silent device would stop them
  all; through JACK each stream has a client of its own. Without a JACK server, PortAudio's ALSA.
- macOS: PortAudio's Core Audio (``portaudio_system``): every device.
- Windows: PortAudio's WASAPI and ASIO (``portaudio_system``): each device once.

The choice is made at each call, so a JACK server that starts or restarts is found again.
"""

from __future__ import annotations

import sys

from haybale_audio.io import jack_system
from haybale_audio.io.jack_system import JackSystem
from haybale_audio.io.portaudio_system import PortAudioSystem
from haybale_audio.io.streams import SoundSystem


def sound_system() -> SoundSystem:
    """Return the sound system for this computer (see the module's docstring)."""
    if sys.platform.startswith("linux") and jack_system.server_answers():
        return JackSystem()
    return PortAudioSystem()
