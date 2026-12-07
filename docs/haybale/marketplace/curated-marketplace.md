---
status: current
doc_template: system-reference
scope: The curated catalogue (going-haywire/marketplace) as Haywire sees it — what it carries beside the Official feed, its three channels, how rows and the stable set are derived, how a library gets listed or removed, the security split of its workflows, and what Haywire's own code does for it
see-also:
  - haybale-marketplace-arch.md
  - marketplace-canon.md
  - ../../reference/files/marketstall-toml.md
  - ../../guides/publish-to-pypi.md
  - ../../reference/glossary.md
---

# The curated marketplace

The **curated marketplace** is a second feed publisher beside the Official feed, in its own
repository, [`going-haywire/marketplace`](https://github.com/going-haywire/marketplace). It
lists first-party standalone libraries (`haybale-visiongraph` and its siblings) and a few
third-party ones, in three channels that differ only in which version they assert. It hosts
no packages: PyPI serves every artifact. Its design, with every rejected alternative, is that
repository's
[`docs/design.md`](https://github.com/going-haywire/marketplace/blob/main/docs/design.md);
where the two disagree, the repository is right.

| | Official feed | Curated marketplace |
| --- | --- | --- |
| Repository | `going-haywire/haywire` | `going-haywire/marketplace` |
| Carries | the lockstep `barn/*` libraries | first-party standalone and selected third-party libraries |
| Shape | a market of stalls, one per library | inline libraries, one file per channel |
| Made | by each Haywire release | by the marketplace's own scripts |

## Parts

| Part | Responsibility |
|---|---|
| Registry | One file per library: its name and distribution. Membership is the only thing a person decides. |
| Channels | `edge` (unpinned, regenerated nightly), `latest` (the newest release at each curation tag, each proven to install and load alone), `stable` (pinned, proven to install and load together). `latest` and `stable` are archived per curation tag. |
| Locks | The resolved `latest` set and the solved `stable` set, with the framework versions it was solved against. |
| Stable solve | Resolves the whole set at once, each library aiming at its newest release and never below its current pin, and relaxes only what the resolver names until it fits; `stable-report.md` says why each library sits where it does ([how `stable` is chosen](https://github.com/going-haywire/marketplace/blob/main/docs/how-stable-works.md)). |
| Gates | A privileged tier reads metadata out of the wheels, resolves and deploys; an unprivileged tier installs and imports each library and checks its components register. |
| Listing | An issue form; a bot writes the registry entry, runs the gates and opens a pull request; a curator merges ([getting listed](https://github.com/going-haywire/marketplace/blob/main/docs/getting-listed.md)). Removal deletes the entry. |

## What Haywire does for it

A fresh install subscribes to the Official feed and the curated `stable` channel. The
Library Browser shows a callout while the global marketplace file follows no curated channel
([haybale-marketplace](haybale-marketplace-arch.md)). `haywire share` writes the coordinate
a project declares in `[tool.haywire.marketstall] distribute` (`git` by default, or `pypi`)
into every row of its `marketstall.toml`, and checks before tagging that a `pypi` project's
names exist on PyPI ([share pipeline](../../architecture/sharing/share-pipeline-arch.md)).

## Invariants

- **Every field of a curated row comes from the artifact**, read from the `haybale.toml`
  inside the wheel it pins; the curator writes none. A row cannot describe one package and
  install another.
- **Pip only, first party too.** A PyPI version can be deleted or yanked but never become
  something else; a git tag can be moved.
- **One coordinate per version.** A library's own stall and the curated feed advertise the
  same pip coordinate, so a user following both sees one release, not a conflict.
- **Placement is derived, never granted.** A member reaches `latest` by installing and
  loading, and `stable` by fitting the set; nobody promotes a version.
- **`stable` never goes backwards, and is reproducible:** the solve is time-pinned, and CI
  fails when the committed lock differs from what its inputs produce. A yanked pinned
  version fails the lock, since an exact pin would still install it.
- **The workflow that can write never runs submitted code; the one that runs it can write
  nothing.** Getting this wrong would aim the catalogue at its own subscribers.
- **Listing asserts three things:** the distribution is on PyPI with a valid haybale, this
  name maps to it, and (for `stable`) it installs and imports with the rest. Nothing about
  whether the code is safe, correct or maintained.
- **Follow one channel.** The channels offer the same names at different versions, which a
  studio treats as a conflict on every refresh.

## Links

The marketplace repository:
[design](https://github.com/going-haywire/marketplace/blob/main/docs/design.md),
[subscribing](https://github.com/going-haywire/marketplace/blob/main/docs/subscribing.md),
[getting listed](https://github.com/going-haywire/marketplace/blob/main/docs/getting-listed.md),
[how `stable` is chosen](https://github.com/going-haywire/marketplace/blob/main/docs/how-stable-works.md),
[curating](https://github.com/going-haywire/marketplace/blob/main/docs/curating.md).
Here: [subscribe and install](../../use/subscribe-and-install.md),
[publishing to PyPI](../../guides/publish-to-pypi.md),
[`marketstall.toml`](../../reference/files/marketstall-toml.md).
