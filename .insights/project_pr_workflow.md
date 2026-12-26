# Branches, pull requests and CI: the non-obvious parts

The rules are in `docs/collaboration/contributing.md` (the agent-only ones in CLAUDE.md,
*Git and pull requests*); the procedures in `docs/collaboration/workflow.md`; the protection
and `finish` in [ADR 0089](../docs/adr/0089-permanent-refs-have-no-bypass-and-agents-clean-up-only-through-finish.md);
releases and `GITHUB_TOKEN` in [ADR 0088](../docs/adr/0088-a-release-is-the-merge-of-a-release-pr-and-ci-tags-it.md).
CI's own settings are commented in `.github/workflows/ci.yml`. What follows is only what
those leave out.

## CI

- **Only the Linux jobs can be required checks.** The macOS jobs run only on a ready PR
  that is a release PR, changes a listed path or carries the `macos` label
  (`docs/guides/development.md`, *Where macOS runs*), so most PRs would never satisfy them.
- **A skipped job counts as passed for a required check**, and the newest run of a check
  decides. So a run started by a label repeats every Linux job instead of skipping it:
  skipped, the label's run would turn a failed `lint` green. Its macOS jobs are left out of
  the matrix instead (no check at all), so an earlier macOS result stands. `labeled` fires
  for every label, a person's or Dependabot's, not only `macos`; a workflow's own token
  starts no run (below).
- **The unit tier's check is a summary of its shards** (#595). `tests (<os>)` needs the
  `shard` matrix, and `needs` waits for every entry and gives one result for all of them,
  macOS's shards included; so the summary reads its own OS's shards from the API by name
  (`tests (<os>, ` …), and a renamed shard job fails it. It runs under `!cancelled()`, not
  `always()`, so a cancelled run does not run it. A lost macOS shard fails the summary too;
  `rerun_lost_jobs.py` counts that failure as part of the loss. `floors` is the same summary
  over `floors (K/3)` (#605), with the same step (`&shards`) and the prefix `floors (`.
- **A matrix job cancelled before it starts keeps its unexpanded name.** Its matrix comes
  from a job it needs, so until that job ends it is `tests (${{ matrix.os }})`; cancelled
  then, it stays a cancelled check of that name on the commit, and no later run replaces it.
  Marking a PR ready while the push's run is going does it (the ready run cancels the push
  run of the same commit), and the merge guard refuses the merge. So a job that waits long
  gets a fixed name: the summaries are `tests` and `tests-macos`, not a matrix (#595). The
  shard and `browser` matrices wait only for `platforms`, a few seconds.
- **Marking a PR that runs macOS ready right after opening it can lose the macOS run.**
  Opening and readying start two CI runs in the same second; the concurrency rule cancels one of
  them, and when it cancels the ready run, the macOS jobs show as cancelled (and the PR
  as failing). Mark a draft ready only after its first run has started, or re-run the
  cancelled run (`gh run rerun <id>`).
- **GitHub sometimes loses a macOS job.** With no macOS runner free, it cancels the job
  after 15 minutes without a step, annotated "The job was not acquired by Runner of type
  hosted even after multiple attempts" (#454). `ci-rerun-lost.yml` reruns such jobs once,
  in the run's first attempt, when nothing else in the run failed and no newer run exists
  for the branch. A job lost again, or lost beside a real failure, waits for a person:
  `gh run rerun <id> --failed`. A job cancelled by a newer push is not lost; its annotation
  names the concurrency group.
  A library gets the same from `.github`'s reusable `ci-rerun-lost.yml`, which runs this
  script at a core commit it pins: a change to the script reaches the libraries only once
  that pin moves and `.github` releases.
- **A job GitHub cancelled is not always a lost one.** A job that reaches its `timeout-minutes`
  ends as `cancelled` too, not `failure`, and so does one a person stops. Only the annotation
  tells them apart ("The job has exceeded the maximum execution time of …"). The macOS nightly's
  report (`scripts/report_macos_nightly.py`) counts the time limit as a failure and the other
  two as no result.
- **Three workflows run from `master`, never from the pull request.** `test-results.yml`
  (`workflow_run`, after CI) publishes the test report, `ci-rerun-lost.yml` (the same) reruns
  lost macOS jobs, and `pr-intake.yml` (`pull_request_target`) sets `needs introduction`
  and `agent files`. They hold write rights and only read data from the pull request, so a
  change to any of them takes effect after its merge, never in the pull request that makes
  it.
  `test-results.yml` skips a cancelled CI run: a newer push superseded it, and it may have
  no `event-file` artifact to publish from.
- **Actions are pinned to commits**, with the version as a comment; Dependabot proposes a
  grouped update weekly. A new Action goes in pinned the same way.
- **Linux and macOS differ in registration order** (the filesystem's order), so code that
  depends on the order libraries or modules register in can behave differently per
  platform. CI's Linux run is where that shows.
- **Thresholds that count work can still depend on the machine:** a slower runner adds
  redraw passes. Bound such counts by the regression they guard against, not by what a
  fast machine measures.

## Identity and the hooks

- **GitHub cannot tell Claude from the user:** Claude pushes with the user's credentials,
  so an admin bypass applies to both. That is why *Permanent refs* has no bypass at all and
  the local hook (`dev/hooks/block-dangerous-git.sh`) keeps force pushes, remote deletions,
  tag pushes and `gh api` writes to rulesets or branch protection with the user (ADR 0089).
- **A failed role check makes a contributor.** `session-role.sh` gives *maintainer* only
  when the login's permission on `going-haywire/haywire` says write; no `gh`, no network or
  its 8 s limit give *contributor*. It warns when `jq` or `gh` is missing, since the other
  hooks then check nothing.
- **`require-workflow-read.sh`** refuses `git commit`, `git push` and the `gh pr` commands
  that change a PR until the session has read the workflow page (as a file, or as the
  bridge's `farmhand://dev/collaboration/workflow.md`); `mark-workflow-read.sh` records the
  read per session id under `$TMPDIR/claude-haywire-workflow/`.
- **`guard-pr-merge.sh` reads the PR where the command runs.** It refuses `gh pr merge`
  while the PR is a draft, carries `needs introduction` or `agent files`, has an unresolved
  review thread, or the newest run of any check has not passed, a macOS check that ran
  among them, and, in the org's libraries (whose CI runs macOS on every ready PR), until a
  macOS check has passed. It reads the PR in the repository
  `--repo` / `-R` names, otherwise in the session's current folder (the hook payload's
  `cwd`) or the last `cd <dir>` before the merge in the same command. A repository outside
  the org's rule may report no checks. The user merges by hand to override it.
  `tests/scripts/test_claude_hooks.py` runs the hooks against a stand-in `gh`.
- **The hooks parse the literal command line, text included.** A loop over `$n` gives the
  merge guard nothing to read: one merge per command, with the number written out. A
  `git branch -d` next to a push, or a heredoc whose text names a blocked command, is
  refused: put such text in a file and run the file.
- **`agent files` comes back on every push.** `pr-intake.yml` labels by the PR's whole file
  list on `opened`, `reopened` and `synchronize`, so a push (even one that changes no agent
  file) puts the label back after the maintainer removed it, and the guard refuses the
  merge again. Push everything before asking the maintainer to remove it; the agent never
  removes it. A label added or removed by hand and marking the PR ready rerun intake too,
  but once a run has set `intake` on the head commit they only recheck that required
  status (#612); on a commit no run has labelled yet they label like a push.
- **A label set or removed by a workflow's own token starts no run.** So `pr-intake.yml`
  sets the `intake` status in the same job as its labels, and the `issues` job that lifts
  `needs introduction` sets it for each pull request it releases.
- **Only line-comment threads can block a merge.** A conversation comment has no resolved
  state, and Claude comments with the user's account, so no hook can tell whether one was
  answered; the workflow has Claude read them all before merging. Feedback that must block
  a merge goes in a line comment.
