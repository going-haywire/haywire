---
name: uv lowest-direct resolution is undone silently
description: after a lowest-direct lock, a plain `uv sync` or `uv run` relocks at highest, and a lock already in lowest-direct mode keeps the versions it holds; set UV_RESOLUTION for every command and sync with --upgrade
type: project
---

The commands: [development.md, *Tests*](../docs/guides/development.md#tests) (the `floors`
job, [ADR 0095](../docs/adr/0095-a-dependency-floor-is-the-oldest-version-known-to-work.md)).

The trap behind them: a lowest-direct resolution is undone without a word, two ways. A uv
command without `UV_RESOLUTION=lowest-direct` sees a lock made in another mode and relocks
at highest, so the tests run the newest versions while you think they run the floors. A
lock already in lowest-direct mode keeps the versions it holds, so a lowered floor stays
unlocked until `--upgrade`. Check what got installed (`uv pip list`) before trusting a
green run.
