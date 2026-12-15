---
name: Hot reload mixes a changed core function with its reloaded library caller
description: Hot reload replaces barn modules but never haywire.core. A change to a core function and its library caller together leaves a running studio with the new caller and the old function, which can answer wrong without an error.
type: project
---

**Symptom:** after a commit that touched `packages/haywire-core/` and a library in `barn/`,
the running studio behaves unlike the tests and unlike a fresh studio: a feature returns
nothing or the wrong thing, with nothing in the log or the error ledger.

**Cause:** hot reload replaces library (barn) modules only; `haywire.core` never reloads
(ADR 0022, [project_di_context.md](project_di_context.md)). The reloaded caller then calls the
old core function. A changed signature need not raise: a `str` passed where the old function
takes a `list[str]` is iterated as one-character items, and a lookup by them finds nothing.

**How to apply:** after a commit that touches `packages/haywire-core/`, restart the studio
(`python3 dev/scripts/studio.py stop`, then `start`) before a live check or a Farmhand check.
When a studio disagrees with the tests after a core change, restart it before debugging.
