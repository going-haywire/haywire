---
serve: developer
status: current
version: dev
doc_template: reference
scope: Read before starting a task as its lead — the brief's sections, to copy and fill in as the task's first message
see-also:
  - workflow.md
  - lead-and-tasks.md
---

# The brief

A lead starts each task with a brief as its first message (*Lead and tasks* in
[the workflow](workflow.md)). Copy the block, fill in every section, and write *none* where
nothing applies; a missing section is something the task has to guess. Issues, PRs and
threads in it are named as *Naming issues, PRs and threads* in
[the workflow](workflow.md#naming-issues-prs-and-threads) says.

```markdown
## Brief

**Issue:** [Issue-<N>](<issue URL>) <title>

**Branch:** <kind>/<name>

**Acceptance:**
- <what the task proves done, one point each: tests, checks, docs>

**Decided:** <choices already made, which the task does not re-open>

**Approved:** none | push and draft PR | … — commit locally until this line says more.

**Reserved for the owner:** <anything the task asks about, never decides: an architecture
choice, a public name, a new hook or script>

**Lead link:** <[<tag> ◆ lead](t3-thread://v2/<environment>/<thread id>) | herdr address>
Record it first: `python3 <core>/dev/scripts/worktree_setup.py --lead <link>`, the bare
`t3-thread://…` URL or the herdr address (skip when the session-start hook already names it).

**Read first:** docs/collaboration/workflow.md, the orchestrator's `<tool>-agent.md`,
<the plan or the files to start from>
```

**Approved** is the only place a task reads its limits from. The lead widens it with a
message naming the line ("Approved: push and draft PR"); the user, in the task's thread,
only as step 3 of *Lead and tasks* in [the workflow](workflow.md) says. A plan or question
for the user is a *Needs a decision* in the task's thread; the lead gets one line, never the
content (*Lead and tasks* in [the workflow](workflow.md)).
