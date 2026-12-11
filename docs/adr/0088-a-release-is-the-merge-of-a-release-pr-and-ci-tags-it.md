---
name: a-release-is-the-merge-of-a-release-pr-and-ci-tags-it
description: A release is the merge of a release PR holding only the version bump; share commits and tags only on the default branch, PR mode being the one way round; the merge run passes the PR gate, builds, tags and publishes in one run, so the user no longer pushes tags and "who may publish" becomes "who may merge"
status: accepted
see-also: ADR-0087, ADR-0089
---

# A release is the merge of a release PR, and CI tags it

**Context.**

- Core's release flow: a release branch and PR, a squash merge, the agent tags, the user pushes the tag (a local hook blocks tag pushes), and `publish.yml` gates, builds and publishes.
- Library repositories commit straight to master and `share` pushes the release commit and tag there. That cannot work once master requires PRs.
- A push, tag or PR made with `GITHUB_TOKEN` starts no further workflow run (except `workflow_dispatch` and `repository_dispatch`). A run that tags cannot rely on the tag to start the publish.
- PyPI's trusted publisher is tied to the workflow file and environment, not to the trigger.

**Decision.**

- **A release PR holds only the version bump and generated files.** Merging it is the decision to publish.
- **The merge run tags and publishes in the same run.** Its order is gate → build → tag → publish, so a failed gate leaves no tag.
- **`share` gains an opt-in PR mode** that opens the release PR. Core's release PR already exists. The simple path (push to the default branch) is unchanged.
- **The user no longer pushes tags.** Who may publish is who may merge.
- **`share` commits and tags only on the default branch, with no bypass** (recorded 2026-12-10, #405). Without PR mode it refuses any other branch and a detached `HEAD`, so the tag and the marketstall URLs point at a ref that still exists after a feature branch merges and is deleted. PR mode is the one way round: it tags nothing on the branch it starts from and puts its commit on a fresh `release/v<version>` branch, so it accepts any branch at the default branch's tip, a worktree's task branch included.

**Considered.**

- *An automated dispatch with a bypass credential.* A secret that can publish, held by CI, for a gain the merge run already gives.
- *Dynamic versioning (version from the tag).* Removes the bump commit but changes every package's build and the lockstep scripts, and leaves master without the released version.
- *`share` publishing from any branch at the default branch's tip* (E2 in `workbench/plans/2026-11-26-lead-task-information.md`): rejected for a release that pushes; releases are the lead's, from the main folder. PR mode needs no such rule, since its commit never lands on the starting branch.

**Consequences.**

- Tag and publish are one run and one workflow file; a split would need a credential that can start further runs.
- The merge of a release PR is the point of no return and is the user's word: "publish", which an agent never takes from a "merge".
- Every release is a GitHub Release with generated notes.
- A failed publish after the merge leaves a merged bump without a release; the run is re-run or fixed forward.
