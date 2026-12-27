---
name: widget-written-from-worker-thread
description: A port's widget is written from a worker thread; NiceGUI's outbox is not thread-safe
type: project
---

A node's worker writes its ports on its own thread, and a port's `DataField.on_changed` calls its
handlers on the writer's thread (`Event.invoke`). A widget on screen subscribes to that event, so
without a hop it updates NiceGUI elements from the worker thread.

NiceGUI's outbox is not thread-safe. On the event loop, `Outbox.loop()` iterates `self.updates`, the
elements waiting to be sent; `element.update()` adds to that dictionary from whatever thread calls it.
A call from another thread during the iteration changes its size, and the loop raises
`RuntimeError: dictionary changed size during iteration` (`nicegui/outbox.py`), which the error
ledger records with no hint of which element or thread (#456). It shows only under load: a graph
running a fast writer (a live webcam output, an audio meter) with its node on screen.

`BaseWidget` hands a write from another thread to the loop with `LoopScheduler`, one pending redraw
at a time, which reads the port's value when it runs; a write on the loop redraws at once
(`widget-canon.md`, *on_model_changed() always runs on the event loop*). So:

- Any other UI code that subscribes to a port's or field's `on_changed` itself needs the same
  hop: `on_event_loop()`, else `LoopScheduler().schedule(0, …)`.
- A test that writes a port from a thread waits for the widget (`tests.ui.user_wait.eventually`); the
  view is not updated when `set_value` returns.
- To check the thread an update comes from, record it at `client.outbox.enqueue_update`, the call
  that races (`tests/ui/widget/test_model_change_on_loop.py`).
