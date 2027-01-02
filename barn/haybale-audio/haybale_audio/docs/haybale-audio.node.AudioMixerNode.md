# Audio Mixer

Sums several audio sources into one block per clock tick

Mixes live sources that run on their own flows.

Each source has its own input: connect its audio
output to the open input at the bottom and it gets a `Gain` and a `Mute`; a new open input appears
below. Removing an input from its pin menu removes its `Gain` and `Mute` with it.

An input collects every block its source delivers, at the source's own pace, until the next tick.
Wire an Audio Clock's Audio Event `Block Ready` to `Tick`. `Tick` is the moment to mix one block:
each tick takes what every input collected and mixes one block per input. The block that triggered
the tick sets the sample rate and block size of the output; it is not mixed in. The sources are the
numbered inputs. Inputs at another sample rate or block size are converted, and a source clock that
differs slightly from the tick clock is absorbed.

An input is mixed once its prefill is queued, and again after a stall; until then it is silent. The
sum is not limited, so loud sources can exceed ±1; the output has the most channels of any input, and
a mono input plays on all of them. An input holds 192 blocks between two ticks (about a second of
256-sample blocks at 48 kHz); when the ticks stop for longer, the oldest blocks are dropped and the
log counts them.

An input's buffer follows the load, as Device Out's does. When Haywire held the mixer, the
clock's catch-up ticks may reach it before its source's catch-up: the input runs dry once, a
dropout, then keeps the source's catch-up and plays a block and 20 ms more of silence first. It
has grown by the wait, and waits as long play clean. A wait in the first second (the device
opening) does not grow it. It grows by Audio's Buffer growth at most,
stays grown until no wait as long came for Audio's Drain delay, then drains back to its prefill
at Audio's Buffer drain; these apply from the next start. A wait over 0.5 s that the clock skips
(an Audio Clock or a File Player as the tick) is skipped by every input too: a source that keeps
its backlog, such as Device In, would otherwise play that much later for minutes. A second after
such a skip, an input its source left more than two blocks below what it held plays silence until
it holds that again: one short gap after the hold's own, in place of a dropout at the next wait.
An input that runs dry with no wait (its source stopped) plays again at its prefill.

The status is one word: Playing, Dropouts (an input ran dry twice within 10 s, and since), or
Idle. The numbers go to the haybale-audio log: each dropout with the wait, what the input held
and what it grew to; what a skip dropped, and the silence of a refill after it; and, at debug
level, every input's numbers.

Inputs:
    tick: Mix one block (wire it to the clock's Block Ready); the triggering block sets the output
    in_N: An input's audio, collected until the next tick
    gain_N / mute_N: An input's level and mute

Outputs:
    next: Control flow after a block is mixed
    mixed: The mixed block

## Inlets

- **Tick** · `AUDIO_EXEC` — Mixes one block; the triggering block sets the output's rate and size
- **In 0** · `ADD` — Connect a source's audio to add an input with its own Gain and Mute

## Config

- **Status** · `STRING` — What the mixer does now, in one word: Idle, Playing, or Dropouts while an input runs dry twice within 10 s. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Fires after each mixed block
- **Mixed** · `AUDIO` — The sum of the unmuted inputs, not limited to ±1

## Settings

- **Prefill** (mixer) · default `8` — Blocks an input queues before it is mixed: the least it holds. After a wait for a tick longer than that, the input grows by itself, by Audio's Buffer growth at most.
- **Status** (mixer) · default `'Idle'` — What the mixer does now, in one word: Idle, Playing, or Dropouts while an input runs dry twice within 10 s. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `tick` (`haybale-audio:type:AUDIO_EXEC`), `in_0` (`haywire-core:type:ADD`), `next` (`haybale-audio:type:AUDIO_EXEC`), `mixed` (`haybale-audio:type:AUDIO`), `mixer.status` (`haywire-core:type:STRING`)
- Settings: `mixer.prefill`, `mixer.status`
