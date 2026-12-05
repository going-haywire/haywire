---
name: audio-devices-are-named-per-machine
description: the audio device list is per machine (~/.haywire/audio-devices.toml), mapping a name the user chooses to what the sound system calls the device; graphs store that name; saved machine names keep working without a migration; a saved name matches exactly or by a trailing number, never by a guess; System default is an entry that needs no setup and is never removed
status: accepted
see-also: ADR-0099, ADR-0101, ADR-0102
level: library
---

# Audio devices are named per machine

**Context.**

- Device In and Device Out stored the sound system's name for a device ("HyperX Virtual
  Surround Sound Analog Stereo"). That name differs between machines and between sound systems
  (ADR-0099), so a graph saved on one machine named a device another machine does not have.
- Nothing said a device was missing, unplugged or silent until a graph ran on it.
- haybale-protokol solved the same problem for its devices with a per-machine device list
  (`haybale-protokol/docs/design.md`, §3 and §10).
- Decided by the owner on 2026-11-28 (plan `workbench/plans/2026-11-28-audio-device-manager.md`,
  *Decided*, 1, 5, 10, 11), System default changed in slice 3 on 2026-11-29.

**Decision.**

- **The device list is per machine**, `~/.haywire/audio-devices.toml`: a name the user chooses
  maps to the sound system's name for the device's input and its output. Every project on the
  machine shares it.
- **Graphs store the user's name.** On a machine where that name is not added, the node says
  "not added on this machine" and the Audio Devices editor adds it.
- **Saved graphs keep working without a migration.** A saved name that is not in the list but
  is a device the sound system lists opens that device, as before. Its badge says it is not
  added, and the editor offers *Add* with that name, so the graph needs no change.
- **A saved name matches exactly**, else the one device whose name differs only by a number at
  the end. Two such devices match neither: **never a guess between two.**
- **System default needs no setup.** It is an entry of the list like any other: always there and
  first, stored only once changed, never removed or renamed.
- **Adding a device is how a user names it, shares it between nodes and has it watched.**

**Considered.**

- *The device list with the project*: devices belong to the machine, and every project on it
  would repeat the same list.
- *Migrating saved graphs to user names*: needed nothing once a machine name keeps opening its
  device.
- *Matching the closest name*: two headsets of one model differ only by a number, and the wrong
  one opening is worse than none.
- *System default as two fixed rows outside the list* (the first plan): it could not carry its
  own Device Buffer.

**Consequences.**

- Health, badges and the editor read one listing the manager keeps, not the nodes' own streams.
- A graph moved to a colleague's machine shows which devices to add there, rather than failing
  at its first start.
