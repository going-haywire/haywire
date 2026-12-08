"""The stall watchdog prints the stacks of a process that every thread is held up in."""

from __future__ import annotations

import pytest

from haywire.core.debug.stall_watchdog import condense_dump

_DUMP = """Timeout (0:00:00.040000)!
Thread 0x0000000000000001 (most recent call first):
  File "/usr/lib/python3.12/threading.py", line 355 in wait
  File "/usr/lib/python3.12/queue.py", line 171 in get
  File "/app/site-packages/watchdog/observers/api.py", line 379 in dispatch_events

Thread 0x0000000000000002 (most recent call first):
  File "/app/.venv/lib/python3.12/site-packages/watchdog/observers/fsevents.py", line 308 in run

Thread 0x0000000000000003 (most recent call first):
  File "/app/gc_freeze.py", line 44 in unfreeze_after_run
  File "/app/interpreter.py", line 245 in stop_execution
"""


@pytest.mark.unit
def test_the_report_keeps_the_busy_thread_and_drops_the_parked_ones():
    stacks, omitted = condense_dump(_DUMP)
    assert omitted == 2
    assert "unfreeze_after_run" in stacks
    assert "stop_execution" in stacks
    assert "fsevents" not in stacks
    assert "queue.py" not in stacks
    assert "Timeout (" not in stacks
