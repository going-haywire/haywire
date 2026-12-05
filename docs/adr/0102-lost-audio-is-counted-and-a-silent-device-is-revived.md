---
name: lost-audio-is-counted-and-a-silent-device-is-revived
description: an audio callback only copies and queues, never calls into the graph; every place audio can be lost has a counter the user sees, including input the device skipped without a flag (missed, from its timestamps); a Line silent for two seconds is revived once by itself and on request, retried while it stays silent; an input an output's open stops is opened again in place
status: accepted
see-also: ADR-0010, ADR-0099, ADR-0101
level: library
---

# Lost audio is counted, and a silent device is revived

**Context.**

- An audio callback runs on the device's clock. Anything it waits for (a lock, the graph, the
  GIL) is audio lost.
- The soak (`workbench/plans/2026-12-04-audio-soak-results.md`) found that a held GIL makes Core
  Audio skip input without flagging it: 2 % of the input lost at 20 ms holds, 71 % with eight
  busy Python threads, while every counter read 0 (#344).
- After a replug, PipeWire leaves some devices silent for every program until the device is
  suspended and resumed. Only something that owns the device notices before a node needs it.
- On macOS, opening an output on the device an input uses can stop the input (AUHAL `-50`), and
  the reopen can fail (`-10863`); a revive that ran once left the input dead for the run (#343).
- Decided in plans `workbench/plans/2026-11-24-audio-device-in.md` (section 1, decision A),
  `workbench/plans/2026-11-28-audio-device-manager.md` (*Decided*, 3; slice 4), and in the fixes
  of #344 (PR #347) and #343 (PR #348), 2026-12-05.

**Decision.**

- **A callback only copies and queues.** It never builds graph values, takes no graph lock and
  never calls into the graph. Delivering to the graph is a thread's job, which may wait; the only
  place an input block is dropped is a bounded queue (about half a second), where it is counted.
  Audio Event's queue blocks by default, so a slow flow holds up the delivery thread, never the
  callback; dropping (ADR-0010) is the user's choice there, and loses audio.
- **Every loss has a counter the user sees**: `lost` (the flow ran behind and the queue was
  full), `overflow` (the sound system flagged it), `missed` (input the device never delivered,
  found from its own timestamps where the system gives no flag), and on output `stalls`, `late`
  and `dropped`. **No loss is silent.**
- **A silent Line is revived**: once by itself each time it goes silent (no audio for two
  seconds) or opens silent, and by the *Revive* button at any time. Through JACK the device is
  suspended and resumed in place, through PipeWire's Pulse layer; under PortAudio the Line closes
  and its users open the device again. A failed revive is tried again while the Line stays
  silent, with a growing wait. No device nobody uses is probed.
- **The PulseAudio name is found, never guessed**: the one source or sink whose description is
  the JACK name, else the revive fails with the reason.
- **An input an output's open stops is opened again in place**, for the same users, without
  waiting for silence; the gap counts as `missed`.

**Considered.**

- *Dropping by default (ADR-0010)*: a stream with holes, where back-pressure on the delivery
  thread costs nothing.
- *Counting only what the sound system flags*: under GIL load it flags nothing.
- *Revive as a button only*, or *automatically without limit*: a user would have to watch every
  device; an endless loop would fight a device that is really gone. Once, then retries with a
  growing wait, is the middle.
- *Restarting PipeWire or switching the card's profile*: heavier, and they disturb every other
  program.

**Consequences.**

- A Python callback is still Python: under GIL load the input is lost, now visibly. Moving the
  callbacks to C is #323, pending.
- How a node and the editor present health and losses is #349, pending.
- A long GIL hold (a 5.4 s import) can look like a silent device and trigger a revive.
