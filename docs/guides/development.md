---
status: draft
version: dev
doc_template: guide
scope: Read when working on the Haywire repositories — the clones of core and the libraries and their setup, a project wired to the local clone, running, testing, linting, and building docs
see-also:
  - ../reference/doc-authoring.md
  - ../collaboration/workstation.md
  - publish-to-pypi.md
  - ../reference/publish_releases.md
---

# Developing Haywire

This page is for contributors working on the Haywire repository: setup and every command. How to contribute (forks, issues, pull requests, review) is in [Contributing](../collaboration/contributing.md). The [Collaboration](../collaboration/index.md) pages draw each process as a diagram. To use Haywire, see the [README](https://github.com/going-haywire/haywire#readme); to author a library, see [Authoring a haybale](../haybale/haybale-canon.md).

## Repository layout

Haywire is a **uv workspace monorepo**. The root `pyproject.toml` is the workspace, not a package.

| Path | Contents |
|---|---|
| `packages/haywire-core/` | The framework: graph engine, DI, nodes, edges, ports, settings, execution, UI primitives. Published to PyPI. |
| `packages/haywire-studio/` | The application and the `haywire` CLI (`init`, `share`, `docs`). Published to PyPI. |
| `barn/haybale-*/` | Plugin libraries: `haybale-core` (standard types and nodes), `haybale-studio`, `haybale-graph-editor`, `haybale-haystack`, `haybale-marketplace`, plus example and test libraries. |
| `tests/` | Framework tests. |
| `docs/` | This site's sources (see below). |
| `.insights/` | Known traps and silent failure modes, indexed in `.insights/INDEX.md`. |
| `workbench/` | Working material: plans and handoffs (`plans/`), experiments and measuring tools (`playground/`). Not documentation. |

## Setup

You need [uv](https://docs.astral.sh/uv/), git, `jq` (the workflow's hooks use it) and the
[GitHub CLI](https://cli.github.com/), logged in: `gh auth login`, then `gh auth setup-git`.

Clone core as `haywire-repo`, the name the libraries reach it by: the repository itself if you
have write access, your fork otherwise.

```sh
gh repo clone going-haywire/haywire haywire-repo                        # write access
gh repo fork going-haywire/haywire --clone && mv haywire haywire-repo   # origin = your fork, upstream = going-haywire/haywire
cd haywire-repo
uv sync --all-extras --dev
uv run playwright install chromium                                       # browser tests
```

uv downloads a matching Python (3.12 or newer) if none is installed. All workspace packages install as editable, so changes take effect immediately.

**Libraries of other repositories.** To work on one too, put every clone in one folder, the
[umbrella](https://github.com/going-haywire/umbrella#readme), with core inside it and each
library you work on beside core (a contributor forks a library the same way):

```sh
gh repo clone going-haywire/umbrella haywire
cd haywire
# core here, as above (haywire-repo); then each library beside it:
gh repo clone going-haywire/haybale-<name>
cd haybale-<name>
uv sync --frozen
```

For several libraries in one studio, the umbrella's `bin/umbrella-sync` builds one environment
with every library cloned on the machine (its README). Each clone's committed files give an
agent session there the workflow's hooks and the Farmhand bridge, with nothing to install.
[A developer's workstation](../collaboration/workstation.md) draws the layout.

## Scaffold a project against your clone

`haywire init --dev` creates a project whose dependencies are editable paths into your clone instead of PyPI releases:

```sh
cd /tmp
uv run --project <absolute path to your clone> haywire init myTestProject --dev
```

## Run

```sh
uv run haywire                  # launch the studio
uv run python -m haywire_studio # same, with module syntax
```

A change only a person can judge (UI, interaction, a device) ends with a **live check**:
you confirm in the running studio that it works, once, before its pull request is ready.
An agent asks for one only when its own tests and checks leave it confident, and hands
you the steps as a [Questionnaire](../reference/questionnaire.md) in the studio's aside;
you answer each Check there and submit, and the agent reads the Findings back.

## Checks

These are the checks CI runs. Before you open a pull request, run them on what you changed:

```sh
uv run ruff check <changed files>          # lint (line length 109); "." for everything
uv run ruff format --check <changed files> # formatting; "ruff check" as an instruction means both
uv run mypy                                # types: the paths in [tool.mypy] files (tests/ too), as CI checks them
uv run mypy <path>                         # one package, while iterating
uv run pytest <tests of the changed area> -q
uv run python scripts/generate_reference.py --check  # docstrings and help texts: every public API name, method and
                                                     # property, every command and argument of the CLI has one
uv run python scripts/generate_scenes.py --check     # every studio picture's scene linked from a page, and back
uv run python scripts/generate_reference.py          # docs: the API and CLI references and the ADR index, then the build,
uv run mkdocs build --strict                         # after a change under docs/, to an embedded file, a docstring or the CLI
uv run haywire docs --all && git status --porcelain  # library docs: nothing listed, or commit what changed
```

## Tests

```sh
uv run pytest tests/path/to/file.py -q                                 # one file: the default while iterating
uv run pytest tests/some_dir/ -q                                       # one area
uv run pytest tests/ -k "edge" -q                                      # by name
uv run pytest -m "not browser and not perf" -n 4 --dist worksteal -q   # whole non-browser tier, ~4 min
uv run pytest -m browser -n 4 --dist worksteal -q                      # browser tier, ~2 min
```

Run the tiers in separate calls: under `--dist worksteal` a worker that has run browser tests
can take async tests from another worker, and they fail
([tests/README.md, *Parallelism*](https://github.com/going-haywire/haywire/blob/master/tests/README.md#parallelism)).
A `worksteal` run that holds both stops before its first test. For one coverage report over
both tiers, the second call appends to the first:

```sh
uv run pytest -m "not browser and not perf" -n 4 --dist worksteal -q --cov=haywire --cov-report=
uv run pytest -m browser -n 4 --dist worksteal -q --cov=haywire --cov-append --cov-report=term
```

The `floors` CI check runs the non-browser tier with every direct requirement at its floor
([ADR 0095](../adr/0095-a-dependency-floor-is-the-oldest-version-known-to-work.md)), in
three shards as the tier runs ([*Tests in CI*](#tests-in-ci)); each shard's job summary lists
the versions it installed. To run it locally, unsharded (it rewrites `uv.lock` and `.venv`,
so the last line puts both back):

```sh
export UV_RESOLUTION=lowest-direct   # every uv command, or a plain one relocks at highest
uv sync --upgrade --all-extras --dev # --upgrade: otherwise uv keeps the versions the lock holds
uv pip list                          # check the floors are what got installed before trusting a green run
uv run pytest -m "not browser and not perf" -n 4 --dist worksteal -q
unset UV_RESOLUTION && git checkout uv.lock && uv sync --all-extras --dev
```

`-n 4`, never more, and `--dist worksteal`, as CI runs the tiers. Tiers, parallelism and test traps are in [tests/README.md](https://github.com/going-haywire/haywire/blob/master/tests/README.md).

### Tests in CI

CI (`ci.yml`) runs the non-browser tier in three shards side by side, each about a third of
the tests, so the tier takes about a third of the time. `scripts/pytest_shards.py` puts each
test in one shard by a hash of its id: every test runs in exactly one, and stays in its shard
while its id stays the same. Each OS gets four checks: `tests (<os>, 1/3)` to
`tests (<os>, 3/3)`, one per shard, and `tests (<os>)`, which passes only when all three
passed and is the check a merge waits for. A run without macOS shows `tests (macos-latest)`
as skipped; an earlier macOS result stands in its shards' checks. Each shard uploads its own JUnit report, and the
*Test Results* comment adds them up. To run one shard locally, as CI does:

```sh
uv run python -m pytest -p scripts.pytest_shards --shard 2/3 -m "not browser and not perf" -n 4 --dist worksteal -q
```

(`python -m`, so `-p` can import the plugin.) **A failed shard is rerun alone**: on the run's
page, *Re-run failed jobs*, or `gh run rerun <id> --failed`, reruns it and the
`tests (<os>)` check after it, not the shards that passed. The release gate
([publish_releases.md, *Job gate*](../reference/publish_releases.md#job-gate)) runs the same
three shards with the same steps (`.github/actions/unit-tier`). So does the tier at the
dependency floors: `floors (1/3)` to `floors (3/3)`, then `floors`, which passes only when all
three passed. A failed floors shard is rerun alone the same way, and `floors` with it. The
floors shards upload no report, so the *Test Results* comment counts the tier once.

### Where macOS runs

CI (`ci.yml`) runs everything on Linux. It runs both test tiers on macOS too only for a pull
request that is ready for review and

- is a release PR (a `release/v*` branch, as `/release` opens it),
- changes a path on the list in the `platforms` job of `ci.yml`: the code that branches on the
  platform, file watching, library registration and discovery, and the tests of these; the
  comment above the list says what belongs on it, or
- carries the `macos` label.

A draft, `master` and a run by hand get no macOS; the [macOS nightly](#the-macos-nightly) tests
`master` there. The job summary of `platforms` says why a run has macOS or not.

**To ask for macOS** on a pull request that needs it for another reason (a dependency that
ships per-platform wheels, a test that waits on the clock), the maintainer adds the `macos`
label; a contributor asks for it in the pull request. Adding the label starts a run at once,
without a push, and waits for a run still going instead of cancelling it. Any label starts such
a run: it repeats the Linux jobs, and runs macOS only when the `macos` label is the one reason
for it. Removing the label takes macOS off from the next push.

The merge guard (`dev/hooks/guard-pr-merge.sh`) wants a macOS check passed only where one ran;
one that failed or was cancelled blocks the merge like any other check.

### The macOS nightly

On `master`, `ci.yml` tests on Linux only. Every night `.github/workflows/macos-nightly.yml` runs
both tiers there on macOS, with the commands and limits of CI's macOS jobs. By hand: *Actions →
macOS nightly → Run workflow*; on a branch other than `master` its report writes nothing and
shows in the job summary what it would write.

`scripts/report_macos_nightly.py` reports a night that is not green in an issue by
`github-actions`, *The nightly macOS run on master is not green*:

- **A failing night** opens the issue, or comments on the open one: the commit, the run, the
  failed jobs and tests, and since when the nightly fails. A job that runs into its time limit
  failed too.
- **A night without a result**, usually because GitHub found no macOS runner, is no failure. The
  lost jobs are rerun once (`ci-rerun-lost.yml`), and the job summary says so. The second such
  night in a row goes to the issue as *no result*.
- **The first green night after either** comments *green again*.

What to do with the issue:

1. **A failure**: compare the commit under *Failing since* with the last green run; the cause is
   usually a change between the two. For a test that fails on some nights only, suspect its wait
   first: [tests/README.md](https://github.com/going-haywire/haywire/blob/master/tests/README.md#waiting).
   Fix it in a pull request, then wait for the next night or run the workflow by hand on `master`.
2. **No result** needs no code change: run the workflow by hand on `master`, and look at
   [GitHub's status page](https://www.githubstatus.com) if that finds no runner either.
3. **Close the issue** once it is dealt with; nothing closes it for you. The next failing night
   opens a new one.

## Build packages and docs

```sh
uv build --package haywire-core          # build one package
uv run python scripts/generate_reference.py  # first: the API and CLI references and the ADR index (gitignored)
uv run python scripts/generate_scenes.py     # and the studio pictures (gitignored; needs `playwright install chromium`)
uv run mkdocs serve                      # preview this site at http://127.0.0.1:8000
uv run mkdocs build --strict             # what CI and the docs deploy check
uv run haywire docs barn/haybale-mylib   # one library's generated docs (README/OVERVIEW/QUICKREF/docs/*.md)
uv run haywire docs --all                # every in-repo library, one load
```

`mkdocs serve` shows one version, without the version picker. To preview the versions as the
site has them (picker, outdated banner, the note on pages marked `version: dev`), deploy
with mike into a local branch of your own and serve it; leave out `--push`, and never name
`gh-pages`, which is the live site's:

```sh
uv run mike deploy --deploy-prefix docs --branch docs-preview --alias-type copy --title 0.6.11 0.6 latest
uv run mike deploy --deploy-prefix docs --branch docs-preview dev
uv run mike set-default --deploy-prefix docs --branch docs-preview latest
uv run mike serve --branch docs-preview  # http://localhost:8000/docs/
git branch -D docs-preview               # when done
```

The published site is built from `docs/` with Material for MkDocs: on every push to `master` as the version `dev`, on every release as the version of its release line and `latest` ([the versions](../reference/docs-pipeline.md#versions)). Its API reference (`docs/reference/api/`), CLI reference (`docs/reference/cli/`) and ADR index (`docs/adr/index.md`) are generated from the docstrings of `haywire.api` and `haywire.api.workbench`, from the parser of the `haywire` command and from the ADRs' front matter; they are never committed, so run the script before `mkdocs serve` or `mkdocs build`, and again after you change a docstring or a command. A checkout that has run it also serves them to agents over `farmhand://docs/reference/api/…` and `farmhand://docs/reference/cli/…`. See [Writing a doc page](../reference/doc-authoring.md) for conventions. Releases are lockstep across all packages; see [Publish releases](../reference/publish_releases.md).

## Editor tip

For source-link navigation in VS Code, add `code` to your PATH (Command Palette → "Shell Command: Install 'code' command in PATH").
