---
name: one-line-per-device-and-direction
description: every node, meter and test tone on a device shares one open stream per direction, a Line, owned by the device manager; it opens the whole device at its own rate; the output Line sums its users; each user picks channels, converts and reblocks for itself; the last user pauses the Line for the grace period; users carry on when the device returns, without a graph restart
status: accepted
see-also: ADR-0099, ADR-0100, ADR-0102
level: library
---

# One Line per device and direction

**Context.**

- Each Device In and Device Out opened its own stream and watched only that stream. Two Device
  Outs on one device needed the sound system to mix them, which ASIO does not; a device that came
  back needed the graph to be started again; nothing outside a running node could watch a device.
- Closing the streams when a run stopped put them in the way of core's garbage collection at the
  last graph's stop, which holds the GIL for about 75 ms. A Python callback that misses its
  periods makes the device play zeros: the cracks of live check round 3.
- Decided by the owner on 2026-11-28 (plan `workbench/plans/2026-11-28-audio-device-manager.md`,
  *Decided*, 2, 6, 9), the grace period changed on 2026-11-30 after live check round 3.

**Decision.**

- **One Line per device and direction**, owned by the device manager (the *Audio devices* state)
  and counted by its users: Device In and Device Out nodes, listening, the test tone.
- **A Line opens the whole device**: all its channels, at the device's rate (the server's through
  JACK). Each user picks its channels, converts its sample rate and reblocks **for itself, on its
  own thread**. The Device Buffer is the device's, set in the device list; Prefill stays on the
  node.
- **The output Line sums its users.** Each Device Out keeps its own queue and drift control, and
  the Line plays the sum. This works across graphs and on exclusive drivers.
- **The input Line copies each block once** and gives that copy to every user.
- **The grace period pauses, never closes.** The last user stops the stream at once; the Line
  stays open, paused, for the grace period, and the next user starts the same stream again. A
  paused stream runs no callback, so a collection at a run's stop finds no stream that needs the
  interpreter.
- **Users carry on when the device returns**, without a graph restart. A Line whose stream the
  sound system ends closes and never opens again; its users take a new Line by their saved name.
  While it is away Device Out drops what it is given. Neither node stops the run.

**Considered.**

- *A stream per node*, as before: no sharing on exclusive drivers, no watching without a run.
- *Mixing only in the Audio Mixer*: two graphs on one device could not play together.
- *Keeping the Line running through the grace period*: its callbacks then needed the GIL during
  the collection, and the device cracked. Fades at start and stop were tried and reverted: they
  changed nothing.

**Consequences.**

- Per-node settings that the device fixes (rate, channels) are conversions now, done on the
  user's thread and never in the callback (ADR-0102).
- Health is the Line's: `working` while it plays or records, `closed` while paused, `silent`
  when no audio passes.
- What the device still held when the last user stops is cut.
