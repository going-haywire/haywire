---
name: A studio started from a T3 session dies with it, unless studio.py started it
description: On Linux T3 Code stops each session's systemd scope after the turn; on macOS Stop on a turn kills the turn's processes, their descendants and process groups. A studio started any way but `dev/scripts/studio.py start` dies with them, with no crash, no core dump and nothing in its log. On macOS a launchd job escapes but is throttled and has no camera or microphone.
type: project
---

**Symptom:** the studio is gone when the user comes to the live check. No crash, no core
dump; its log ends at `NiceGUI ready`.

**The trap:** a studio started from an agent session dies with the session's processes
even when detached. On Linux, T3 Code stops the session's systemd scope
(`t3code-claude-<id>.scope`) some time after the turn ends, and the cgroup, not the process
session, decides what dies (`setsid` and `nohup` do not help). On macOS, Stop on a turn
kills the turn's process groups and every descendant, found by parent, so a studio in a
process group of its own still dies while its starter runs (`haywire studio start` waits
for the studio to answer). When the session ends after the turn, a studio in a session of
its own whose starter had exited died too; one forked twice, never a descendant, did not.

**The macOS escape that fails:** a launchd job (`launchctl bootstrap gui/<uid>`) is out
of the session's reach, but macOS runs it as a daemon, throttled (priority 20 in
`ps -M`, not 31: audio misses its ticks), and makes the job its own responsible process
(Homebrew's `Python.app`), which has no camera or microphone permission and cannot be
given one. A process started from the session, even forked twice, keeps the session's app
(T3 Code) as its responsible process, and with it the app's permissions (#443).

**How to apply:** start a worktree's studio only with `python3 <core>/dev/scripts/studio.py
start` (*Parallel sessions* in `docs/collaboration/workflow.md`), which runs it in a scope
of its own on Linux and forks it twice, into a session of its own, on macOS. A studio
started any other way (`uv run haywire studio start`, `haywire-studio studio start`, a plain
`uv run haywire`) still dies; on Linux `studio.py start` and `status` say when a studio runs
outside its scope. On Linux the kill shows in `journalctl --user` as `Stopping
[systemd-run] …/claude …` followed by `t3code-claude-<id>.scope: Consumed …`.
