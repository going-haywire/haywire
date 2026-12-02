---
name: A T3 task's studio dies with the task's session
description: T3 Code (seen on Linux) runs each agent session in a systemd scope and stops it some time after the turn ends; every process the session started is in that scope, a studio detached by studio.py start included, and is killed with it. No crash, no core dump, nothing in the studio's log. A studio that must outlive the turn (a live check) starts in a scope of its own.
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

Start a studio the user will test in a scope of its own, beside the agent's rather than
inside it:

```bash
systemd-run --user --scope --collect --unit=haywire-studio-<branch> -- python3 dev/scripts/studio.py start
cat /proc/$(cat .haywire/studio.pid)/cgroup   # …/app.slice/haywire-studio-<branch>.scope
```

`studio.py stop` still stops it, and the scope disappears with its last process
(`--collect`). The workflow's *Live check* and `studio.py` don't do this yet.
