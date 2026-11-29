---
name: validation-debounce-uncapped
description: Each dirty mark restarts a graph's 50 ms validation debounce with no cap, so marks closer than 50 ms apart postpone every batch of the graph until they stop
type: project
---

`ValidationManager._schedule_validation` cancels the pending batch and schedules a new one at every `mark_*_dirty`. Nothing caps the wait. Marks that keep arriving less than the debounce apart (50 ms by default) postpone the batch until they stop, and nothing in that graph updates meanwhile: not the card that asked for the redraw, and not another node's edit, another session's included. #309 tracks the fix.

The usual cause is a node that marks itself every frame:

- `replace_warnings` redraws only when the warnings differ (`NodeWarning` is a frozen dataclass), so a warning that holds costs nothing. One that flaps, or whose text carries a counter or a time, marks the node at every change.
- Per-frame news belongs in a value the card binds to, such as a status port (`set_status` in haybale-audio) or a progress field, which updates in place and marks nothing.

Symptom: a running graph whose cards and panels stop updating, and whose edits seem lost until the stream stops. `tests/core/test_graph/test_debounce_under_a_stream.py` shows it on a simulated clock; its `xfail(strict=True)` test passes once a cap exists.
