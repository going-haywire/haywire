---
serve: developer
status: current
version: dev
doc_template: guide
scope: Read when the session runs in T3 Code (the session-start hook says so) — how the lead and tasks, messages, the task view and merges run there
see-also:
  - ../workflow.md
  - t3.md
---

# T3 Code

How the lead and tasks of *Lead and tasks* in [the workflow](../workflow.md) run in
[T3 Code](https://t3.codes), the slot `dev/orchestrators/t3/` and the
repository's `t3.json` (ADR 0090). A T3 session carries `CLAUDE_CODE_ENTRYPOINT=t3-code`
and `T3CODE_THREAD_ID`; the session-start hook then names this file. T3's tools
(`t3_thread_*`, `link_pull_request`, …) load late: find them with the tool search.

## The places

- **The lead** is a T3 thread on the project root (the main folder).
- **A task** is a T3 thread in a worktree of its own, started by the lead with
  `t3_thread_launch`. T3 puts core worktrees under `~/.t3/worktrees/<repo>/`.
- **Titles** are the lead's to set, with `t3_thread_update` (*Names* in the workflow): its
  own `<tag> ◆ lead`, a task's `<lead tag> › <branch>`, `? ` in front while it waits on the
  user. A task never renames itself.
- **A link** to a thread is `t3-thread://v2/<environment>/<thread id>`; its last part is
  the id `t3_thread_send` takes. A reply or message writes it as `[title](t3-thread://…)`,
  since T3 shows a bare one as unclickable text. T3 shows it as the thread's title
  whatever the text, and a GitHub link as a chip that keeps its text: issues, PRs and
  threads are named as *Naming issues, PRs and threads* in
  [the workflow](../workflow.md#naming-issues-prs-and-threads) says, `[→](t3-thread://…)`
  after an issue or PR a thread handles.

## Created

The lead calls `t3_thread_launch` with a new worktree from `origin/master`, the branch
`<kind>/<name>` and the brief ([the template](../brief.md)) as the first message, its own
link on the *Lead link* line. T3 records no parent (`delegatedFrom` shows nothing), and the
setup T3 runs has no `--lead`, so the task records its lead first:
`python3 scripts/worktree_setup.py --lead <link>` (it only writes the lead file once a
setup ran); the session-start hook says so. A peer ("spin up a thread") gets no lead line,
only the other thread's link for messages. A new lead ("spin up a lead for <repo>") is a
peer thread on that repository's project root and names itself `<tag> ◆ lead`. The setup script from `t3.json`, once
imported into the T3 project (*The user's T3 settings*), runs
`python3 scripts/worktree_setup.py` when T3 creates the worktree (`runOnWorktreeCreate`).
`t3.json` sets `async: false` on it so that T3 holds the agent until it exits; T3 before 0.1.11
dropped that field on import (pingdotgg/t3code#40325). Either way the session-start
hook waits while the worktree's setup runs (up to 5 minutes). Do not run
the script again while T3's run is still going. A setup that has not started within 10 s never
runs (T3 runs no script in a worktree it re-creates); the hook then tells you to run it.

**A library task** runs like a core task: T3 creates the worktree in its own folder, and the
library's `t3.json` runs the setup through the library's main folder, which links core beside
the worktree before `uv sync` (*Parallel sessions* in the workflow). The library's committed
`.claude/settings.json` and `.mcp.json` then give the session its hooks and the Farmhand
bridge, with nothing to install. Its studio, the full one included, starts like a core
task's (*Parallel sessions* in the workflow).

## Messages

A task reports with `t3_thread_send` to the lead's thread id, in the form *Lead and tasks*
in the workflow gives, **before its turn ends** (*Decided* first): T3 may settle a thread at turn end, so a silent stop looks like done. The message arrives as
the lead's next input, no polling. The lead links each task's PR to the task's thread with
`link_pull_request`, so the thread shows it.

**Needs a decision** (the workflow's four steps): the lead renames the task `? <title>` and
marks it unread with `t3_thread_organize` (`mark_unread` works only once the task's turn
has ended).

## The view

`tasks.py` shows no session column for T3: T3 has no slot `agents.py`. The lead reads its
task threads with `t3_thread_list`, `t3_worktree_list` and the PRs linked to them.

## Merged

**Under T3 the lead sends nothing to a task thread after its PR merges**, which overrides
the workflow's "tell the task 'merged'" (*Finishing as the maintainer*, step 5, and *Lead and
tasks*). A message resumes the thread, and when its worktree is already gone T3 re-creates
the worktree and the branch from local `master` (#198). Instead the lead checks `master`'s
CI itself (step 4), then re-settles the thread, and the settle script runs `finish`.

The settle script from `t3.json`, once imported into the T3 project, runs each time a
worktree thread settles: from the main folder it runs `finish --require-pr <branch>`, which
removes the worktree and both branches, or removes a worktree left detached. `finish` refuses
before the merge, so an early settle removes nothing. With `--require-pr` a branch with no PR
stays too, even one with no commits of its own (a task whose work all landed in other
repositories): the lead finishes that one with a plain `finish <branch>` from the main folder.

**Re-settle after a merge.** A task thread can settle by itself before its PR merges (when
its last turn ends); the settle script then finds the PR unmerged and leaves everything.
So after each merge the lead unsettles the task's thread and settles it again, which runs
the settle script once more, now with the PR merged. A thread that has not settled yet
settles when its turn ends, and the script runs then.

A T3 brief therefore promises no "merged" message: the task's last report is *Ready* (or
*Blocked*, *Needs a decision*), and the settle script finishes it. If a branch is re-created
anyway (a crashed task, a user's message), `finish` still removes it as long as its only
extra commits are already on `origin/master`. A thread whose PR has merged does not go on:
its worktree is gone, so unsettling it starts no session. A follow-up is a new thread.

## The user's T3 settings

In every T3 session the session-start hook runs the slot's `doctor.py` and says what T3's own
settings lack; pass that list to the user in your first reply, before other work (T3 does not
display the hook's `systemMessage`), with the docs link the hook gives. The user changes them in
T3, as [T3 Code: setup](t3.md#setup) says. A project's `t3.json` scripts the user imports in the
app; never write them with `t3_project_update`, which reports success while T3 ignores the write
([T3 Code: things to know](t3.md#things-to-know)). When a worktree's setup never ran, the hook
says so: the scripts are probably not imported.

## A second machine

Setting the machine up: [second-machine.md](../second-machine.md). In T3 it is a linked
environment: `t3_thread_launch` with its `environmentId` starts a thread, worktree included,
on that machine. Its lead is a peer.
