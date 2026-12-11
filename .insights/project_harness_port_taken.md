---
name: A harness port another program holds
description: a browser-tier harness that "did not become ready within 60s" on one machine only: another program listens on a port of the checkout's block, so that worker's harness cannot bind and every test on it errors
type: project
---

# A harness port another program holds

**Symptom:** on one machine only, browser tests error with `Harness did not become ready within
60s`, every time, and always the same xdist workers' tests (a serial run too), while the
others pass. The harness log looks healthy; the `workspace_root not set` lines in it are
[project_harness_states_not_enabled.md](project_harness_states_not_enabled.md), not the cause.

**Cause:** [tests/ui/harness/ports.py](../tests/ui/harness/ports.py) gives each checkout a block
of 20 ports from a CRC of its path, in 10000-19999, and worker `gwN` its block's port N (a
serial run its first). Another program that listens on one of them, such as Dropbox, takes the
port first: the harness cannot bind, and the fixture's `/status` poll reaches the other program
and never gets a 200.

**Check:** `lsof -nP -iTCP:<port> -sTCP:LISTEN` for the block's ports (`harness_port(checkout,
"gwN")`). A worktree's path decides its block, so another worktree may not meet it.

**For one run:** a pytest plugin outside the repository that moves `harness_port` before the
harness conftest imports it, passed with `PYTHONPATH=.:<dir> uv run pytest -p <plugin> -m browser`:

```python
import tests.ui.harness.ports as ports

_orig = ports.harness_port
ports.harness_port = lambda checkout, worker: _orig(checkout, worker) + 10
```
