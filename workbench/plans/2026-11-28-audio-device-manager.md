# An audio device manager (haybale-audio) — proposal

Date: 2026-11-28 · Follows: [2026-11-28-audio-linux-devices.md](2026-11-28-audio-linux-devices.md) (its PR) · Precedents: haybale-protokol's Device list, Lines and gate health (`haybale-protokol/docs/design.md` §3, §10); haybale-haystack's flow meters (`barn/haybale-haystack/haybale_haystack/flow_meter.py`).

| Status | proposed; the decisions below are the user's (2026-11-28), the open questions need a design round |
|---|---|

## Why

Every Device In and Device Out node opens its own stream and watches only that stream. The live
checks of the Linux PR showed what that can't do:

- After a replug, PipeWire leaves this machine's USB headset silent for every program. Suspending
  and resuming the source revives it, but only something that owns the device can notice that
  before a node needs it.
- Health is visible only on a running node's status: nothing says a device is unplugged, silent
  or missing while no graph runs.
- A device that comes back needs the graph to be started again.
- Graphs store the machine's device name ("HyperX Virtual Surround Sound Analog Stereo"), which
  is wrong on a colleague's machine.

## Decided (2026-11-28, the user)

1. The manager is its own design round, pull request and issue, after the Linux PR. That PR's sound
   systems (`jack_system`, `portaudio_system`) are the manager's drivers, one per operating system,
   as protokol's Protocol drivers sit under `ProtokolState`.
2. **System default needs no setup.** Adding a device in the manager is how a user names one,
   shares it between nodes and has it watched. A node picks System default or a managed device.
3. **The revive lives in the manager**, together with health, node badges and reconnecting. Until
   it lands, the Linux PR only advises (suspend and resume, or switch the card's profile).
4. On Linux the Device Buffer is honoured, as on macOS and Windows (decided with the Linux PR).
5. **Monitoring is a fold-out per device in the manager's editor**, not a separate Monitor editor:
   health, one meter per channel, listen, test tone. Audio monitoring is status, not a traffic
   log, so it belongs next to the device's health and the actions that fix it.

## The shape, from protokol

| protokol | audio |
|---|---|
| `ProtokolState` (`AppState`, one per app) | `AudioDevicesState`: owns the drivers, the device list and the open Lines |
| Protocol driver per protocol haybale | Sound system per OS: JACK (Linux), PortAudio (macOS, Windows, Linux without JACK) |
| Device list, `~/.haywire/protokol-devices.toml`: user names → OS ids | Audio device list: user names → the sound system's device names, per machine |
| Line: one open port per device, counted by users, grace period | Line: one open stream per device and direction, counted by users (nodes, meters), grace period so a graph restart keeps it open |
| Gate health: working, closed, unbound, not plugged in, error | Device health: working, closed, not added on this machine, not plugged in, silent, error |
| Receive nodes reconnect when the Device returns | Device In and Device Out carry on when the device returns, without a graph restart |
| Gates editor: Gates above, Device pane below | Audio devices editor (side slot): the device list with health; a fold-out per device |

## The fold-out, from haystack's flow meters

Haystack shows each running graph's row with one compact bar for its worst Flow, coloured by
severity; a click opens a strip of one bar per Flow; a bar's details are written into its tooltip
only when it opens. The core keeps cheap counters (`FlowSnapshot`), a sampler turns two snapshots
into rates and a severity (`FlowMeterSampler`), and the editor samples on a timer (0.5 s) only
for rows that show meters, touching an element only when its step or colour changes. A library
setting turns the meters off.

For an audio device row:

- **Collapsed:** one bar, the loudest channel, coloured by health (silent, clipping, dropouts).
- **Folded out:** one bar per channel with a clip mark; sample rate, period, latency and dropout
  counts; for an input no graph uses, **listen** (opening a microphone shows it in use, so only
  on request); for an output, a **test tone**; when silent, **revive**.
- **Counters on the audio thread only:** peak per period and the dropout counts, read as
  snapshots; levels and severity are worked out on the editor's timer. A meter never slows a
  Line.
- Several rows can be open; their open state is kept (`hui.expansion_section`).

### Refresh rate: faster than haystack's, outside NiceGUI's messages (the user, 2026-11-28)

Haystack samples twice a second; a level meter needs about 20–30 frames a second to follow speech.
That rate cannot go through NiceGUI: every server message re-renders the whole page, 500–700 ms
an update with a large graph open (`.insights/project_browser_rendering_cost.md`, §2), so meters
at 25 messages a second would stall the studio. The precedent is haybale-image's viewer
(`barn/haybale-image/haybale_image/viewer/backend.py`, `image_viewer.js`): a FastAPI route of its
own, behind the login gate, streamed to a small JS component that reads it with `fetch()` and
draws it, never touching NiceGUI's element tree.

For the meters:

- The route streams the peaks of each open fold-out's channels, a few bytes a frame, at about
  25 frames a second, only while a fold-out is open.
- The JS component draws one canvas per device and does the ballistics itself (fast rise, slow
  fall, peak hold) at the display's rate, so the stream's rate stays low and the meters look
  smooth.
- Health, the numbers and the buttons stay NiceGUI elements, updated on a change only, as
  haystack's are.
- Measure it as the insight says: worst frame gap in both engines, with a large graph open.

## Open questions for the design round

1. Where the device list lives (per machine, like protokol's, or with the project), and whether
   graphs store the user's name. Graphs saved before store machine names: how they migrate is
   the owner's call.
2. Two Device Out nodes on one device: does the Line sum them, or is that the Audio Mixer's job?
3. Per-node Channels and Block Size on top of one shared stream; the sample rate is the device's
   (PortAudio) or the server's (JACK).
4. Is the revive automatic (once, when a device comes back silent) or a button? Through
   PipeWire's Pulse layer (`pactl suspend-source/suspend-sink`), the one PipeWire-specific call
   beside JACK; the JACK device names match PipeWire's descriptions.
5. Noticing plug and unplug: JACK's port registration on Linux; polling, or the system's
   notifications, under PortAudio (protokol polls about once a second).
6. Access tiers: viewing VIEW, listening EDIT, editing the device list ADMIN (as protokol's).
7. Where Device In and Device Out's own status and badges come from once health is the
   manager's.
8. The meters' stream: one route per editor or per device; binary or text frames; how the route
   is cleaned up when the editor closes (the image viewer removes its routes in `cleanup()`).
