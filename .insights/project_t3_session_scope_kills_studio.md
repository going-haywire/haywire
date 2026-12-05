---
name: A studio started from a T3 session dies with it, unless studio.py started it
description: On Linux T3 Code stops each session's systemd scope after the turn; on macOS Stop on a turn kills the turn's background tasks and what they started. A studio started any way but `dev/scripts/studio.py start` dies with them, with no crash, no core dump and nothing in its log.
type: project
---

**Symptom:** the studio is gone when the user comes to the live check. No crash, no core
dump; its log ends at `NiceGUI ready`.

**The trap:** a studio started from an agent session dies with the session's processes
even when detached. On Linux, T3 Code stops the session's systemd scope
(`t3code-claude-<id>.scope`) some time after the turn ends, and the cgroup, not the process
session, decides what dies (`setsid` and `nohup` do not help). On macOS, Stop on a turn
kills the turn's background tasks and a studio one of them started, even in its own process
group, when its starter is still running (`haywire studio start` waits for the studio to
answer). A session merely ending does not kill a detached studio.

**How to apply:** start a worktree's studio only with `python3 <core>/dev/scripts/studio.py
start` (*Parallel sessions* in `docs/collaboration/workflow.md`), which runs it in a scope
of its own on Linux and as a launchd job on macOS. A studio started any other way
(`uv run haywire studio start`, `haywire-studio studio start`, a plain `uv run haywire`)
still dies; `studio.py start` and `status` say when a studio runs outside its scope or job.
On Linux the kill shows in `journalctl --user` as `Stopping [systemd-run] …/claude …`
followed by `t3code-claude-<id>.scope: Consumed …`.
