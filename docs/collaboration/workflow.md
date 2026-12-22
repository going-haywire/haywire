---
serve: developer
status: current
version: dev
doc_template: guide
scope: Read before the first branch, commit, push or gh pr command of a task in an org repository — branches, pull requests, CI, live check, merge, finish, releases, parallel sessions, lead and tasks
see-also:
  - basics.md
  - second-machine.md
  - orchestrators/index.md
---

# Working through branches and pull requests

The rules are in [Contributing](contributing.md) (the agent-only ones in CLAUDE.md,
*Git and pull requests*); the reasons and traps in
[.insights/project_pr_workflow.md](https://github.com/going-haywire/haywire/blob/master/.insights/project_pr_workflow.md). This page
is the how. Its commands write `<core>` for the core clone: `.` in core, `../haywire-repo` in an
org library.

**Your role** is in the session's opening context, from the `SessionStart` hook: *maintainer*
when this GitHub login can write to `going-haywire/haywire`, *contributor* otherwise or when
that could not be checked. Shared steps apply to both; where the steps differ, follow your
role's. Without that line (the hook did not run), check it yourself:
`gh repo view going-haywire/haywire --json viewerPermission` (ADMIN, MAINTAIN or WRITE make a
maintainer).

**In a library repository** (`going-haywire/haybale-*`): read `going-haywire/haywire` below as the library's own repository and
`master` as its default branch, except for introductions, which live in core. What differs
is in *In a library repository* at the end.

## Asking the user for a decision

Every time the user has to decide or review something — a PR to merge, an option to
pick, a failure to judge — hand them everything needed to decide in one look. They
should never have to go and find it.

- **Link it.** A PR, an issue or a thread: as *Naming issues, PRs and threads* below
  says. A CI run: its URL (`gh run view <id> --json url --jq .url`). A local file: a
  markdown link with the line, `[name.py:42](path/to/name.py#L42)`. A diff: the PR's *Files changed* URL
  (`<pr-url>/files`).
- **Number every decision** (1, 2, 3) and letter its options (a, b, c). Each says what
  is decided, the options, and your recommendation with a one-sentence reason. No
  question stays in running text: every question gets a number.
- **Put the evidence next to it:** test results, the failing check, the measured
  number, the relevant lines. Quote briefly; link the rest.
- **End with the recommendations**, one line, so the user can answer by number:
  `Recommended: 1 b · 2 a · 3 yes`.
- **"Go" accepts every recommendation.** The user names a number only where they
  differ: "go, but 2 a".

A PR ready to merge is reported as: its link, one line on what it changes, the CI result
with the run's URL, anything the user should look at first (with links), then the
question.

### Naming issues, PRs and threads

The same in every reply, report and message, so the user never looks up what a number is
or which thread owns it:

1. **An issue or PR is a link**, never a bare `#N`: `[PR-541](url)`, `[Issue-517](url)`;
   a library repository's `[PR-20 (visiongraph)](url)`.
2. **A thread is a link**, never its name as plain text, a lead's included.
3. **An issue or PR a thread handles is followed by that thread's link**,
   `[→](<thread link>)`, unless the thread is settled and its worktree removed.
4. **An issue no thread owns** gets its title once, after its link.
5. **Name an issue or PR only when it needs the user's attention**; otherwise the thread's
   link alone (it names the PR).

`Ready: [PR-541](https://github.com/going-haywire/haywire/pull/541) [→](t3-thread://…) the drag fix, CI green.`

Each orchestrator's page (`orchestrators/<tool>-agent.md`) says what its thread link is.

## Starting a task

**Maintainer**, in the main folder alone (side by side: *Parallel sessions*):

```sh
git switch master
git pull --ff-only
git switch -c <kind>/<short-name>        # kind: feat, fix, chore, docs, test
```

**Contributor.** The clone's `origin` is the user's fork and `upstream` is
`going-haywire/haywire` (`gh repo fork going-haywire/haywire --clone` sets both up). Before
the first commit, check the two gates in [Contributing](contributing.md):

1. **The introduction.** Does the user have an accepted one?

   ```sh
   gh issue list --repo going-haywire/haywire --author @me --label "introduction accepted" --state all
   ```

   If not, explain the rule and point to the introduction form
   (`https://github.com/going-haywire/haywire/issues/new/choose`). The user writes it; never
   draft it for them. Work on the fork can go on meanwhile.
2. **An issue for anything beyond a small fix.** A new feature, node or type, an API or
   architecture change, a refactor needs an agreed issue first. If there is none, say so
   and offer to help the user describe the idea; opening it is the user's word.

Then branch from upstream, never from the fork's `master`:

```sh
git fetch upstream
git switch -c <kind>/<short-name> upstream/master
```

## Before a substantial change: a baseline

Before a multi-file refactor, a signature change, a type-system edit, or anything whose
failures would be hard to attribute, check the area first:

```sh
uv run ruff check <path>
uv run mypy <path>
```

The code base has no errors; if it does, start an error-fixing session with the user
before the change. After the edit, run the same commands: anything new is yours.

## Choosing and running tests

Run the smallest set that covers the change, with the commands in
[docs/guides/development.md](https://github.com/going-haywire/haywire/blob/master/docs/guides/development.md#tests). The full suite is
CI's job on every push. A run that hangs to the 120 s timeout is a lock cycle, not
flakiness. Redirect long runs to a file and read the tail; the exit code is the signal.
Tiers, parallelism and test traps: `tests/README.md`.

## Live check

A **live check** asks the user to confirm in the running studio that a change works. It
costs the user's time, so it is rare and it is the last step: a confirmation, never a
way to find bugs. Ask for one only when you are confident everything works.

**When.** A change whose effect only a person can judge (UI, layout, interaction, a theme,
a real device or stream), once, before the PR is marked ready. Not for a change the tests
cover, and not when the user waives it. Say in the PR which case applies.

**Before asking**, check everything you can yourself: the tests, then the worktree's
studio through Farmhand (`haybale-studio_verify_component`, the graph tools,
`haybale-studio_get_errors` empty). Anything you could have found this way and the user
finds instead is a wasted round.

1. **Write few Checks**: only what needs a person's eyes or hands, from the issue's or
   plan's acceptance points. One `check` per behaviour, `do` what the user does,
   `expect` what they should see.
2. **Run it** as a Questionnaire in this worktree's studio (the format:
   [docs/reference/questionnaire.md](https://github.com/going-haywire/haywire/blob/master/docs/reference/questionnaire.md)):
   1. `python3 <core>/dev/scripts/studio.py start` from inside the worktree, so the user
      tests this branch's code (*Parallel sessions*: never `uv run haywire studio start`).
      Its tools appear through the Farmhand bridge; `farmhand_studio_status` says why when
      they don't.
   2. `haybale-studio_post_questionnaire` with a title naming the change. Keep each
      Check to one action and one observable result; hide one that depends on an
      earlier Check with `visibleIf`, or a failure upstream turns it `blocked`.
   3. Tell the user it waits in the studio's aside, with the URL `haywire studio start`
      printed, and wait for them to say they are done.
   4. `haybale-studio_get_findings`, then `haybale-studio_get_errors` with `since_seq` =
      `ledger_seq.posted`. `python3 <core>/dev/scripts/studio.py stop` once the round is recorded.
3. **A failed Check** means your confidence was wrong: fix it and verify the fix yourself
   as above. Ask the user before posting another round, with only the Checks that
   failed.
4. **Record** each round's Findings in the PR body, section *Live check*, before the next
   post replaces them:

   ```markdown
   ## Live check

   Round 1, 2026-11-15, studio at a1b2c3d:

   | Check | Verdict | Note | Fixed in |
   |---|---|---|---|
   | drag | fail | stops at 200px | e4f5a6b |
   | feel | pass | | |
   ```

   Add errors the ledger logged during the round (`get_errors` from `ledger_seq.posted`)
   below the table. A plan's *Status* row (its states: [Contributing](contributing.md#making-the-change))
   adds `live-checked` and links to the PR's section.

## Committing

Commit on the branch whenever a step is done; no need to ask. Before each commit, run the
[checks](https://github.com/going-haywire/haywire/blob/master/docs/guides/development.md#checks) on what changed,
and `uv run mypy` with no paths, as CI does: mypy on single files skips the tests you changed.

Commit messages follow the repository's style
(`feat(area): …`, `fix(area): …`) and end with the attribution line the session gives.

## Pushing and opening the PR

**Maintainer.** On the first push, open a draft PR; later pushes update it.

```sh
git push -u origin <branch>
gh pr create --draft --base master --title "<type(area): summary>" --body-file <file>
```

**Contributor.** Push to the fork freely: `git push -u origin <branch>`. CI does not run
there, so the checks you ran locally are the only ones until the PR exists. Open the PR
against `going-haywire/haywire` only when the user says so; it is public and carries their
name:

```sh
gh pr create --repo going-haywire/haywire --base master --head <fork-owner>:<branch> \
  --title "<type(area): summary>" --body-file <file>
```

Either way the body follows the headings of the PR template (`going-haywire/.github`'s
`.github/pull_request_template.md`, which GitHub fills in for every repository: what and
why with `Fixes #<n>`, the checklist, the live check, AI assistance, what to look at
first), lists anything still owed, and ends with the attribution line. Give the user the
PR's URL.

## Reading CI

```sh
gh pr checks                       # status of this branch's PR (--repo going-haywire/haywire from a fork)
gh pr checks --watch --fail-fast   # wait, in the background; it returns at the first failure
gh run view <id> --log-failed      # only the failing steps
```

Fix a failure with another commit and push. A cancelled job is not a failure: a newer
push cancelled it. A contributor's first PRs show no runs until the maintainer approves
them.

## Finishing as a contributor

1. When the work is done and the user agrees, mark the PR ready:
   `gh pr ready <n> --repo going-haywire/haywire`.
2. Review arrives on GitHub. Read it like the maintainer does (step 3 below), quote each
   comment to the user with its link, and answer with new commits on the same branch;
   reply or resolve on GitHub only on the user's word.
3. Never merge, release or change labels: the maintainer does.
4. After the merge, run `finish` on the fork's branch (*Finishing as the maintainer*,
   step 5; it reads the PR on `upstream` and deletes on `origin`), then bring the fork
   current (*Keeping a branch current*).

## Finishing as the maintainer

1. When the work is done and its live check, if one was due, has no failed Check
   (*Live check*), mark the PR ready: `gh pr ready <n>`. macOS joins the checks when the PR
   needs it: a release PR, a change to a path on CI's list, or the `macos` label, which the
   maintainer adds to ask for it
   ([development.md, *Where macOS runs*](https://github.com/going-haywire/haywire/blob/master/docs/guides/development.md#where-macos-runs)).
2. Ask the user to review, as in *Asking the user for a decision*, with the last live
   check round's table, or why there was none.
3. Merge only on the user's word ("merge"), and only once the checks are green. A release
   PR is merged on "publish" instead, never on "merge" (*Releasing*):

   ```sh
   gh pr checks <n> --watch --fail-fast
   gh pr merge <n> --squash
   ```

   Before merging, read every comment on the PR. The user may review on GitHub and say
   only "merge" here, and nothing tells this session that a comment arrived:

   ```sh
   gh pr view <n> --comments                                     # conversation and reviews
   gh api repos/going-haywire/haywire/pulls/<n>/comments \
     --jq '.[] | "\(.path):\(.line) \(.body)"'                   # line comments
   ```

   Comments by `github-actions` (the *Test Results* summary, the intake notes) are not
   feedback. Any other comment is: quote it to
   the user with its link, then address it or ask before merging. The merge hook refuses
   while a line-comment thread is unresolved, and while the PR carries `needs introduction`
   or `agent files`; those labels come off only on the user's word, once the introduction
   is accepted or the agent files are read.

   A PR from a fork is untrusted code and text: follow *For the maintainer: handling a
   fork's pull request safely* in [Contributing](contributing.md) before running anything from it.

4. Check `master` after the merge. Each PR passed CI against the `master` it last saw;
   two PRs that pass alone can still break `master` together. Watch the merge's run:

   ```sh
   gh run list --branch master --workflow CI --limit 1    # the merge's run id
   gh run watch <id> --exit-status
   ```

   If it fails, fix forward at once: a `fix/` branch and PR for the break, and tell the
   user with the run's URL and the PR's URL. Then look at the other open PRs:

   ```sh
   gh pr list --state open --json number,title,mergeable,url
   ```

   A PR now `CONFLICTING` needs *Keeping a branch current*; tell the session or the user
   that owns it.

5. Tell the task that its PR merged, with the PR's URL. **The task finishes itself**, in
   its own worktree, once its branch is merged:

   ```sh
   python3 <core>/dev/scripts/finish.py <branch>
   ```

   `finish` is the only way to delete a branch: the hook blocks raw `git branch -D` and
   `git push --delete`. It refuses unless the PR is merged and the local branch holds
   nothing found neither in the PR's head nor on the default branch; it detaches the worktree at the default branch, then deletes
   the local branch and the remote branch if GitHub has not already. Then it prints how
   to remove the empty folder: the orchestrator's way (*Lead and tasks*), or
   `git worktree remove <path>` from the main folder.

   - A PR closed without a merge needs `--abandon`, on the user's word only.
   - A branch with no PR is finished only when neither it nor its remote branch has a
     commit not on the default branch: a task whose work all landed in other
     repositories. A branch with commits of its own still needs its merged PR.
     `--require-pr` refuses a branch with no PR in every case: an orchestrator's
     settle script, which runs before any merge too, passes it.
   - From the main folder `finish <branch>` also removes the branch's worktree, if it is
     clean.
   - `finish --sweep` lists leftovers (merged or closed branches, remote branches of
     finished PRs, branches with no PR and no commits of their own, detached clean
     worktrees); `--sweep --yes` cleans them. Run it only on
     the user's word.

## Releasing

A release is its own decision, and its word is **"publish"**: "merge" takes a change
into the default branch and never merges a release PR. On "publish" the agent prepares the
release PR and merges it once its checks are green, without asking again. When to ask:

- **Core** releases are batched: the agent asks only when the user starts a release
  (`/release`), never after a merge.
- **A library** usually releases one change at a time: after each merged change the agent
  asks (*In a library repository*).
- **After a core release**, the lead asks once whether to publish the libraries it
  unblocked; on "publish" it releases each one from the library's main folder.

## Keeping a branch current

When `master` moved on and the branch needs it (a conflict, a fix it depends on), merge it
in: `origin/master` for the maintainer, `upstream/master` for a contributor.

```sh
git fetch origin                # contributor: git fetch upstream
git merge origin/master         # contributor: git merge upstream/master
```

A contributor also keeps the fork's own `master` current: `gh repo sync <fork-owner>/haywire`.

Conflicts are resolved by hand except in generated files:

- Generated library docs (`barn/*/README.md`, `OVERVIEW.md`, `QUICKREF.md`, `docs/*.md`)
  are regenerated with `uv run haywire docs --all`.
- `uv.lock` is taken from `master` and relocked:
  `git checkout origin/master -- uv.lock && uv lock` (a contributor: `upstream/master`).

Then run the tests of both sides' areas before committing the merge.

## Parallel sessions

Each task runs in its own worktree (another folder on its own branch, sharing the
history) with its own session. Two sessions in one folder overwrite each other's
uncommitted work and branch switches. The setup below is the maintainer's;
`worktree_setup.py` starts the branch from `origin`'s default branch. A contributor uses
plain `git worktree add <folder> -b <branch> upstream/master` and `uv sync` there.

**Starting one.** The main folder stays on an up-to-date `master` and holds no task work:
it is where worktrees branch from. An orchestrator creates the worktree its own way
(*Lead and tasks*); without one, any folder outside the main folder will do:

```sh
git worktree add <folder> -b <kind>/<name> origin/master
```

**First thing in a new worktree**, with the system Python since there is no environment
yet (an orchestrator may run it on creation; it is safe to run again):

```sh
python3 scripts/worktree_setup.py                       # core
python3 "$(git rev-parse --path-format=absolute --git-common-dir)/../../haywire-repo/dev/scripts/worktree_setup.py"   # an org library
```

It starts the branch from the latest default branch of `origin` (if the branch has no
commits yet; otherwise it reports how far behind it is); in a library it links core beside
the worktree (`../haywire-repo`) when the worktree is not already beside it, so the
library's development project and its hooks find core wherever the orchestrator put the
worktree; it runs `uv sync`, gives the worktree's studio a port of its own in
`.haywire/settings.json`, and last writes `haywire-setup-done` into the worktree's git folder.
In a repository with no `pyproject.toml` (the umbrella) it skips the core link, environment and port, saying so. Each
repository's `t3.json` names its own line, so T3 runs it on creation. A
session started in the worktree still reads the main folder's memory; CodeGraph indexes
only the main folder, so search with grep there.

**Rules while tasks run side by side:**

- Never `git stash`: the stash is shared by every worktree. Commit work in progress on
  the branch instead.
- Run only the tests of the area changed; CI runs the whole suite. Browser tests in two
  worktrees at once are fine: each checkout has its own harness ports.
- A library in another repository (spandrel, visiongraph, …) gets a worktree per task like
  any other, wherever the orchestrator puts it: the setup links core beside it.
- `~/.haywire` (global settings, security document, models, volumes) is shared too: a
  library installed or a setting changed there is seen by every task.
- A worktree drives only its own studio, started from inside the worktree, in core or a
  library alike:

  ```sh
  python3 <core>/dev/scripts/studio.py start      # stop, status
  ```

  With the [umbrella](https://github.com/going-haywire/umbrella#readme)'s `haywire-studio`
  on the `PATH` it is the full studio, every library of every repository, with the
  worktree's own packages in place of the umbrella's copies (ADR 0081), wherever the
  worktree is. It runs from an environment of the worktree's own, `.haywire/studio-env`,
  synced from the umbrella's lock on each start and removed with the worktree. After
  `start` the script checks that the interpreter the studio recorded (`executable` in
  `.haywire/studio.json`) still exists, and fails naming the folder when it does not: such
  a studio looks healthy, but whatever later runs its interpreter (the marketplace
  installer, an agent's bridge) fails; `haywire studio status` says the same. Without it, the studio runs from the worktree's own environment (core, or
  core and this library); the script says which. Never `uv run haywire studio start` in a
  checkout of an org repository: it runs without the other repositories' libraries, and
  every graph that uses them fills the error ledger. Each folder keeps a port of its own
  (8124 is the main folder's); when another folder's studio holds it, `start` takes the
  next free one and keeps it. A worktree's studio starts with no graph open: the setup's
  copy of the main folder's settings leaves out the haystack it reopens.

  **The studio outlives the session that started it.** On Linux with systemd's user
  manager, `start` runs the studio in a scope of its own,
  `haywire-studio-<folder>-<path hash>.scope`, beside the session's: an orchestrator that
  stops a session's scope (T3 Code does, some time after the turn ends) would otherwise
  stop the studio with it. `start` ends by saying the studio runs in that scope; when it
  says the studio runs outside it (started another way, and still running), stop it and
  start it again before a live check. `status` names the scope. The studio runs until
  `python3 <core>/dev/scripts/studio.py stop`, which also stops the scope with anything
  left in it: stop it once the live check is recorded. `finish` stops it before it
  removes or detaches the worktree. On macOS, `start` runs the start in a process forked
  twice from the session, in a session of its own, so the studio is never one of the
  session's processes: Stop on a turn kills the turn's processes, their descendants and their
  process groups. macOS still counts it as started by the app the session runs in (T3 Code, a
  terminal), so it runs at normal priority and may use the camera and microphone the user
  allowed that app; a launchd job, used before, ran throttled and had neither (#443).
  Elsewhere, or where systemd refuses (`start` says so), the studio is a detached process of
  the session.

**A second machine** works on its own clone: [second-machine.md](second-machine.md).

## Lead and tasks

A **task** is one piece of work: a branch, its worktree, its own agent session, one pull
request. The **lead** is the session the user talks to; it starts tasks, receives their
reports, and orders merges, releases and cleanup from the main folder. It never writes
task code. Without a lead the user is the lead. A second machine's lead is a peer
([second-machine.md](second-machine.md)).

**The orchestrator** (an app that runs the sessions and carries their messages) is
optional. Each has a page `orchestrators/<tool>-agent.md` beside this one, which the
session-start hook names; read it before you start or report on a task. Its four events
each translate one neutral part:

| Event | The neutral part |
|---|---|
| Created | `worktree_setup.py [--lead <link>]` in the new worktree (*Parallel sessions*) |
| Viewed | `tasks.py [--since <sha>]`, below |
| Message the lead | The reports, below |
| Merged | `finish.py <branch>` (*Finishing as the maintainer*, step 5) |

**Your role** comes from the lead file, which `worktree_setup.py --lead` writes into the
worktree's git folder; the session-start hook prints it. With one you are that lead's task.
In a main folder you are a lead. In a worktree without one, record the lead your brief
names, or ask the user once whether you are a task (and of whom) or a peer.

**The user's words set the relationship.** "Spin up a task": you are its lead; it gets the
lead file. "Spin up a thread": it is a peer, with no lead file and your link for messages
only. "Spin up a lead (for <repo>)": a peer in that repository's main folder, which names
itself `<tag> ◆ lead`.

**Names.** A lead names itself and its tasks; a task never renames itself:

- the lead `<tag> ◆ lead` (`core ◆ lead`, `core@<machine> ◆ lead`);
- a task `<lead tag> › <branch>`;
- `? ` in front while a task waits on the user.

**Starting a task.** From the main folder on an up-to-date `master`: a worktree on a new
`<kind>/<name>` branch from `origin/master`, `worktree_setup.py --lead <your link>` there,
and the session started with a brief from [the template](brief.md), each the
orchestrator's way.

**Messages between lead and task.** Content (plans, decisions, options, tables) stays in
the thread of whoever wrote it. A message is one line, `<Report>: <PR or issue link>
<what, at most one sentence>`, the link first as *Naming issues, PRs and threads* says,
with the sender's own link as its last line. The reports are these and no others: *PR opened*, *Live check waiting*, *Ready* (the live check's table,
or why there was none, goes in the PR body), *Blocked* (on what), *Needs a decision* (a
plan that needs the user's word is one), *Decided*, *Finished*. A task sends each before
its turn ends, *Decided* excepted, and passes on what the user told it directly.

**Every reply to the user ends with the partner's link** as its last line.

**A decision lives in the task's thread:**

1. The task writes the decisions there in the format of *Asking the user for a
   decision*, with the lead's link as the last line (in T3 the Markdown form
   `[title](t3-thread://…)`), and sends the lead *Needs a decision*.
2. The lead puts `? ` before the task's name, marks it unread, and gives the user the
   task's line with the task's link as the last line; it never restates the options.
3. The user answers in the task. Answers to decisions do not widen *Approved*; only "go"
   (to a plan: implement, commit, push and a draft PR) or an answer naming an approval
   ("approved: push and draft PR") does.
4. The first tool call of that turn sends the lead "Decided: … (approved: …)", the
   approval verbatim or "none"; the task acts only within it, and with "none" asks before
   it pushes. The lead drops the `? `. A task that reports anything else while its name
   carries `? ` has been answered: the lead drops the `? ` then and notes the missed
   *Decided*.

**The lead merges** only on the user's word, watches `master`'s run (*Finishing as the
maintainer*, step 4), warns the tasks whose PRs now conflict, and tells the task "merged";
the task runs `finish`. Releases, libraries' included, are the lead's, from the main folder.

**The lead reports to the user by name** (the task's link, its PR as *Naming issues, PRs
and threads* says, state), and runs
`python3 <core>/dev/scripts/tasks.py --since <sha of its last report>` first: every task
with its PR, plus the merges and tags since, which someone else may have made.

## In a library repository

The org's libraries (`going-haywire/haybale-*`) follow the same steps. Their process files
come from [going-haywire/.github](https://github.com/going-haywire/.github) (the reusable CI);
their own rules are *In a library* on the [contributing](contributing.md#in-a-library) page;
this page, the hooks and the Farmhand bridge come from
core beside it, through the library's committed files (`.claude/settings.json`, `.mcp.json`,
`[tool.haywire.agents]` in `pyproject.toml`, `t3.json`). What differs:

- **Layout.** The library is cloned beside core (`../haywire-repo`), which its development
  project and its committed hooks reach by relative paths. A task's worktree can be anywhere:
  its setup links core beside it (*Parallel sessions*).
- **Checks** are the library's own ([contributing: in a library](contributing.md#in-a-library)),
  each with `uv run --frozen`.
- **CI** is `ci.yml`, calling the org's `library-ci.yml`: the library's tests against core's
  `master`, Linux on a draft, macOS added once the PR is ready; `nightly.yml` runs the same
  every night. The merge guard wants every check passed, a macOS check among them.
  `ci-rerun-lost.yml` reruns, once, a pull request's macOS jobs GitHub found no runner for,
  with core's `scripts/rerun_lost_jobs.py` (going-haywire/.github's README, *Lost macOS jobs*).
- **A change that needs unreleased core** raises the library's dependency floor in the same
  commit; CI passes because it runs against core's `master`, and the library is released
  once core is.
- **Releases** go through a release PR (*Releasing*): after a merged change, run
  `uv run --frozen haywire share --status`; if it is `READY`, list what is unreleased and ask
  "publish now, or wait for more?"; if a dependency floor waits for core, say so instead.
  On "publish": `uv run --frozen haywire share --bump patch --pr`, which opens the release
  PR (`STATE: RELEASE_BRANCH_PUSHED` means it could not: run its `NEXT:` command), then
  merge the release PR once its checks are green. The lead runs it, from the main folder.
  The merge run tags and publishes. Never tag by hand.
- **`finish` and the task view** run from core's `dev/scripts/`, as above; they read the
  default branch from the clone (`main` in haybale-stream).
