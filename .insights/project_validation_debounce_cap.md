---
name: validation-debounce-cap
description: A graph's validation batch waits for its marks to pause for 50 ms, but at most 250 ms after the first mark of its window, so a node that marks itself every frame rebuilds its card four times a second
type: project
---

Each `mark_*_dirty` restarts a graph's validation debounce (50 ms by default); the first mark after a batch also arms a cap five debounce periods later (250 ms, `_MAX_WAIT_PERIODS` in `core/graph/validation.py`), which later marks never restart. The batch runs at whichever comes first, and closes the window. Before #309 nothing capped the wait, and marks closer than the debounce postponed every batch of the graph until they stopped.

The cap keeps the graph updating, but a node that marks itself every frame still costs a batch, and a redraw of its card, every 250 ms:

- `replace_warnings` redraws only when the warnings differ (`NodeWarning` is a frozen dataclass), so a warning that holds costs nothing. One that flaps, or whose text carries a counter or a time, marks the node at every change.
- Per-frame news belongs in a value the card binds to, such as a status setting (`post_setting` in haybale-audio) or a progress field, which updates in place and marks nothing.

Symptom: a running graph whose cards and panels update only in steps of a quarter second, while a node's warning keeps changing. `tests/core/test_graph/test_debounce_under_a_stream.py` drives the debounce and the cap on a simulated clock.
