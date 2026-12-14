---
name: project-hot-reload-mixes-core-and-library
description: A commit that changes a haywire.core function and its barn caller together leaves a running studio mixed — the library reloads, core does not — and the result can be a silent wrong answer.
metadata:
  type: project
---

Hot reload replaces library (barn) modules only; `haywire.core` never reloads (ADR 0022,
[project_di_context.md](project_di_context.md)). A commit that changes a core function's
signature together with its library caller therefore leaves a running studio with the new
caller and the old function.

It need not raise. In #526, `fetch_wheel_doc(wheel_url, members: list[str], …)` became
`fetch_wheel_doc(wheel_url, member: str, …)`. The reloaded marketplace passed a string; the old
core function iterated it as a list of one-character member names, found none in the wheel,
and returned `None`. Library Detail showed no overview, with nothing in the log or the error
ledger, while a fresh studio and the tests were fine.

**Why:** a live check of the mixed studio reported a regression that did not exist.

**How to apply:** after a commit that touches `packages/haywire-core/`, restart the studio
(`python3 dev/scripts/studio.py stop`, then `start`) before a live check or a Farmhand check;
when a studio behaves unlike the tests after a core change, restart before debugging.
