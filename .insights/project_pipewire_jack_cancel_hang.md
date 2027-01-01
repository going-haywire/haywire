---
name: PipeWire's JACK layer cancels a Python callback's thread
description: pipewire-jack stops a client's realtime thread with pthread_cancel on jack_deactivate and jack_client_close; a JACK-Client process callback waiting for the GIL then dies holding the GIL's mutex and the whole process hangs (alive, nearly idle, no core dump). Haywire's JACK clients need loop.cancel = false.
type: project
---

**A JACK client with a Python process callback (JACK-Client) can hang the whole process when it
is deactivated or closed on PipeWire, unless its context has `loop.cancel = false`.**

PipeWire's JACK layer (`pipewire-jack/src/pipewire-jack.c`, checked at 1.6.9) opens every client
with `PW_KEY_LOOP_CANCEL = "true"`. `jack_deactivate` (and `jack_client_close`, which calls it)
stops the client's realtime thread (`data-loop.0`) with `pw_data_loop_stop`, as its first step;
with `loop.cancel` that is `pthread_cancel`, and nothing waits for a process callback that is
running. JACK-Client's callbacks are cffi callbacks: the thread takes the GIL to enter one, and
again after every C call that let it go (`port.get_array()`, a numpy copy). Waiting for it is
`pthread_cond_timedwait` in `take_gil`, a cancellation point: the cancelled thread unwinds there
with the GIL's mutex held, and every other Python thread blocks on that mutex for good. The studio
stays alive at about 1% CPU, answers nothing, and leaves no core dump.

It takes another thread holding the GIL just then, as a full collection does (core's
`unfreeze_after_run` at a run's stop holds it about 75 ms), so it is rare in one go and certain
over many stops. Found in slice 3 of the audio device manager (#297, #317): a stress of start and
stop cycles hung within 4 to 65 cycles.

How it was shown (gdb is allowed as the parent of the process, with `ptrace_scope = 1`):
`gdb -batch` running the program, a SIGALRM to stop it when stuck, and a Python breakpoint on
`_Unwind_ForcedUnwind` that logs the stack of each cancelled thread; the GIL's mutex owner (the
`__owner` field, at offset 8 of the `pthread_mutex_t` whose address the waiting threads hold in
`rdi`) names a thread that no longer exists.

The fix: `loop.cancel = false` makes `pw_data_loop_stop` stop the thread between cycles instead.
Only `context.properties` in a `jack.conf` (or a drop-in) can set it; `PIPEWIRE_PROPS` and
`jack.properties` come too late. haybale-audio (`haybale_audio/io/pipewire_config.py`, owner's
decision 2026-11-30) gives its own process a configuration folder in its library storage
(`~/.haywire/db/haybale_audio/pipewire/<hash>/`): links to every `*.conf` and `*.conf.d/*.conf`
PipeWire would read (shipped, `/etc`, the user's), plus `jack.conf.d/99-haywire.conf` with the
setting, and sets `PIPEWIRE_CONFIG_DIR` before the first JACK client opens. Nothing outside
Haywire's folder changes. What did not do:

- `PIPEWIRE_CONFIG_DIR` replaces every folder PipeWire reads, main files and drop-ins alike: a
  folder with only the drop-in makes every client fail to open, so the folder links everything.
- A drop-in in the user's `~/.config/pipewire/jack.conf.d/` with a rule on `client.name`
  (`context.properties.rules`) limits the setting to Haywire's clients, but the rules exist only
  from PipeWire 1.2, while the cancel is there since at least 0.3.48 (Ubuntu 22.04); and an app
  writing into another program's configuration is intrusive.

A real JACK server (jackd) waits for the cycle instead, and PortAudio (macOS, Windows) waits for
its callback: neither cancels.

**The tests hit it too, on a developer's machine** (#745, PR #739's finding F6). The session
library system enabled haybale-audio's devices state, whose watch thread opened `Haywire watch`,
`Haywire devices` and `Haywire probe` on the machine's PipeWire in every worker that read the
devices; a run of the non-browser tier hung in `tests/ui/slots/test_active_slot_css.py`, every
thread on a futex, with those JACK threads alive. CI has no sound server, so it never showed there.
Every `AudioDevicesState` of a test session now lists its devices through `NoSoundServer`, and
`tests/audio_clients.py` fails a test that imports `jack` or `sounddevice` without the
`sound_server` fixture (tests/README.md, *Home and network*). Sampling `pw-cli ls Client` during the
whole non-browser tier, `-n 4`: 44 clients from three of the four workers before, none after.
