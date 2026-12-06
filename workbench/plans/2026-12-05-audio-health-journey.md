# Audio health from the user's side: Device In and Device Out (haybale-audio) — design pass

Date: 2026-12-05 · Issue: [#349](https://github.com/going-haywire/haywire/issues/349) · Refs: [#342](https://github.com/going-haywire/haywire/issues/342) (real output latency, fixed in #350), [#343](https://github.com/going-haywire/haywire/issues/343) (one device both ways, revive tries again, fixed in #348), [#344](https://github.com/going-haywire/haywire/issues/344) (`missed`, fixed in #347), [#323](https://github.com/going-haywire/haywire/issues/323) (a callback without the GIL) · Evidence: [2026-12-04-audio-soak-results.md](2026-12-04-audio-soak-results.md) · Precedent: [2026-11-28-audio-device-manager.md](2026-11-28-audio-device-manager.md) (device health, badge, fold-out)

| Status | decided (the owner, 2026-12-05): D1 a · D2 b · D3 b · D4 a · D5 c · D6 a · D7 a · D8 a · D9 c, every recommendation. The hint sentences of §4 and the editor texts of D9 are drafts, worded with the owner when built. Slice 1 built in [#360](https://github.com/going-haywire/haywire/pull/360): the dropout hints as drafted, the device-state hints left as today's health reasons until slice 3. Slice 2 built in the same PR: `haybale-audio_status` (Farmhand) and a log line when a burst of dropouts starts and ends. Added on 2026-12-06 (the owner: 1 a · 2 a · 3 a): a *Counters* setting on each node, not promoted by default, promotable to config and outlet, holding the dropout counts as `name=count` pairs (`lost=0 overflow=0 missed_ms=0`; `stalls=0 late=0 dropped_frames=0 dropped_blocks=0`); the status line stays, `haybale-audio_status` stays. Then (1 a · 2 a · a): *Dropouts* only when a cause repeats (D3, amended); no dismiss; a master-vs-branch studio measurement at 40 ms before a macOS issue is filed (done: no difference, #366; the growing latency is #367). Then (1 c · 2 a): *Status* is a setting too, promoted to config by default (`promote_default`), promotable to an outlet; the other audio nodes follow in an issue; a graph saved before shows Status in the panel only until it is promoted by hand. |
|---|---|

Scope: Device In, Device Out, and the Audio Devices editor texts they feed. Counters stay
readable for the soak harness (`workbench/playground/audio-soak/`) and Farmhand. #343 already
dropped the "tried again in" text.

## Why

Today the two nodes show engineering counters on their status line
([`device_in.status_text`](../../barn/haybale-audio/haybale_audio/nodes/device_in.py),
[`device_out.status_text`](../../barn/haybale-audio/haybale_audio/nodes/device_out.py)):

```text
Listening 2 ch at 48000 Hz, blocks 256, latency 10.7 ms, lost 0, overflow 0, missed 0 ms
Playing 2 ch at 48000 Hz, queue 43 ms, period 960, stalls 0, late 0, dropped 0 — raise Prefill
```

Seven numbers, of which a user can act on three, and only after reading the docstring. Most of
the time they all read 0, so the line teaches people to ignore it; when one moves, nothing on
the card says whether it matters or what to change. This pass starts from the people who use
the nodes and what they need at each step, and only then decides where each signal goes.

## 1. Who uses Device In and Device Out

| | Who | Typical setup | What they need from the node | What they never need |
|---|---|---|---|---|
| **A** | First-time user | built-in mic → a few nodes → speakers, System default | "it works" at a glance; when not, *one* thing to do | period frames, counters, PortAudio errors |
| **B** | Live performer | audio interface, small Device Buffer, low Prefill, on stage | a glance: clean or not *right now*; which knob after the set | history in detail during the show; anything that blinks while clean |
| **C** | Installation running unattended | days or weeks, nobody watching, someone checks remotely or next morning | did anything happen, when, and did it recover by itself | live detail; a state that has decayed before anybody looked |
| **D** | Developer, soak harness, agent | BlackHole loopbacks, sweeps, Farmhand | every counter, per cause, readable by a program | the counters to be the user interface |

A, B and C look at the node card and the Audio Devices editor. D reads the objects
(`soak.py` reads `DeviceInput.lost` etc. directly), Farmhand's `inspect_node` (`studio_soak.py`
reads the `status` port through it) and the log.

## 2. The journey

Lanes in every diagram: **User**, **Node card** (status line + badge), **Audio Devices**
(editor rows and fold-out), **Manager** (`AudioDevicesState`: Lines, health, revive),
**Device** (PortAudio / JACK), **Farmhand / log**. ① ② … are the user's decisions.

### 2.1 Set up: add the node, pick the device, start

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node card
    participant E as Audio Devices
    participant M as Manager
    participant D as Device
    U->>N: add Device In (or Out)
    N->>M: badge refresh (health of "System default")
    M-->>N: closed → no badge, status "Idle"
    Note over U: ① keep System default, or pick a device
    U->>N: Device = "Focusrite"
    N->>M: health("Focusrite", input)
    alt not added / not plugged in
        M-->>N: badge (amber): reason + what to do
        N-->>U: "Not added on this machine. Add it in Audio devices."
        Note over U: ② open Audio devices → Add
        U->>E: Add
    else plugged in
        M-->>N: no badge
    end
    Note over U: ③ start the graph
    U->>N: Start
    N->>M: open Line
    M->>D: open stream
    alt opens
        D-->>N: blocks
        N-->>U: "Listening · 2 ch · 48 kHz · 11 ms"
    else refuses
        N-->>U: red error: "Device 'Focusrite': …" (error list too)
    else not there
        N-->>U: "Waiting for the device: not plugged in"
    end
```

What the user needs to see, per step:

| Step | Today | Needed (A, B) |
|---|---|---|
| Added, not started | `Idle`; badge if the device is bad | the same: this already works |
| Device In without Audio Event | `No subscriber` | the same plus the fix: *Connect an Audio Event.* |
| Started, clean | the counter line | that it runs, what it records/plays (channels, rate) and its latency |
| Started, device refuses | red error | the same: this already works |
| Started, device absent | `Waiting for the device: … Dropped N blocks.` (out) | what it waits for and that it carries on by itself; no block count |

### 2.2 Running, then a dropout, then recovery

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node card
    participant E as Audio Devices
    participant M as Manager
    participant D as Device
    participant F as Farmhand / log
    D-->>N: blocks, clean
    N-->>U: "Playing · 2 ch · 48 kHz · 42 ms" (no badge)
    D--xN: device ran dry (late +1)
    N-->>U: state Dropouts (amber badge), hint "The device ran dry. Raise its Device Buffer in Audio devices."
    N->>F: log once per burst: cause + counts
    E-->>U: row bar amber 2 s, fold-out "1 dropout"
    Note over U: ④ ignore (a one-off) or act after the set
    U->>E: Device Buffer 20 → 40 ms
    Note over N: no further dropout for the hold time (D3)
    N-->>U: back to "Playing · … · 62 ms", badge gone
    F-->>F: counters keep their totals since start
```

Each cause has exactly one hint, and the node shows only the worst one held (section 4).
A cause the user cannot act on still says so (*Haywire was busy*), so the user does not hunt
for a setting that does not exist.

### 2.3 The device goes silent, the revive (#343)

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node card
    participant E as Audio Devices
    participant M as Manager
    participant D as Device
    D--xM: no callbacks for 2 s (AUHAL -50, GIL hold, unplug)
    M->>M: Line silent → revive (tries again 1 s, 2 s … 30 s)
    M-->>N: health silent, reviving
    N-->>U: state Reviving (amber): "The device stopped delivering audio. Reviving it."
    E-->>U: row "Input · silent, reviving"
    alt revive works
        D-->>M: callbacks again
        M-->>N: working → badge gone
        N-->>U: "Listening · …" (a Dropouts hint may follow: the gap was missed input)
    else revive fails, keeps trying
        M-->>N: silent, revive failed
        N-->>U: state Not working (amber badge, danger tone D2): "The device delivers no audio. Is it plugged in, and not taken by another program?"
        Note over U: ⑤ check the cable / other program, or Audio devices → Revive
        U->>E: Revive (or replug)
    end
```

### 2.4 The installation, the next morning (C)

```mermaid
sequenceDiagram
    actor U as Caretaker
    participant N as Node card
    participant E as Audio Devices
    participant F as Farmhand / log
    Note over N: 03:12 one dropout burst, held for the hold time, then clean again
    U->>N: opens the studio at 09:00
    N-->>U: "Listening · …" (clean now)
    Note over U: ⑥ was the night clean?
    U->>E: fold-out: "3 dropouts · missed 120 ms" (since the Line opened)
    U->>F: log: "03:12 Device In 'Mic': input dropouts, Haywire was busy (3)"
    Note over U: ⑦ act (lighter graph, bigger buffer) or accept
```

The live node is the wrong place for history (B needs it to clear); the fold-out holds the
totals since the device opened and the log holds when. D3 and D7 decide how much of that the
node itself keeps.

### 2.5 The developer, the soak harness, an agent (D)

```mermaid
sequenceDiagram
    actor U as Developer / agent
    participant F as Farmhand
    participant N as Node
    participant L as log
    U->>N: soak.py reads DeviceInput / DeviceOutput attributes (unchanged)
    U->>F: inspect_node(Device In) — studio_soak.py reads status today
    F-->>U: status (state + latency) + warnings (the hint) + counters (D5)
    U->>L: grep the per-burst lines with cause and totals
```

`soak.py` is unaffected by any of this: it reads `lost`, `overflows`, `missed_frames`,
`underruns`, `late_writes` from the objects. `studio_soak.py` reads the `status` port through
`inspect_node` and needs the counters somewhere Farmhand reaches (D5).

## 3. Every signal, mapped

| Signal | Where it comes from | What it means | The user can | Goes to |
|---|---|---|---|---|
| **Device In** latency | `DeviceInput.latency` (PortAudio input latency) | input delay | lower Block Size | node (running line, D4), fold-out, Farmhand |
| `lost` | `DeviceInput.lost`: blocks dropped, the flow ran > 0.5 s behind | the graph cannot keep up | make the graph lighter | node: state *Dropouts*, hint "graph can't keep up"; counts: fold-out? (D6), Farmhand, log |
| `overflow` | PortAudio `input_overflow` | Haywire held up (GIL) | nothing (#323) | node: state *Dropouts*, hint "Haywire was busy"; counts: fold-out (already in `dropouts`), Farmhand, log |
| `missed` | `InputLine.missed_frames` from ADC-time gaps (#344) | input the device skipped (GIL) | nothing (#323) | as `overflow`; the ms figure stays in the fold-out (`missed 120 ms`) |
| channels, rate | the open Line | what is recorded | (confirms the Channels setting) | node running line |
| block size | setting | — | it is on the card already | drop from the line; Farmhand |
| **Device Out** queue ms | `DeviceOutput.queue_ms` | prefill held now | — | Farmhand, log; drop from the node |
| period | measured device period | frames the device takes at once | — | fold-out (already), Farmhand; drop from the node |
| `stalls` | `DeviceOutput.underruns`: queue ran dry, playback restarted | the graph delivered late | raise Prefill | node: state *Dropouts*, hint "raise Prefill"; counts: Farmhand, log |
| `late` | `OutputLine.late_writes`: the device ran dry | the device buffer is too small for the hold-ups | raise the Device Buffer | node: state *Dropouts*, hint "raise its Device Buffer"; counts: fold-out (already `dropouts`), Farmhand, log |
| `dropped` | `DeviceOutput.overruns`: blocks came faster than they play, or the device was away | usually the clocks; or nothing to play on | nothing | Farmhand, log only. Not on the node, not even while waiting |
| `queue_short` (`— raise Prefill`) | Prefill + Device Buffer < period + 20 ms | it *will* stall | raise Prefill | node: state *Dropouts* ahead of time? (D8), hint "raise Prefill" |
| output latency | queue + device buffer (real since #342/#350) | output delay | lower Prefill / Device Buffer | node running line (D4), fold-out, Farmhand |
| **Device health** `working`/`closed` | `AudioDevicesState.health` | fine | — | no badge (as today) |
| `not added` / `not plugged in` | health | the device is not here | add it / plug it in | node badge (as today), editor row (as today) |
| `silent` (first 2 s) | health | no callbacks | wait: the revive starts | node state *Reviving* (revive starts at once) |
| `silent, reviving` | health + `Revive` | the manager reopens it | wait | node state *Reviving*; editor row (as today) |
| `silent, revive failed: <why>. <advice>` | health | it stays dead, tries again | check the device / Revive | node state *Not working* + short advice; `<why>` (PortAudio text) to the tooltip/log (D9) |
| `error` (device list unreadable) | health | — | — | node badge + editor (as today) |
| Refusal on open | `report_failure` | the device refuses | the message says | red error, error list (as today) |
| Waiting for the device | `DeviceInput/Output.waiting` | absent at start or gone | plug it in | node state *Waiting*, no block count |
| Editor fold-out numbers | `SideNumbers.text()` | per device, not per node | — | stay: this is where device numbers live (see 5) |
| Editor row bar amber | `RowLevel` (clip or new dropout, 2 s) | — | — | stays |
| Editor icon dot | `unhealthy()` / in use | — | — | stays |

## 4. Proposed health states (node)

One state per node, the worst that applies, in this order. Names and wording are the owner's
(D1, D9); these are proposals.

| # | State (proposal) | When | Colour (design-guide §2.6) | Status line | Badge (hint) |
|---|---|---|---|---|---|
| 1 | **Error** | the device refused (`Refusal`), a run ended in error | `--hw-danger` (the existing error state) | `Error: …` | the error list, as today |
| 2 | **Not working** | health not healthy and no revive under way: not added, not plugged in at assembly, silent with a failed revive, device list unreadable | `--hw-danger` tone on the badge (D2) | as the state | the device reason + one action (table below) |
| 3 | **Waiting** | running, the device absent (`waiting`) | `--hw-warning` | `Waiting for the device: not plugged in` | — (the line says it) |
| 4 | **Reviving** | `silent`, revive under way | `--hw-warning` | `Reviving the device` | "The device stopped delivering audio. Reviving it." |
| 5 | **Dropouts** | a dropout within the hold time (D3), or `queue_short` (D8) | `--hw-warning` | running line, state word first | one hint for the worst cause |
| 6 | **Running** (`Listening` / `Playing`) | running, clean | none: plain `--hw-text-muted` label (a clean node is quiet) | `Listening · 2 ch · 48 kHz · 11 ms` | — |
| 7 | **Idle** / `Stopped` / `No subscriber` | not running | none | as today; `No subscriber` adds *Connect an Audio Event.* | — |

**Why no green for Running.** The design guide's `--hw-success` is for indicators, and a card
full of green dots says nothing; the editor already shows *in use* in green. Quiet when well,
amber when it needs a look, red when it does not work matches the editor's dot and row bar.

### The hint sentences (proposal, D9)

Dropout causes, worst first when several happened in the hold time (the one the user can act
on wins over the one they can't):

| Cause | Counter | Hint |
|---|---|---|
| graph can't keep up (in) | `lost` | **Input dropouts: the graph can't keep up. Make it lighter.** |
| graph delivers late (out) | `stalls`, `queue_short` | **Dropouts: the graph delivers audio late. Raise Prefill.** |
| device ran dry (out) | `late` | **Dropouts: the device ran dry. Raise its Device Buffer in Audio devices.** |
| Haywire busy (in) | `overflow`, `missed` | **Input dropouts: Haywire was busy.** |

Device states:

| Health | Hint |
|---|---|
| not added (here) | **Not added on this machine. Add it in Audio devices.** |
| not plugged in | **Not plugged in. It records (plays) once it is back.** |
| silent, reviving | **The device stopped delivering (taking) audio. Reviving it.** |
| silent, revive failed | **The device delivers (takes) no audio. Is it plugged in, and not taken by another program? Audio devices → Revive tries again now.** |
| device list unreadable | **The audio devices can't be read.** (detail in the tooltip / log) |

## 5. Where the raw counters live

| Place | What | For | Change |
|---|---|---|---|
| The objects (`DeviceInput`, `DeviceOutput`, `InputLine`, `OutputLine`) | every counter, since the node started / the Line opened | `soak.py`, tests | none |
| **Audio Devices fold-out** | per device side: rate, channels, period, latency, dropouts, missed ms (`SideNumbers.text()`) | A/B/C after the fact, per device | keep; add a tooltip naming each figure. Per-node counters (`lost`, `stalls`, `dropped`) are not per device and stay out (D6) |
| **Farmhand** | per node: state, latency, every counter by cause | agents, `studio_soak.py` | D5 |
| **Log** | one INFO line per dropout burst: node, device, cause, counts since start; revive lines as today | C (when), D | D7 |
| The node card | state, channels, rate, latency, one hint | A, B | this pass |
| The node's *Counters* setting | its dropout counts as `name=count` pairs, written only when they change | D (on the card when promoted to config), C (in the graph when promoted to an outlet) | added 2026-12-06 |

## 6. Decisions for the owner

Each with lettered options and a recommendation.

**D1. State names** (reserved for the owner).
- **a)** *Running* (shown as `Listening`/`Playing`), *Dropouts*, *Reviving*, *Waiting*, *Not working*, *Error*, *Idle* — words the editor already uses (`does not work`, `reviving`).
- **b)** Traffic-light words: *OK*, *Warning*, *Failed*.
- **c)** Audio-tool words: *Clean*, *Glitching*, *Lost device*.

**Decided: a** (the owner, 2026-12-05). Recommend **a**: each name says what happens, and *Reviving*/*Not working* match the editor
rows, so the node and the editor never use two words for one thing.

**D2. How the state shows on the card** (touches public API).
- **a)** Text only: the state word leads the status line; no colour.
- **b)** The status line leads with the state word, and the hint is a `NodeWarning` (as the
  device badge already is, `AudioDeviceBadge`, kind `audio-device`): one amber count badge whose
  menu holds the sentence. The device badge and the dropout hint merge into one warning per
  node, worst first. No new API: `NodeWarning.kind` is a free string and `replace_warnings` exists.
- **c)** As b, plus a tone on the status label (a new `LabelWidget` option, `--hw-warning` /
  `--hw-danger`): the line itself turns amber/red. New widget API.
- **d)** A new node health indicator in core (a dot in the header, every node could use it).

**Decided: b** (the owner, 2026-12-05). Recommend **b** now, **c** as a follow-up only if the badge proves too quiet on stage (B).
Note: today's badge is always warning-toned; *Not working* in danger tone would need c or a
`NodeWarning` severity (new API), so with b *Not working* is amber like the others and its
wording carries the difference.

**D3. How long *Dropouts* holds after the last dropout.**
- **a)** 2 s, as the editor's row bar (`HOLD_S`).
- **b)** 10 s.
- **c)** Until the graph stops, or the user clears it.
- **d)** 10 s live, and the node keeps a quiet "last dropout 03:12" in the badge menu until stop.

**Decided: b** (the owner, 2026-12-05). Recommend **b**: long enough to be seen at a glance (B), short enough to clear once fixed
(the user sees the change work). C's history goes to the fold-out and the log (D7); **d** only
if the owner wants history on the node.

**Amended (the owner, 2026-12-06): a cause shows only once it repeats**, in two reports (0.5 s
apart) within the 10 s. A single dropout is counted (Counters, Farmhand) and logged as a warning,
not shown. Measured on macOS at a 100 ms Device Buffer: one 8 ms input gap about every 30 s,
headless too, which lit the badge for 10 s each time. The warning is not dismissable: it clears
itself 10 s after the last dropout and on stop, and with this rule it only shows what is worth
acting on.

**D4. Which latency on the node.**
- **a)** Each node its own: Device In its input latency, Device Out queue + device (real since #350).
- **b)** Device Out only, as "≈ N ms out".
- **c)** None on the node; fold-out and Farmhand only.
- **d)** End to end (needs a measure across the graph; not available).

**Decided: a** (the owner, 2026-12-05). Recommend **a**, whole ms, as `· 11 ms`: it is the one number users tune (Block Size, Prefill,
Device Buffer), and both figures are now real.

**D5. Counters for Farmhand** (new public API either way but **a**).
- **a)** Leave them in the status port's text, after the state (status stays the agent's source) — the counters return to the card.
- **b)** A second config port `details` (StoreStrategy NEVER), hidden on the card; `inspect_node` reads it as it reads `status`.
- **c)** A haybale-audio Farmhand tool (`audio_status`): every device side's health and numbers, and every running Device In/Out's counters by cause, in one call.
- **d)** Log only; `studio_soak.py` reads `studio.log`.

**Decided: c** (the owner, 2026-12-05). Recommend **c**: it keeps the node clean, gives agents one call for both the editor's and the
nodes' numbers, and `studio_soak.py` switches to it. **b** is the cheaper fallback, but it is a
port on every node (owner-reserved: counters in the node's UI).

**D6. Whether counters stay anywhere in the node's UI** (reserved for the owner).
- **a)** Nowhere on the node; fold-out (per device), Farmhand and log only.
- **b)** In the badge menu under the hint, small: "since start: 2 late, 0 stalls".
- **c)** In the status label's tooltip.

**Decided: a** (the owner, 2026-12-05). Recommend **a**: the issue's point; the fold-out already answers "how many on this device".

**D7. Log policy.**
- **a)** One INFO line per dropout burst (the first dropout after a clean hold time, then a
  summary when the burst ends): node, device, cause, counts since start.
- **b)** A line every N seconds while running (a heartbeat with all counters).
- **c)** Nothing new.

**Decided: a** (the owner, 2026-12-05). Recommend **a**: it gives C the *when* without flooding a long run; D reads the totals in
Farmhand.

**D8. `queue_short` (the setting cannot work) before any stall happened.**
- **a)** State *Dropouts* with "Raise Prefill" at once, before a stall (as today's `— raise Prefill`).
- **b)** Only once a stall happens.

**Decided: a** (the owner, 2026-12-05). Recommend **a**: the warning is certain, and it names the setting before the user hears it.

**D9. The editor's health texts** (wording reserved for the owner).
- **a)** Row line short (`Input · silent, reviving`, `Input · silent, revive failed`), the
  failure's detail (PortAudio text, `it still delivers no audio`) and the Linux `pactl` advice
  move to the line's tooltip and the log; the fold-out keeps *Revive*.
- **b)** As today: reason, failure and advice on the row.
- **c)** As a, and the Linux advice drops the manual `pactl` steps, since *Revive* runs them.

**Decided: c** (the owner, 2026-12-05). Recommend **c**: *Revive* does what the `pactl` text tells the user to type; the row stays one
readable line; the detail stays one hover away for D.

## 7. Checks before building

- **`missed` at rest.** The ADC-time gap counter (#344) must read 0 on an idle machine, or the
  node shows *Dropouts* forever. Check it on the soak's `dur` axis before it drives the state;
  if it has a floor, count only gaps over two blocks.
- **The revive's first 2 s.** A Line is `silent` only after `NO_AUDIO_SECONDS`; the node shows
  *Running* with stale numbers until then. Acceptable (2 s), noted.
- **A torch-sized GIL hold** (5.4 s in the soak) makes a false *silent* revive: the node will show
  *Reviving*, then *Dropouts* (Haywire was busy). That is true, and better than today's 0 counters.

## 8. Slices, once decided

1. Health state and hint per node (pure functions over `DeviceInput`/`DeviceOutput` and health,
   unit-tested), the new status lines, the merged badge (D2 b), hold (D3).
2. Counters to Farmhand (D5) and the log (D7); `studio_soak.py` follows.
3. Editor texts (D9) and the fold-out tooltips.
4. Docs: the two node docstrings (their counter paragraphs), `AudioDevicesEditor`'s docstring,
   the generated docs.

## After #323 (a callback in C, without the GIL)

The design names causes, not counters, so #323 changes which counter feeds a cause and leaves
the people, the journey, the states, the hints and D1–D9 as they are.

| Part | After #323 |
|---|---|
| *Haywire was busy* (in) | Still needed, and it gets rarer: a GIL hold fills the C ring instead of skipping input, and only a hold longer than the ring loses audio. It is fed by a new ring-overflow count instead of `overflow` and `missed`; `missed` should read 0 on the C path and can stay as a safety check. |
| `late` → *raise the Device Buffer* | Same hint. The C output's ring is sized to the Device Buffer, so running dry still means Python did not refill it within that time. The count comes from the ring instead of `OutputLine.late_writes`. |
| `stalls`, `lost`, `dropped` | Unchanged: they belong to the graph, not to the callback. |
| Latency (D4) | Unchanged on the node; Device Out plays the Device Buffer exactly (`asked_latency` goes, per #323's comment). |
| *Reviving*, *Not working* | Unchanged for real silence (unplug, PipeWire's silent USB device, AUHAL -50 on one device both ways, which #323's comment says a C callback keeps). The false *silent* revive after a long GIL hold (torch, 5.4 s) goes away. |
| §7 checks | `missed` at rest and the long GIL hold no longer matter on the C path, but still do on the Python fallback. |
| D5 (counters to Farmhand) | More useful: the ring counts are new and need a place agents read. |

Two limits:

- **Linux first.** #323 ships manylinux wheels first and keeps the Python callbacks everywhere
  else, and macOS is where the soak lost input. Until macOS has the C callback, everything above
  holds there as written.
- **A duplex stream per device** (#323's comment, to decide during that rewrite) opens and
  revives both directions of one device together. Then a revive puts the device's Device In and
  Device Out in *Reviving* at the same moment; the states stay per node.

## Not in this pass

- Other audio nodes (Recorder, Clip Player …) and their status lines.
- #323 (a callback without the GIL): it removes the *Haywire was busy* cause, not this design.
- A core node-health indicator for every node (D2 d): its own issue if wanted.
