# PR intake can stop without a sign on the pull request

`pr-intake.yml` runs on `pull_request_target`. When a run fails at startup (a blocked
trigger, a policy, a permission the job asks for and may not have), it has no job: no
label, no comment, and no failing check on the pull request. The run shows only in the
Actions list, as `startup_failure`. From 3 to 10 December 2026 every intake run in core and
the libraries failed this way, after GitHub began blocking `pull_request_target` unless an
Actions policy allows it ([#458](https://github.com/going-haywire/haywire/issues/458)).
Pull requests that touched `.github/` or `dev/` merged without `agent files`, and nothing
noticed.

**What holds now.** The required check `intake` is a commit status the run writes on the
pull request's head. A run that never starts writes none, so the check stays missing and
the merge waits. Contributing, *For the maintainer*, has the two settings intake needs.

**The gap that is left.** A status already `success` stays when a label is added by hand
later and that run cannot start. A label intake adds itself comes with a new head (a
push), which has no status yet, so it holds.

**Recognise it:**

- `intake` waits on a pull request ("Expected — Waiting for status to be reported") long
  after it opened.
- A pull request that changes `.github/`, `dev/` or an agent file has no `agent files`.
- `gh run list --workflow pr-intake.yml --limit 5` shows `startup_failure`. The policy
  **Allow PR intake** names the file with its leading dot, `.github/workflows/pr-intake.yml`;
  without it the policy matches nothing.

Never work around a failing intake (no labels or statuses set by hand): it is the owner's
to restore.
