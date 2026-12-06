# An audio device manager (haybale-audio) — proposal

Date: 2026-11-28 · Follows: [2026-11-28-audio-linux-devices.md](2026-11-28-audio-linux-devices.md) (its PR) · Precedents: haybale-protokol's Device list, Lines and gate health (`haybale-protokol/docs/design.md` §3, §10); haybale-haystack's flow meters (`barn/haybale-haystack/haybale_haystack/flow_meter.py`).

| Status | landed; decided (the owner, 2026-11-28); slices 1 and 2 live-checked (below); slice 3 in [#317](https://github.com/going-haywire/haywire/pull/317), live-checked in five rounds ([#317](https://github.com/going-haywire/haywire/pull/317)), merged; slice 4 (revive) built, live-checked in two rounds (the revive itself not seen live: a replugged headset came back working), merged ([#332](https://github.com/going-haywire/haywire/pull/332)); slice 5 (the monitoring fold-out) in [#335](https://github.com/going-haywire/haywire/pull/335), measured, live-checked ([#335](https://github.com/going-haywire/haywire/pull/335#live-check)) |
|---|---|
| Landed in | slice 1 [#302](https://github.com/going-haywire/haywire/pull/302), slice 2 [#304](https://github.com/going-haywire/haywire/pull/304), slice 3 [#317](https://github.com/going-haywire/haywire/pull/317), slice 4 [#332](https://github.com/going-haywire/haywire/pull/332), slice 5 [#335](https://github.com/going-haywire/haywire/pull/335); `barn/haybale-audio/haybale_audio/states/devices_state.py`, `barn/haybale-audio/haybale_audio/editors/devices_editor.py`; ADR 0099, ADR 0100, ADR 0101, ADR 0102, `docs/haybale/audio/audio-arch.md` |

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

## Design round (2026-11-28)

### Findings

- Only haybale-audio uses `DeviceInput`, `DeviceOutput` and `sound_system`; haybale-speech,
  haybale-stream and haybale-agents don't. haybale-audio has no state, editor or library settings
  yet; each has an equivalent in protokol (`ProtokolState`, the Gates editor, its settings) or
  haystack (the meters).
- JACK (PipeWire) mixes several clients on one device, as CoreAudio and WASAPI's shared mode do;
  ASIO is exclusive, so a second stream on one device fails there. `DeviceOutput(threaded=False)`
  already lets a caller pull each user's audio with `render`.
- PortAudio reads its device list again only by restarting, and only while no stream of the
  process is open: on macOS and Windows a plug or unplug cannot be seen while a Line is open,
  short of the system's notifications.
- A device PipeWire leaves silent after a replug shows only once a stream is open (it runs no
  cycle); seeing it without one would take `pw-dump`.
- Access has an OPERATE tier between VIEW and EDIT.

### Decided (the owner, 2026-11-28)

1. **The device list is per machine**, `~/.haywire/audio-devices.toml` (user name → the sound
   system's name, per direction). Graphs store the user name; on another machine the node shows
   "not added on this machine" and the editor binds it. (Open question 1.)
2. **The Line sums its outputs**: each Device Out on a device keeps its own queue and drift
   control, and the Line's feeder sums their renders. Works across graphs and on ASIO. (Open
   question 2.)
3. **Revive is automatic and a button**: once each time an open Line goes silent or opens silent
   (no cycle for 2 s), and a *Revive* button in the fold-out; through `pactl suspend-source/sink
   <name> 1`, then `0`, only when PipeWire or PulseAudio runs and `pactl` is there. No probe of a
   device nobody uses. (Open question 4.)
4. **Access tiers**: viewing health and meters VIEW; listen, test tone and revive OPERATE;
   editing the device list ADMIN. (Open question 6.)

5. **Saved graphs keep working without a migration.** A saved name that is not a managed device
   but matches a device the sound system lists opens it directly, as before; its badge says it is
   not added in Audio devices, and the editor offers *Add* with that text as the name, so the
   graph needs no change. (Open question 1, its second half.)
6. **Per-node settings on a shared stream.** The Line opens all of the device's channels at the
   device's rate (PortAudio) or the server's (JACK). Channels and Block Size stay on each node,
   which picks its channels and reblocks for itself; Device In's Sample Rate stays on the node and
   is converted when it differs. Device Out's Device Buffer moves to the device in the manager;
   Prefill stays on the node. (Open question 3.)
7. **Noticing plug and unplug.** JACK: a client of the manager's own, with no ports, reports every
   port registered or unregistered, and the server stopping. PortAudio: a check about once a
   second while no Line is open (it cannot read its list again while one is), and the editor says
   so. A refresh button on both. The systems' own notifications can replace the polling later.
   (Open question 5.)
8. **Node badges from the manager's health**, as protokol's `GateBadge` (§10.3 there); the status
   line keeps the node's own numbers (lost, overflow, queue) and is cleared when a graph loads.
   (Open question 7.)
9. **Both Device In and Device Out carry on when a device comes back**, without a graph restart;
   while it is away Device Out drops what it is given. Neither stops the run.
10. **Matching a saved name**: the exact name first, else the one name that differs only by a
    number at the end; never a guess between two.
11. **System default**: two fixed rows in the editor, always watched, never removed. Its Line is
    keyed by the device it resolves to when it opens, so it shares a managed device's Line.
    *Changed in slice 3 (the owner, 2026-11-29):* System default is an entry of the device list
    like any other, as the Volumes editor's project volume is: always there and first, stored
    only once changed, editable for its Device Buffer, never removed or renamed.
12. **The meters' stream**: one route per open editor, the peaks of every open fold-out as binary
    frames (one byte per channel and frame, about 25 frames a second, only while a fold-out is
    open), behind the login gate and removed in the editor's `cleanup()`. (Open question 8.)
13. **Public names**: state "Audio devices", editor "Audio Devices" (ACTION slot, a red dot while a
    device does not work), settings "Grace period", "Device watch", "Meters".
14. **One pull request per slice**, each built on the one before.

## Slices

| Slice | What | Live check |
|---|---|---|
| 1 | `AudioDevicesState`: the device list file, health (closed, not added, not plugged in, error), the JACK watch; the Audio Devices editor: System default rows, the added devices with health, add, edit, remove (ADMIN), refresh; the `Device watch` setting. Nodes unchanged. | replug a device while the editor is open |
| 2 | The Device menus offer System default and the added devices; graphs store the user's name; saved machine names keep working (decision 5); node badges (decision 8). Generated docs, OVERVIEW, QUICKREF. | a graph on a device not added; adding it from the badge |
| 3 | Lines: one stream per device and direction, counted by its users, with the `Grace period`; the Line sums its outputs; per-node settings (decision 6); `working` and `silent`; carrying on (decision 9); PortAudio's once-a-second check (decision 7). | a device that comes back while a graph runs |
| 4 | Revive (decision 3). | a silent device revived after a replug |
| 5 | The monitoring fold-out: counters on the audio thread, the meters' route and canvas (decision 12), listen, test tone; the `Meters` setting. Measured as `.insights/project_browser_rendering_cost.md` says. | the fold-out |

### Slice 1 live check

Round 1, 2026-11-28, studio at 16a5b7cc7 (Linux, PipeWire's JACK layer, the HyperX USB headset):

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| open: System default rows, no refresh hint | pass | | |
| add: Headset with its input and output | pass | | |
| unplug: Headset red, dot on the icon, System default moves | pass | | |
| replug: Headset green again, dot gone | pass | | |

No errors in the ledger during the round.

### Slice 2 live check

Round 1, 2026-11-28/29, studio at a70f31e02 (Linux, PipeWire's JACK layer, the HyperX USB headset):

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| machine_name: a graph with the machine name shows the badge | fail | no badge until refresh; the Device field stayed stale after adding the device | 5444d0e10, dbeecf628 (+ #310) |
| pick_managed: HeadPhone in a new Device In, no badge | pass | | |
| unplug: the badge follows unplug and replug | fail | the badge followed; the Device field stayed stale | dbeecf628 (+ #310) |

Round 2, 2026-11-29, studio at dbeecf628 (master with #310 merged in):

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| remove_shows: removing the device shows the badge and "(not added in Audio devices)" in Node Settings at once | pass | | |
| add_back: Add from *Used by graphs, not added* clears both | pass | | |
| unplug: card (promoted Device) and Node Settings both follow unplug and replug | pass | | |

No errors in the ledger during either round.

### Slice 3 live check

Round 1, 2026-11-30, studio at d6033bfd3 (Linux, PipeWire's JACK layer, the HyperX USB headset):

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| two_outs: two Device Outs on one device | pass | some cracks when the run stops, none while it runs | cbf727695 (reverted) |
| rate: Device In at 16 kHz | pass | | |
| in_use: Audio Devices shows in use | pass | | |
| unplug: Waiting for the device, the run goes on | pass | | |
| replug: carries on without a restart | pass | | |
| default_buffer: System default's Device Buffer | pass | | |

No errors in the ledger during the round.

Round 2, 2026-11-30, studio at 7eb81262c:

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| stop_clean: stopping the run is clean | fail | still some cracks at the end | c4fe05a17 (reverted), 8a914f30f |

Recording the headset's monitor ports found one cause, fixed in 8a914f30f: a Device Out that did
not play held the Line while the other played, so the device ran dry.

Round 3, 2026-11-30, studio at dd8d61e5a:

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| stop_clean: stopping the run is clean | fail | the cracks are still there; the studio stopped answering | |

The fades of cbf727695 and c4fe05a17 changed nothing and are reverted (a61581e33). The cause of
the cracks: when the last graph stops, core's `unfreeze_after_run` collects the whole heap, which
holds the GIL for about 75 ms (the stall watchdog's reports), and `freeze_for_run` as long when the
first starts. A Line kept for the grace period still runs its JACK clients, whose process callbacks
are Python: they miss three or four periods (pw-top counts them as errors), and the device plays
zeros. Reproduced outside the studio: holding the GIL 200 ms while a Line plays a sine leaves
2048 frames of zeros. Before slice 3 the nodes closed their streams in the stop's cleanup, before
the collection.

Fixed by pausing the stream (see the notes below, *The grace period*).

The studio that stopped answering was alive, at about 1% CPU, with no core dump. The cause, found
with a stress of the real JACK Lines under gdb: PipeWire's JACK layer stops a client's realtime
thread with `pthread_cancel` on `jack_deactivate`; when our Python process callback waits for the
GIL just then, the thread dies holding the GIL's mutex and every Python thread waits forever
(`.insights/project_pipewire_jack_cancel_hang.md`). Fixed by `loop.cancel = false` for the
studio's JACK clients (the owner chose a configuration of the studio's own, 2026-11-30): the
studio reads PipeWire's configuration through a folder of links in haybale-audio's storage, plus
one drop-in with the setting (`PIPEWIRE_CONFIG_DIR`); PipeWire's own configuration is unchanged.
The stress then ran 150 cycles without a hang (before: hung at cycles 4, 18 and 65).

Round 4, 2026-12-01, studio at ef91f630a:

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| stop_clean: stopping the run is clean | fail | crackles, both at the start and the stop | |
| restart_grace: a restart within the Grace period plays at once | fail | crackles | |
| no_hang: starting and stopping quickly never hangs the studio | pass | | |
| in_use: Audio Devices shows in use only while running | pass | | |

The studio no longer stopped answering. The recordings in that studio show no dropout anywhere in
the sound. There are three start and stop cycles each: a stop, a restart within the grace period,
and one after it. One set used a 250 Hz tone in place of the sentence, the other the sentence
itself, with clicks found by their energy above 9 kHz, where audio resampled from 16 kHz has none.
The only clicks are one step at each start and one at each stop:

- **At the start:** the pull buffer starts playing at the prefill depth and drops older audio
  (`keep_newest`), so the sound begins mid-wave.
- **At the stop:** the pause ends the stream mid-wave.

Master's Device Out, recorded the same way, gives the same steps (0.277 at each start, 0.19 to
0.26 at each stop). So these clicks predate slice 3, and the cracks slice 3 added (round 3) are
gone. The microphone was muted during the recordings, so the monitored path carried only silence.

The ledger logged one error during the round: `RuntimeError: dictionary changed size during
iteration` in NiceGUI's outbox, where a UI element was updated while the outbox was sending its
updates. No context was recorded. A tracer of UI updates made off the event loop found none in ten
start and stop cycles or a device change, and it stays in the studio for the next round.

The owner then narrowed the clicks down: with only the microphone and the headset, starting and
stopping the run is clean. Starting and stopping the File Player while the run continues clicks.
That is the Device Out's buffer meeting a source that starts or stops mid-waveform: the start drops
the audio before the prefill depth, and the end runs dry straight to silence.

Decided (the owner, 2026-12-01, 1a): a fixed de-click of 5 ms in the pull buffer, so in every
Device Out (and each Audio Mixer input), with no setting. Each playback start fades in, and where
the queue runs dry the last frame played ramps to silence. No fade settings on the File Player.

Measured in the studio with the owner's rewired graph, the File Player playing the 250 Hz tone and
its Run Buttons pressed four times each: with the de-click, no click and no step larger than the
tone's own slope (0.0099); with it switched off, a click at each of the eight presses (steps up to
0.28).

Round 5, 2026-12-01, studio at 29163cfe2, the two checks that failed:

| Check | Verdict | Note | Fixed in |
|---|---|---|---|
| stop_clean: stopping the run is clean | pass | no crackles anymore | 29163cfe2 |
| restart_grace: a restart within the Grace period plays at once | pass | | 29163cfe2 |

The owner made the NiceGUI outbox error happen again (`RuntimeError: dictionary changed size during
iteration`), and the tracer caught where UI updates are made off the event loop:

- **Node status labels set from audio threads.** Device In's `hb_report` sets its status port on the
  pump thread (`audio-pump`), and `hb_start` on the flow's thread. Setting a port runs the widget's
  `on_model_changed` on the same thread, which updates the NiceGUI element and adds it to the
  outbox while the outbox may be iterating its updates on the event loop. Device In does the same on
  master. Core has the hand-off, `BaseNode.post_value`, and the node canon's threading contract
  requires it for a thread the node owns; `set_status` now uses it (the owner pointed to it). The
  tracer then logged nothing in three runs of the owner's graph with the File Player started and
  stopped.
- **Editors redrawn from core's file watcher thread** (`file_watcher._process_debounced_events`,
  the Devices and Gates editors), during the hot reloads of the control run, not in the owner's
  round. That one is core's own (#325).

### Slice 5 notes

What decision 12 and the fold-out section left open, as built (2026-12-02):

- **Counters.** Each Line has a `PeakMeter` (`io/meter.py`); a reader opens a tap on it. The
  audio thread folds each block's per-channel absolute peak into every open tap with reductions
  into preallocated arrays: about 5.5 µs a 256-frame block with one tap, 0.07 µs with none (the
  period is 5.3 ms at 48 kHz). The input Line meters the one copy it makes for its users; the
  output Line meters the sum it plays. Dropouts are the Lines' own counts (`overflows`,
  `late_writes`).
- **The route.** `/haybale-audio/meters/<id>`, one per editor instance, made when a fold-out
  first shows meters, removed in `cleanup()`; the login gate covers every route. A frame is
  `[length u16][slot, channels, a byte per channel]…`, 0 below -60 dBFS to 254 at 0 dBFS, 255
  clipping, and a NaN clips too (a graph's broken signal shows on the clip mark); `Content-Encoding:
  identity` keeps the gzip middleware from holding frames back.
- **The canvas** (`editors/level_meter.js`): every meter of a page shares one `fetch` of the
  route, aborted a second after the last meter unmounts (a row redraw keeps it). Fast rise, a
  fall of about 24 dB/s, a 1.5 s peak hold, a 2 s clip mark; it draws only while something moves.
  A stream that ends or fails lets the meters fall until it reconnects.
- **The row bar**, folded in: the loudest channel over the last 2 s in three steps (from -60,
  -30 and -10 dBFS), green, amber for 2 s after a clip or a new dropout (counted per Line, so a
  side resuming is none), full and red while the device does not work; sampled every 0.5 s and
  touched only when its step or colour changes, so a quiet editor sends no message. Hidden while
  the row is folded out.
- **The fold-out**: a chevron per row, its open state kept by the editor across redraws. Each
  side: its meter, `48 kHz · 2 ch · period 256 · latency 21 ms · 0 dropouts` (or why it is not
  open), *Listen* / *Stop listening* (an input no graph uses), *Test tone* (an output), *Revive*
  (silent; moved here from the side's line). Folding in stops listening, and so does an edit
  that leaves the device no input. Listening follows its input as a Device In does: a Line that
  closes (a revive on macOS and Windows) or a name that now opens another device is opened
  again, and listening stops if it has not opened within 5 s (unplugged).
- **Listen and the test tone** take a Line like a node, off the event loop. The tone: 440 Hz,
  -20 dBFS, 1 s, 10 ms fades, on every channel; its user leaves once it and what the device
  holds have played. Level and length confirmed by the owner in the live check (2026-12-02).
- **`Meters`** (BOOL, on): off, no route, no canvas, no row bar; the numbers and buttons stay.
  Turning it off releases the taps and the route of a fold-out already open at the next redraw.
- **Measured**: see the PR.
- **Live check, round 1 (2026-12-02).** Fold-out, Listen with the mic (meters, peak hold, clip
  mark), Stop listening, the test tone on the headset (level and length right), the row bar with
  a running graph, Revive in the fold-out: all passed.
- **Review (2026-12-03).** The owner's code review found 12 problems, fixed on the branch: the NaN
  above, listening on a closed or moved Line, the row bar never red, `cleanup()` depending on the
  state, Meters off keeping an open fold-out's route, false amber on a resumed side, frozen
  meters on a dropped stream, a Listen hint without a Listen button, and the tests and probe.

### Slice 4 notes

What decision 3 left open, as built (the owner, 2026-12-02: 1a):

- **Finding the device for `pactl`.** JACK names a device by PipeWire's description ("HyperX
  Virtual Surround Sound Analog Stereo"), `pactl` by its node name
  (`alsa_input.usb-…analog-stereo`). The revive reads `pactl list sources` (or `sinks`) in the C
  locale and takes the one whose `Description` is the JACK name; none or two, and it fails
  rather than guess. Then `pactl suspend-source <name> 1`, 0.3 s, `0`. No other command; a
  missing `pactl` or no Pulse server is a failed revive, with `pactl`'s own message
  (`haybale_audio/io/pulse.py`).
- **The sound systems decide.** `SoundSystem.revive(kind, device)` returns `True` once it
  revived in place (JACK), `False` when it can only open the stream again (PortAudio).
- **Under PortAudio** (macOS, Windows, Linux without JACK): the revive closes the Line, reads the
  devices again while no other Line is open (never on Linux, where restarting PortAudio can abort
  the process), and its users take a new Line. Meanwhile a user taking that Line waits
  (`Lines.reopen`, `DeviceAbsent`, "is being opened again"). An input unplugged while its Line is
  open, which PortAudio cannot see, is then opened again; while another Line is open PortAudio's
  list stays the old one, so the reopen may fail or stay silent, and health says which.
- **Once.** A Line is revived by itself once each time it goes silent or opens silent: not again
  until it has delivered or taken audio (`Line.cycled`, not silent), or its Line closed for any
  reason but the revive's own reopening. *Revive* tries again at any time while it is silent.
- **Health.** While a revive runs the side reads `…: silent, reviving` (`DeviceHealth.reviving`);
  after it, `working` once the device runs within `NO_AUDIO_SECONDS + 1` s, else `…: silent,
  revive failed: <why>. <the advice>`; "it still delivers no audio" when the revive ran but did
  not help. The badges show the same reason.
- **The button.** *Revive* on the side's line in the Audio Devices editor, for OPERATE, while
  the side is silent and no revive runs; the fold-out (slice 5) will carry it too.
- **Threads.** The revive runs on a thread of its own (`audio-revive`); a Line's change starts
  it from the Line's thread, holding only the state's lock, briefly; health reaches the UI on the
  event loop, as before.
- **Modes (the owner, 2026-12-02).** Each row's dot tells its device's mode: red, it does not
  work; light green (the success colour, lighter), available; dark green, in use. The editor's
  icon carries the red dot while a device does not work, else a dark green one while a device is
  in use, so a device in use shows with the editor closed.
- **Live check, round 1 (2026-12-02).** The headset mic played to the headset; replugging it
  with the graph running left nothing silent, so neither revive was seen live: the checks passed,
  the revive is tested with fakes only.
- **Live check, round 2 (2026-12-02).** The mode dots: available, in use with the editor closed,
  and does not work (unplugged) all passed.

### Slice 3 notes

What the decisions left open, as built:

- **Where the work runs.** The output Line's feeder thread (the one that fed each device before)
  sums its users' renders; each Device Out keeps its own `PullBuffer` (queue, drift control,
  Prefill). The input Line's callback copies each block once and puts that copy in every user's
  queue (half a second each); picking channels, resampling (`StreamResampler`) and reblocking run
  on each Device In's reading thread. No callback calls into the graph.
- **The Line opens the whole device**: all its channels, at the device's rate (the server's on
  JACK), input blocks of 256 frames. A stereo block on an eight-channel device plays on channels
  1–2; a Device In's Sample Rate other than the device's is converted, on JACK too.
- **Carrying on.** A Line whose stream the sound system ends closes; its users take a Line again
  by their saved name after the next change of the devices, or every 2 s (never twice within
  0.25 s), so System default follows a new default device. A device not plugged in when the run
  starts is waited for the same way (protokol §10.5); one not added still stops the run.
- **The grace period** (changed after live check round 3, the owner, 2026-11-30): the last user
  stops the Line's stream at once and the Line stays open, paused, for the grace period; the next
  user starts the same stream again. A paused stream runs no callback, so core's collection at
  the last graph's stop (about 75 ms holding the GIL) finds no stream that needs the interpreter.
  What the device still held is cut, as before slice 3.
- **PipeWire never cancels a client's thread**: before its first JACK client the library points
  its process at a PipeWire configuration of its own (`io/pipewire_config.py`): links to every
  file PipeWire would read, plus `jack.conf.d/99-haywire.conf` setting `loop.cancel = false`, in
  `~/.haywire/db/haybale_audio/pipewire/<hash>/`. Otherwise stopping a JACK client can cancel
  its thread inside a Python callback and hang the studio.
- **Health**: `working` while a Line plays or records, `closed` while it is paused, `silent` after
  2 s without a cycle (the PipeWire advice as the reason). A Line's own thread reports both; the change reaches the badges on the
  event loop.
- **Device Buffer**: `buffer_ms` per device in `audio-devices.toml` and the Add/Edit dialog, shown
  only for a device with an output; System default's is set on its own entry (decision 11, as
  changed). 300 ms, the node's old default, where none is set, and for names not added. A graph saved with a
  Device Buffer on the node loads unchanged: core skips a setting the node no longer has, so the
  value is ignored.
- **PortAudio**: every `Device watch` seconds, while no Line is open, the watch restarts PortAudio
  without the garbage-collection scan. An input unplugged while its Line is open shows `silent`
  and is not reopened under PortAudio, which cannot read its list again while a stream is open:
  revive (slice 4) is the remedy there.

### Slice 2 notes

- **A graph that opens shows its badges at once.** Opening does not assemble a graph, so the
  badge's first draw is scheduled onto the event loop when the node is made; where no loop runs
  (the docs command, tests) nothing reads the devices.
- **Every view of the node follows the devices.** A widget reads the devices when it is built.
  The badge redraws its node when the Device menu reads differently, even if the badge stays the
  same, and since #310 a redraw also rebuilds the panels showing the node. The same rule for
  protokol and models: haybale-protokol#35 and #307.
- **The watch's race** (folded in by the owner): a listing the watch thread read before a refresh
  stored a newer one is dropped (`_list` numbers each listing).

### Slice 1 notes

- **PortAudio's check moves to slice 3.** PortAudio tells whether a stream is open only by a full
  garbage collection over every live object (`_a_stream_is_open`), too costly once a second. Once
  every stream is a Line (slice 3), the manager knows which are open and the check is free. Until
  then PortAudio reads its devices again on refresh only, and the editor says so.
- **The watch starts at the first read of the devices**, not when the state is enabled, so the
  docs command and tests that enable every state open no sound-system client.
- Component files are named `devices_state.py` and `devices_editor.py`: the registry folder scan
  skips any file whose name contains `_dev` (`.insights/project_folder_scan_skips_dev_names.md`).
