---
name: PortAudio's JACK host API on PipeWire
description: PortAudio's JACK host API holds one JACK client per process and waits for its cycle on every open, start, stop and close; one silent default device stops every PortAudio stream, and ending PortAudio after a PipeWire restart aborts the process. haybale-audio reaches devices on Linux through JACK-Client directly, one client per stream.
type: project
---

**On Linux, haybale-audio talks to JACK directly (`haybale_audio.io.jack_system`, JACK-Client),
one client per stream. Don't route Linux audio back through PortAudio's JACK host API.**

PortAudio 19.7's JACK host API (`pa_jack.c`) makes one JACK client at `Pa_Initialize` for the
whole process. `OpenStream` (`AddStream`), `StartStream`, `StopStream` and `CloseStream`
(`RemoveStream`) each wait on a condition that only that client's process callback signals, for
up to 10 minutes (`WaitCondition`). The open waits before it links any port, so the client follows
PipeWire's default device. When that device runs no cycle, every PortAudio JACK stream of the
process hangs, the built-in card's included. A raw JACK client in the same state opens, activates,
links and closes at once, and runs when it is linked to a device that cycles.

Ending PortAudio (`Pa_Terminate`: sounddevice's `_terminate`, and its exit handler) calls
`jack_deactivate` and asserts (`pa_jack.c:867`) once the server it connected to is gone
(`systemctl --user restart pipewire`), and also while a call still waits in it (`:869`). Both
abort the process with a core dump. In-process PortAudio cannot reach a restarted server.

Two PipeWire behaviours the JACK sound system handles:

- PipeWire runs an *unlinked* JACK client on another device's clock. When a device is unplugged,
  a stream linked to it keeps getting cycles of silence. `jack_system` sets a stream's `failure`
  from the port-connect callback (`only_available=False`, so a port that went away is `None`); the
  device's Line (`haybale_audio.io.lines`) then closes, and its users wait for the device.
- After a USB device is plugged in again, PipeWire can leave it running no cycle: `pw-record` from
  it gets 0 bytes, `pw-top` shows the node running with quantum 0, and the kernel log says
  `cannot get freq at ep 0x81`. It happens with no Haywire process at all. Suspending and
  resuming the source revives it (`pactl suspend-source <name> 1`, then `0`; `pactl list sources
  short` names it), as does switching the card's profile off and on (pavucontrol's
  Configuration tab) or restarting PipeWire. A Line whose device delivers or takes no audio for
  2 s is `silent`; since slice 4 of the device manager the manager revives it once by itself
  (`pactl suspend-source/sink`, found by its description with `pactl list`), and the Audio
  Devices editor offers *Revive*.

To see where a studio thread hangs without root (ptrace is restricted): start the studio with a
`sitecustomize.py` on `PYTHONPATH` that calls `faulthandler.register(signal.SIGUSR1,
all_threads=True)`, then `kill -USR1 <pid>`; the stacks go to `.haywire/studio.log`.
