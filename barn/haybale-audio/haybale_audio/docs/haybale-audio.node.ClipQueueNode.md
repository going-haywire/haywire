# Clip Queue

Holds audio clips until a flow takes them, one at a time

Holds clips pushed in by one flow until another flow pops them, in the order chosen.

Played one after another through a Clip Player, Clip Player's `On Finish` pops the next clip:

```text
Clip Event → Clip Ready → Clip Queue (Push), Clip → Clip
Clip Player (On Finish) ← Tick Event → Clip Queue (Pop) → Popped → Clip Player (Start)
```

`Pop` on an empty queue continues on `Empty`. The chain needs a first Pop while the player is
idle, such as from a Run Button; after that each clip's end pops the next.

Inputs:
    push: Add the clip on `clip` to the queue
    pop: Take the next clip, by `Order`, onto the `clip` outlet
    clear: Drop every clip in the queue
    clip: The clip to push

Outputs:
    pushed: Control flow after a push
    popped: Control flow after a pop that took a clip
    empty: Control flow after a pop on an empty queue
    cleared: Control flow after a clear
    clip_out: The clip the last pop took
    count: How many clips wait in the queue

## Inlets

- **Push** · `EXEC` — Signal for controlling execution flow between nodes
- **Pop** · `EXEC` — Signal for controlling execution flow between nodes
- **Clear** · `EXEC` — Signal for controlling execution flow between nodes
- **Clip** · `AUDIO_CLIP` — The clip to push

## Config

- **Status** · `STRING` — How many clips wait, and how many a full queue dropped. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Pushed** · `EXEC` — Signal for controlling execution flow between nodes
- **Popped** · `EXEC` — Signal for controlling execution flow between nodes
- **Empty** · `EXEC` — Signal for controlling execution flow between nodes
- **Cleared** · `EXEC` — Signal for controlling execution flow between nodes
- **Clip** · `AUDIO_CLIP` — The clip the last pop took
- **Count** · `INT` — Clips waiting in the queue

## Settings

- **Order** (queue) · default `'Oldest first'` — Oldest first plays clips in the order they came. Newest first takes the latest clip. Newest only keeps just the latest clip: a Push replaces the one waiting.
- **Max Clips** (queue) · default `16` — How many clips the queue holds; a Push to a full queue drops the oldest clip.
- **Status** (queue) · default `'Empty'` — How many clips wait, and how many a full queue dropped. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `push` (`haywire-core:type:EXEC`), `pop` (`haywire-core:type:EXEC`), `clear` (`haywire-core:type:EXEC`), `clip` (`haybale-audio:type:AUDIO_CLIP`), `pushed` (`haywire-core:type:EXEC`), `popped` (`haywire-core:type:EXEC`), `empty` (`haywire-core:type:EXEC`), `cleared` (`haywire-core:type:EXEC`), `clip_out` (`haybale-audio:type:AUDIO_CLIP`), `count` (`haywire-core:type:INT`), `queue.status` (`haywire-core:type:STRING`)
- Settings: `queue.order`, `queue.max_clips`, `queue.status`
