---
name: one-sound-system-per-operating-system
description: haybale-audio reaches the devices through one sound system per operating system — JACK directly on Linux wherever a JACK server answers, one client per stream; PortAudio on macOS, Windows and Linux without JACK; PortAudio's JACK host API and timeout fences rejected; the studio's JACK clients run under a PipeWire configuration of its own that never cancels their threads
status: accepted
see-also: ADR-0100, ADR-0101, ADR-0102
level: library
---

# One sound system per operating system

**Context.**

- haybale-audio reached every device through PortAudio. On Linux under PipeWire, the system
  PortAudio (19.7) has no PulseAudio host API, so a particular card can only be picked through
  its JACK entry.
- PortAudio's JACK host API holds one JACK client for the whole process. Opening, starting,
  stopping and closing a stream each wait for that client's next cycle. A device PipeWire left
  silent after a replug runs no cycle, so one dead device hung every stream of the process, the
  built-in card's too. A raw JACK client in the same state opened, linked and closed at once.
- Timeouts around every PortAudio call ("fences") were tried first. A call that gave up still
  held PortAudio for up to ten minutes, and after a PipeWire restart only a new process reached
  the server. Each failure needed its own special case, and none made the device work again.
- PipeWire's JACK layer stops a client's realtime thread with `pthread_cancel`. When that
  thread is a Python callback waiting for the GIL, it dies holding the GIL's mutex and the
  studio hangs (`.insights/project_pipewire_jack_cancel_hang.md`).
- Issues #288, #279, #234; decided by the owner on 2026-11-28 (plan
  `workbench/plans/2026-11-28-audio-linux-devices.md`, decisions 11 a and 12 a), and the cancel
  setting on 2026-11-30 (plan `workbench/plans/2026-11-28-audio-device-manager.md`, slice 3).

**Decision.**

- **One sound system per operating system**, behind one protocol that the device manager and the
  nodes use. The owner: "it is fine if we need an abstraction layer that gives three different
  approaches for the three os we want to support."
  - **Linux:** JACK, directly, wherever a JACK server answers (PipeWire's JACK layer or JACK
    itself), with **one client per stream**, so one dead device stops only its own stream.
  - **macOS:** PortAudio (Core Audio).
  - **Windows:** PortAudio, WASAPI and ASIO only.
  - **Linux without a JACK server:** PortAudio (ALSA).
- The choice is made each time the devices are read, not once: a JACK server that starts later
  is found.
- **No JACK client of the studio has its thread cancelled.** Before its first JACK client the
  library points its process at a PipeWire configuration of its own: links to every file
  PipeWire would read, plus one drop-in that sets `loop.cancel = false`. PipeWire's own
  configuration is never changed.
- On Linux the Device Buffer is honoured as on macOS and Windows (PortAudio's JACK entries held
  about 11 ms whatever was asked).

**Considered.**

- *PortAudio everywhere, its JACK host API on Linux*: one listing mechanism, but one silent
  device stops the whole process's sound.
- *Fences around PortAudio's calls* (timeouts, no restart while a call waits): they hid the hang
  without making the device work, and grew a special case per failure. Never merged.
- *A newer PortAudio with a PulseAudio host API*: not what the systems ship, and it still holds
  one client per process.
- *Leaving the cancel on and closing clients only from threads that hold no GIL*: the
  cancellation lands inside the callback, which no caller controls.

**Consequences.**

- Linux has a second listing mechanism (the JACK port list) beside PortAudio's. Device entries
  differ per system, which is one reason graphs store the user's device names (ADR-0100).
- Some things only one system can do: noticing a plug or unplug while a stream is open (JACK
  reports it; PortAudio cannot read its list again while a stream is open), and reviving a
  device in place (ADR-0102).
- A process the studio starts inherits the PipeWire configuration.
