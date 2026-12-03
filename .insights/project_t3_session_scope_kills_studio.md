---
name: A T3 task's studio dies with the task's session
description: Fixed by studio.py starting the studio in a scope of its own on Linux (#334) and as a launchd job on macOS (#340). On Linux, T3 Code stops each agent session's systemd scope some time after the turn ends, killing everything the session started. On macOS, Stop on a turn kills the turn's background tasks and a studio a task started with them, detached or not. No crash, no core dump, nothing in the studio's log.
type: project
---

**On Linux, T3 Code runs each agent session in a systemd scope of the user's manager
(`app-t3code-agents-*.slice/t3code-claude-<id>.scope`) and stops that scope some time after
the session's turn ends. Every process the session started is in the scope's cgroup and is
killed with it, including a studio that `dev/scripts/studio.py start` left running in the
background.** `setsid` and `nohup` don't help, because the cgroup is not the process
session: `/proc/<pid>/cgroup` of a process detached with `setsid` still names the agent's
scope.

To the user, the studio is simply gone when they come to the live check. There's no crash,
no core dump, and the log ends at `NiceGUI ready`. In the user journal
(`journalctl --user`), the moment shows as `Stopping [systemd-run] …/claude … --resume=<session id>`
followed by `t3code-claude-<id>.scope: Consumed …`. In slice 3 of the audio device manager
(#317), this came about 30 minutes after the turn that posted round 4.

**Fixed in #334:** on Linux with systemd's user manager,
`dev/scripts/studio.py start` runs the studio in a scope of its own,
`haywire-studio-<folder>-<path hash>.scope`, beside the agent's rather than inside it, and
says so when it is done; `studio.py status` names the scope, and `studio.py stop` stops the
studio and the scope. Check it with:

```bash
python3 dev/scripts/studio.py status   # Scope:  haywire-studio-<folder>-<hash>.scope; …
cat /proc/$(cat .haywire/studio.pid)/cgroup   # …/app.slice/haywire-studio-<folder>-<hash>.scope
```

The trap is still there for a studio started any other way from a session
(`uv run haywire studio start`, `haywire-studio studio start`, a plain `uv run haywire`):
`studio.py start` then says the studio runs outside its scope.

## macOS

**On macOS the studio dies when someone presses Stop on a turn whose background task started
it**: T3 shows the thread *Working* while a task waits (a `run_in_background` Bash that
waits on the studio's pid, `t3_background_wait`), and Stop kills that task. A studio started
from the task dies one second later, although `start_new_session=True` gave it its own
process group and launchd (pid 1) as its parent. It died this way in the live check of
going-haywire/haybale-agents#16 (2026-12-03, 20:05:44 Stop, 20:05:46 task `[killed]`,
20:05:47 the studio's pid gone in `log show`).

What does **not** kill it, contrary to first suspicion: a session ending or restarting
(settling the thread, the next message). T3 then signals only the session's process group
(`kill -TERM 0`), which a detached studio has left. A detached process survives Stop too
when its starter exits at once; it dies when the starter lingers, as `haywire studio start`
does while it waits for the studio to answer: Claude Code then counts it among the task's
processes.

**Fixed in #340:** on macOS, `studio.py start` hands the start to launchd as a transient job
of the GUI domain, `haywire-studio-<folder>-<path hash>` (plist `.haywire/studio-job.plist`,
never in `~/Library/LaunchAgents`; `AbandonProcessGroup` so the studio outlives the job),
waits for it and prints its output. The studio is then never a descendant of the session.
`studio.py status` names the job, `studio.py stop` boots it out. Check it with:

```bash
python3 dev/scripts/studio.py status       # Job:    haywire-studio-<folder>-<hash>; the studio outlives …
launchctl print gui/$(id -u)/haywire-studio-<folder>-<hash> | grep -E '^\s(state|last exit)'
```

A studio started another way (`haywire-studio studio start`, `uv run haywire studio start`)
from a background task still dies on Stop; `studio.py start` then says it runs outside its
launchd job. When launchd refuses the job, `start` says so and starts a detached studio.
