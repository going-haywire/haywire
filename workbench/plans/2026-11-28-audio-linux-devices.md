# Sound devices on Linux with PipeWire (haybale-audio)

Date: 2026-11-28 · Branch: `fix/audio-linux-devices` · Issues: [#288](https://github.com/going-haywire/haywire/issues/288) (main), [#279](https://github.com/going-haywire/haywire/issues/279), [#234](https://github.com/going-haywire/haywire/issues/234); context [#232](https://github.com/going-haywire/haywire/issues/232).

| Status | landed; decided 2026-11-28 (1a–8a, 9b, 10a, 11a, 12a, 13a–17a); live-checked: round 4b 5 passed, replug blocked by PipeWire's silent headset (#297) — [PR #298, *Live check*](https://github.com/going-haywire/haywire/pull/298) |
|---|---|
| Landed in | [#298](https://github.com/going-haywire/haywire/pull/298), `barn/haybale-audio/haybale_audio/io/jack_system.py`, `barn/haybale-audio/haybale_audio/io/portaudio_system.py`, `.insights/project_portaudio_jack_on_pipewire.md`; ADR 0099, `docs/haybale/audio/audio-arch.md` |

## Findings (measured on this machine, 2026-11-28)

Machine: Omarchy, PipeWire 1.6.9 with its JACK and Pulse layers, quantum 1024. sounddevice 0.5.6 on
the **system** `libportaudio.so.2` (PortAudio V19.7.0-devel). Probe scripts: the session's scratchpad
(`jackports.py`, `probe_in.py`).

### Host APIs and entries

PortAudio lists three host APIs: **ALSA** (34 entries), **OSS** (none), **JACK** (3). There is **no
PulseAudio host API**: it is newer than 19.7.0, so on Linux with the system PortAudio a specific
card under PipeWire can only be picked through its JACK entry.

| Kind | Entries (examples) | In / out | Usable under PipeWire |
|---|---|---|---|
| ALSA card (`hw:`) | `HDA Intel PCH: ALC1220 Analog (hw:0,0)`, `HyperX …: USB Audio (hw:4,0)` | real counts; the headset's mic is not listed at all (PipeWire holds it) | no: refused with the existing `-9985` advice |
| ALSA plugins | `default`, `pipewire`, `pulse`, `sysdefault`, `jack`, `dmix`, `surround51`, `lavrate`, `a52`, … (24) | `default`/`pipewire` **128 / 128**, `pulse` 32 / 32, rate **44100** | `default`, `pipewire`, `pulse`: yes, follow PipeWire's default source/sink |
| JACK client | `HyperX Virtual Surround Sound Analog Stereo`, `Built-in Audio Analog Stereo` | **4 / 2**, 48000 | yes |
| JACK client (app) | `Quickshell Peak Detect/quickshell` | 2 / 2 (the app's monitor only) | yes, but it is an app, not a card |

**Duplicates.** Names never repeat across host APIs (the ALSA card is `…: USB Audio (hw:4,0)`, the JACK
client `… Analog Stereo`), so `_device_names`' de-duplication by name never fires; each card appears
once per host API, and only one of the two works.

### The default device

`System default` (device `None`) is PortAudio's default, ALSA `default` (index 33), which goes to
PipeWire's default source/sink. It reports **128 input channels at 44100 Hz** while PipeWire runs
48000. With *All device channels* Device In opens 128 channels: channels 0–1 carry the microphone,
**126 are silent** (measured), and PipeWire resamples to 44.1 kHz. `pulse` does the same with 32.
(PR #233 noted the 128, *"it works"*; its soak's round 1 status read `Listening 128 ch`.)

### The JACK entry's channels (#288)

PipeWire's JACK layer names one client after the card, holding both the source and the sink. With
libjack (ctypes, `jack_get_ports("^<client>:.*", JackPortIsOutput)`, the call PortAudio's JACK
host API makes) the client's output ports, in order, are:

```
HyperX Virtual Surround Sound Analog Stereo:capture_FL   flags 22 (output|physical|terminal)
HyperX Virtual Surround Sound Analog Stereo:capture_FR   flags 22
HyperX Virtual Surround Sound Analog Stereo:monitor_FL   flags 2  (output)
HyperX Virtual Surround Sound Analog Stereo:monitor_FR   flags 2
```

PortAudio connects its inputs to the first N of them. Measured with `pw-link -l` while open:

- *All device channels* (4): `in_0/1 ← alsa_input…:capture_FL/FR`, `in_2/3 ← alsa_output…:monitor_FL/FR`.
- *Channels 2*: `in_0/1 ← capture_FL/FR` only: the microphone, no loop.

So on a PipeWire card entry the capture channels come first and the output monitor takes the last
*outputs* channels: microphone channels = inputs − outputs (4 − 2). PortAudio passes no port names,
so the node cannot name the channels without its own libjack client, which the brief excludes.

### A failed open blocks the refresh (#279)

Reproduced with the real PortAudio: Device In on `ALC1220 Alt Analog (hw:0,2)` at 12345 Hz is refused;
while the `Refusal` lives, `_a_stream_is_open` is `True` and `refresh_devices()` returns `False`.
The half-made `sd.InputStream` (its `_ptr` still the `PaStream**` of the failed open, `closed` False) is
reached only through the PortAudioError's traceback (`__init__`'s frame holds `self`), which
`raise … from exc` keeps alive in the `Refusal`; the node's error record keeps the `Refusal`. Once
nothing holds it, the scan finds no stream.

**"No blocks after the first run".** Not reproduced: four start/stop runs in one process each delivered
blocks on `System default` (69–72 per 0.5 s), the HyperX and the Built-in JACK entries (96 per 0.5 s).
The issue's status `Listening …` (the short form, which `hb_report` replaces after the first delivered
block) means the PortAudio callback never ran. That session had a hot-plug that PortAudio never saw,
because every refresh was refused: likely stale PortAudio state, which the #279 fix lets a refresh clear.
The live check repeats the hot-plug (below).

**Found in the live check (2026-11-28).** The user ran the graph on the headset, stopped it, unplugged
the headset, started (refused, as it should be), stopped, plugged it in and started without a
refresh: no error, no audio, and then the run hung. After the plug-in, PipeWire left the headset's
microphone stopped (`pw-record` from it: 0 bytes; kernel: `cannot get freq at ep 0x81`). It was
the default source, so no JACK client of any program got a cycle (a raw libjack client linked to it:
0 process calls). PortAudio's JACK host API waits for the server's next cycle to open, start and stop
a stream, and that wait never ends. A stack dump of the studio showed Device In's start inside
`Pa_OpenStream`, holding `_PORTAUDIO`, with every refresh waiting behind it, and the next start
refused as "a previous run is still stuck". This is the "no blocks after first run" of #279.
A fence came first: every call into PortAudio on a thread of its own, given up after 5 s.

**Round 2.** `systemctl --user restart pipewire` followed by a refresh crashed the studio. PortAudio's
JACK host API ends by calling `jack_deactivate` on its client, which fails once the old server is
gone, and `pa_jack.c:867` asserts. It asserts too (`:869`) while a call still waits in it. A second
fence followed (no PortAudio restart after a server restart, or while a call waits).

**Round 3, and why the fences were dropped.** With the fences, a replug still left the studio's
sound blocked: a given-up call holds PortAudio for up to 10 minutes (`pa_jack.c` `WaitCondition`),
and after a PipeWire restart only a new process reaches the server. Every failure needed a new
special case, and none made the device work again. Two findings settled it:

- The dead headset is PipeWire's or the USB device's, not Haywire's: with no Haywire process
  running, `pw-record` from it got 0 bytes and quickshell stalled on it. This happened after every
  replug that day. Switching the card's profile off and on revives it (`pactl set-card-profile
  … off`, then back), as does restarting PipeWire.
- PortAudio's JACK host API turns one dead device into a dead process. It holds one JACK client
  for the whole process, and `OpenStream` (`AddStream`), `StartStream`, `StopStream` and
  `CloseStream` (`RemoveStream`) each wait for that client's next cycle. It waits on open, before it
  links any port, so the client follows PipeWire's default device. A fresh process hung opening the
  *built-in* card while the dead headset was the default source. A raw libjack client opened,
  activated, linked and closed in 0.00 s each in the same state, and linked to the built-in mic it
  ran.

Decided (11 a, 12 a below): JACK directly on Linux, one client per stream; the fences dropped.

### Device Out's period and queue (#234)

Device Out writes in 256-frame chunks with blocking writes. Polling `write_available` between
writes shows the device taking frames in bursts of one period:

| Entry | Device Buffer asked | `stream.latency` | Burst (period) |
|---|---|---|---|
| ALSA `default` | 300 ms | 300 ms | 2048 (every 48 bursts / 2 s) |
| ALSA `default` | 50 ms | 50 ms | 512 |
| JACK `HyperX …` | 300 ms / default | **10.7 ms** (512 frames) | 1024 (= PipeWire quantum) |
| JACK `Built-in …` | 300 ms | 10.7 ms | 1024 |

The median of the last bursts is stable (also with a GIL-heavy thread). A blocking write hides the
burst (the device's room arrives while the thread waits), so the feeding thread must poll
`write_available` and sleep `WAIT_SECONDS` while it is below a chunk instead of blocking.

Also found: on a JACK entry **Device Buffer has no effect** (PortAudio's JACK ring stays 512 frames,
10.7 ms, whatever is asked), so it protects nothing there; worth a docstring line. The Audio Mixer's
`PullBuffer` meets no device period (its master tick is the graph's), so #234 does not apply to it.

### #232 on Linux

Part 1 (Device In) merged in PR #233 with fake-backend tests and docs; part 3's soak passed on Linux on
3.12 and 3.13 (JACK HyperX, 0 lost). Open on Linux: #288 (that soak recorded 4 ch, monitor included),
the 128-channel `System default`, #234's period, #279. Part 2 is haybale-speech, not here.

## Plan

Everything in `haybale_audio/io/device.py` behind the existing backends; the nodes only show it.

1. **#288** (decision 1): `SoundDeviceInputBackend.device_info` returns the input channel count
   without the output monitor for a PipeWire JACK card entry: JACK host API, PipeWire running
   (`$XDG_RUNTIME_DIR/pipewire-0` exists), inputs > outputs > 0 → inputs − outputs. *All device
   channels* then records the microphone. Device In's status says what was left out:
   `Listening 2 ch at 48000 Hz (output monitor left out), …`. The entry names stay as they are.
2. **System default** (decision 2): *All device channels* records 2 on an ALSA plugin entry that reports
   an open-ended count (ALSA host API, no `(hw:` in its name, 32 or more channels): `default`,
   `pipewire`, `pulse`, `sysdefault`, `lavrate`, `samplerate`, `speexrate`. A choice of `1`/`2` is unchanged.
3. **#279** (decision 4): both backends raise the `Refusal` from the PortAudio error with its
   traceback dropped (`from exc.with_traceback(None)`): the message and the cause stay, the half-made
   stream goes. The `gc` scan stays (hot reload).
4. **#234** (decision 3): `DeviceOutput._feed` polls `write_available` (waits `WAIT_SECONDS` while it
   is below a chunk, as it already does while the audio is late), records each increase, and exposes
   `period_frames` (median of the last 32) and `queue_ms` (depth ÷ rate). Status:
   `Playing 2 ch at 48000 Hz, queue 43 ms, period 1024, stalls 0, late 0, dropped 0`, with
   `— raise Prefill` appended while the queue target is below one period + 20 ms. Prefill keeps its
   name and meaning.
5. **Tests** (fake backends, `tests/audio`): a fake `sounddevice` whose `InputStream.__init__` leaves a
   half-made stream and raises → the `Refusal` kept alive → `refresh_devices()` is `True` (fails today);
   the same for output. `device_info` channel counts for a PipeWire JACK entry, a real JACK entry, an
   ALSA plugin and an ALSA card (a fake `sd.query_devices` / `query_hostapis`). The fake output stream
   gets bursts: the measured period and the status text.
6. **Docs**: node docstrings (Device In: which channels a JACK entry records; Device Out: queue,
   period, the Prefill rule `Prefill × block ≥ period + 20 ms`, Device Buffer on JACK), then
   `haywire docs barn/haybale-audio` (README, node pages), OVERVIEW and QUICKREF.
7. **Live check** (one Questionnaire at the end): Device In on the HyperX JACK entry, *All device
   channels* → 2 ch, nothing played comes back; `System default` → 2 ch; Device Out status shows
   period 1024 and the queue; start Device In with the headset unplugged (refused), plug it in, refresh
   (the headset appears), then start/stop three times, each delivering blocks.

Not proposed (reserved): renaming or dropping menu entries (the 24 ALSA plugins, `hw:` entries,
app clients like Quickshell); Prefill → `Queue (ms)`.

## Decisions

1. **#288, the JACK card entry's channels.**
   a. *All device channels* leaves the output monitor out on a PipeWire JACK card entry (inputs −
      outputs), and the status says so. Saved graphs on such an entry record 2 ch instead of 4.
   b. No change in what is recorded; the status and the description name the layout ("2 capture + 2
      output monitor; choose Channels 2 for the microphone").
   c. Leave JACK entries out of the input menu: on this PortAudio there is no other way to pick a card.
   Recommended **a**: the loop is the bug, and 2 ch is what the user picked the card for.
2. **System default's 128 channels.**
   a. *All device channels* records 2 on ALSA plugin entries reporting 32 or more channels.
   b. Leave it (126 silent channels, documented).
   Recommended **a**: 126 silent channels reach every downstream node and clip for nothing.
3. **#234, Prefill.**
   a. Show `queue … ms, period …` and the *raise Prefill* hint; Prefill stays in blocks.
   b. Also replace Prefill with `Queue (ms)` now, migrating saved graphs (Prefill × block → ms).
   c. Keep Prefill, but hold the queue at least one measured period + 20 ms whatever it says.
   Recommended **a**: it makes the trap visible with no saved setting changed; b can follow as its own
   change.
4. **#279, how a failed open stops counting.**
   a. Drop the PortAudio traceback when raising the `Refusal`; keep the `gc` scan.
   b. Keep only the streams the backends opened, weakly referenced; it resets on hot reload, the
      reason the scan exists.
   Recommended **a**: one line per backend, and the scan stays right across reloads.

Recommended: 1 a · 2 a · 3 a · 4 a

## Decided (2026-11-28, the user)

1 a · 2 a · 3 a · 4 a, and after the follow-up questions:

5. a: while a Linux sound server runs, the menus offer System default and the server's entries
   (JACK, PulseAudio host APIs) only; a saved entry no longer listed stays, marked *not listed*.
6. a: each entry's label says what it delivers (`— 2 in · 48 kHz`); the saved value stays the name.
7. a: Channels is a menu you can type into, following the device: counts, pairs, typed ranges and
   lists counted from 1 (`4-8`, `1,3`). The device opens up to the highest; Device In keeps those.
8. a: no channel names (they need PipeWire itself, a second listing mechanism).
9. b: the Windows filter is built now (WASAPI and ASIO only, System default is WASAPI's, WASAPI
   converts the rate), with an issue for testing it on a Windows machine.

**Built differently from the plan:**

- #279 needed two things: the traceback drop, and a `gc.collect()` before the scan. sounddevice's
  callback closure keeps the failed stream in a reference cycle until the collector runs.
- The period is measured from the room the device frees after the feeder found it full (JACK), or
  while it still holds audio (ALSA with a large buffer). Room freed while it drains says nothing.
  `raise Prefill` shows while prefill + the device's buffer < period + 20 ms.
- A bare number in Channels stays a count (`2` = channels 1–2), so saved graphs keep their meaning
  and nothing needs migrating; ranges and lists name channels. Decision 10 a, the user, 2026-11-28.

## Decided (2026-11-28, round 2, the user)

11. a: on Linux, a JACK sound system wherever a JACK server answers (PipeWire's JACK layer or
    JACK), through JACK-Client, with one client per stream. PortAudio stays for macOS, Windows, and
    Linux without a JACK server. This reverses the brief's "no second mechanism for device
    listing" on Linux. The user, on the layer: "it is fine if we need an abstraction layer that
    gives three different approaches for the three os we want to support."
12. a: one PR. The two fence commits are dropped and never merged.

## Design: one sound system per operating system

`haybale_audio.io`:

| Module | What it holds |
|---|---|
| `streams.py` | The protocols: `OutputStream`/`OutputBackend`, `InputStream`/`InputBackend` (as before, plus `failure`), and `SoundSystem` (`entries`, `refresh`, the two backends). |
| `sound_system.py` | `sound_system()`: Linux → `JackSystem` when a JACK server answers (a 3 ms probe, made at each call, no state kept), else `PortAudioSystem`; macOS and Windows → `PortAudioSystem`. |
| `jack_system.py` | JACK: entries from the live port list (one per client; input channels are the ports one reads, less `monitor_*`; this library's own `Haywire …` clients left out; System default is the first physical port's client, which PipeWire lists first). One client per stream: input re-cut to the asked block size whatever the period; output plays from a lock-free ring the feeder fills, holding the Device Buffer and at least two periods, so the room grows a period at a time and the period is measured as before. A stream's `failure` is set when the server stops or the device's ports go away (PipeWire runs an unlinked client on another clock, so an unplugged device would otherwise deliver silence). |
| `portaudio_system.py` | PortAudio, moved unchanged from `device.py` and `devices.py`: the catalogue per platform, the #279 refresh, the WASAPI filter. |
| `devices.py` | What both share: `DeviceEntry`, `label`, `find`, `sound_server`. |
| `device.py` | `DeviceInput`, `DeviceOutput` and the menus, on the chosen system. New: a device that delivers or takes no audio for 2 s, or whose stream the sound system ends, raises a `Refusal` saying what to try (on Linux: switch the card's profile off and on, or restart PipeWire). |

Nodes: Device In closes a recording that ended on its own at once, shows the reason on its status
and records it in the error list (`report_failure(..., refusals_fail=True)`); a new start first
frees what an ended recording held. Device Out shows such a `Refusal` on its status and raises it.

Measured on this machine through JACK: a stream opens in 11 ms and closes in 1–2 ms; 189 blocks of
256 a second; period 1024. With the card switched off during a run, both streams end within 0.5 s
with "the device went away (was it unplugged?)"; a start while it is gone is refused ("no such
device. Is it plugged in?"); once it is back the next start works without a refresh. No
`Haywire …` client is left in PipeWire afterwards.

Changed for users: on Linux the Device Buffer is honoured (PortAudio's JACK entries held about
11 ms whatever was asked), so the default 300 ms delays the sound by that much; 0 gives two
periods (43 ms). Every device runs at PipeWire's rate, and Device In refuses another.

## Decided (2026-11-28, round 3, the user)

After the round 4 live check: every replug left the headset silent in PipeWire itself (`pw-record`:
0 bytes, no Haywire process involved). **Suspending and resuming the source revives it**
(`pactl suspend-source <name> 1`, then `0`), lighter than switching the card's profile; the graph
then played again in the same studio without a refresh or a restart.

13. a: this PR finishes as it is; an audio device manager, like haybale-protokol's, follows in its
    own design round, pull request and issue:
    [2026-11-28-audio-device-manager.md](2026-11-28-audio-device-manager.md).
14. a: in the manager, System default needs no setup; named devices are added there.
15. a: the revive lives in the manager, with health, badges and reconnecting. This PR only advises:
    the no-audio error now names suspend and resume (`pactl suspend-source`/`suspend-sink`) beside
    the profile switch.
16. a: the Device Buffer is honoured on Linux, as on macOS and Windows.
17. a: monitoring is a fold-out per device in the manager's editor (health, meters per channel,
    listen, test tone), modelled on haystack's flow meters.
