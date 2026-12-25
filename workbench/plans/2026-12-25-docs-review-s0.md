# Docs review editor, S0: the repository

| | |
|---|---|
| Status | landed 2026-12-25: first commit [f3f8ded](https://github.com/going-haywire/haybale-docs-review/commit/f3f8dedd709b293d5c98dc806ef8bbdb5abc71f7), CI [green](https://github.com/going-haywire/haybale-docs-review/actions/runs/51759931925) (`ci / lint`, `ci / tests (ubuntu-24.04)`, `ci / floors`); umbrella [#5](https://github.com/going-haywire/umbrella/pull/5); the owner's ② and ④ done the same day; the first release waits for "publish" |
| Landed in | core [#684](https://github.com/going-haywire/haywire/pull/684) (this plan); going-haywire/haybale-docs-review `master` f3f8ded; going-haywire/umbrella [#5](https://github.com/going-haywire/umbrella/pull/5) |
| Issue | [#683](https://github.com/going-haywire/haywire/issues/683) (S0 of its slices; the last slice closes it) |
| Design | [2026-12-16-docs-review-editor.md](2026-12-16-docs-review-editor.md), *Slices* S0; round 2, 16 a and 22 |
| Branch | core `docs/review-s0` (this plan and the design's table) |

**Goal.** going-haywire/haybale-docs-review holds the scaffold of an org library named
`haybale-docs-review`, its CI passes on GitHub, and the umbrella lists it. Nothing more: the
library's code, its optionality test and its dependencies are S1.

**Decided before this plan** (design round 2): the name `haybale-docs-review` for library
and repository (16 a); an org repository, not in the marketplace, so no request to the
curated catalogue (1 c); slice plans stay in core, pull requests go to the new repository
(22.1 a); haybale-agents becomes a dependency with S7, not now (22.2 a). The owner approved
the repository, and the lead created it, public and empty.

**The steps of [a new organisation library](../../docs/collaboration/new-org-library.md)**
and who takes them here:

| Step | Who | In S0 |
|---|---|---|
| Scaffold with `--dev --org-files` | agent | task 1, done |
| ① Create the repository | the lead, on the owner's approval | done before this plan |
| Push the first commit, directly | agent | task 2, done, CI green |
| ② `library-settings.sh --apply` | the owner | done 2026-12-25: the three rulesets active, squash only, branches deleted on merge, the intake's labels |
| ③ PyPI | the owner | pending publisher set up 2026-12-25; `distribute = "pypi"` in [#2 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/2); a first release waits for the owner's word |
| `share --first-release` | — | only if ③ says so, a later step |
| The umbrella's entry | agent | task 3, umbrella [#5](https://github.com/going-haywire/umbrella/pull/5) |
| The curated catalogue | — | none (1 c) |
| ④ The T3 project | the owner | done 2026-12-25, its three `t3.json` scripts imported |

## Tasks

1. **Scaffold.** From the umbrella folder, so the clone sits beside `haywire-repo`, with
   core's main folder's environment unsynced (`--no-sync`: it is the main folder's), so
   `--dev` writes `../haywire-repo` paths:

   ```sh
   cd /Volumes/Ddrive/06_open_tracking_tool/haywire
   uv run --no-sync --project haywire-repo haywire init haybale-docs-review \
     --dev --distname haybale-docs-review --org-files
   ```

   Check before the push: the first commit holds what the guide lists (agent files, the
   three CI callers and `dependabot.yml` pinned to going-haywire/.github's latest release,
   the dev group, `tests/test_library.py`, `uv.lock`); the library is `barn/haybale-docs-review`,
   package `haybale_docs_review`; `uv run --frozen --only-group dev ruff check .`,
   `ruff format --check .` and `uv run pytest -q` pass, as CI's `lint` and `tests` run them.

2. **First push.** `git remote add origin https://github.com/going-haywire/haybale-docs-review.git`,
   `git push -u origin master`, directly: the repository has no rulesets yet (the guide's
   order of ① and ②). Then `ci / lint` and `ci / tests (ubuntu-24.04)` green on that push.

3. **The umbrella's entry**, a pull request in going-haywire/umbrella from a scratch clone (the
   umbrella folder stays on its `master`), as haybale-agents' [umbrella#3](https://github.com/going-haywire/umbrella/pull/3):
   the README's layout and clone lines. `bin/umbrella-sync` needs no change: it finds every
   clone beside it with a `barn/`, and its workspace template already hides `haybale-*`.

4. **The owner's steps**, asked as *Needs a decision* in the task's thread: ② the settings and
   rulesets, ③ PyPI (a trusted publisher and a first release, or neither while the library is
   in no catalogue), ④ the T3 project, and `bin/umbrella-sync` on this machine. ③ answered
   2026-12-25: the owner set up the pending publisher. Decided 2026-12-25 (1 a · 2 a · 3 a ·
   4 b): the owner applies ② and adds ④; the `distribute = "pypi"` line a release to PyPI
   needs is [#2 (docs-review)](https://github.com/going-haywire/haybale-docs-review/pull/2), as
   haybale-agents' [#2](https://github.com/going-haywire/haybale-agents/pull/2); the first
   release waits for the owner's "publish". `bin/umbrella-sync` ran on this machine
   (2026-12-25): the umbrella environment loads `haybale_docs_review`.

5. **Mark S0** in the design's *Slices* table: landed, with the first commit, its CI run and the
   umbrella's pull request, and the owner's steps still open; this plan's *Status* the same.
