---
status: current
doc_template: guide
scope: Sharing a library of your own for a person — a public name, your nodes, a repository on any host, then Share in the studio or on the command line, and the link others subscribe to
see-also:
  - ../guides/sharing-libraries.md
  - ../collaboration/share-an-update.md
  - ../guides/publish-to-pypi.md
---

# Create and share

Your project holds a library of your own. Sharing it publishes a version from your own git
repository, on any host; others add your link in their Marketplace and install it. PyPI is
optional ([Publishing to PyPI](../guides/publish-to-pypi.md)).

**Let your agent do it.** In an agent session opened in your project folder, ask:

> Share my Haywire library: check that it is ready, then publish its first version.

The project's `CLAUDE.md` gives the agent the rules for a release.

## 1. A public name

`haywire init` names your library `hay-<name>`, and a `hay-` name stays on your computer. To
share, make the project with a public `haybale-` name:

```sh
uvx --python 3.12 --from haywire-studio haywire init my-lib --distname haybale-my-lib
```

Graphs already built under a `hay-` name: [Rename, then share](../collaboration/rename-then-share.md).

## 2. Your nodes

Write your nodes in the library under `barn/`, and try them in the studio as you go:
[Nodes](../components/nodes/node-canon.md).

## 3. A repository

Create an empty repository on any host (GitHub, GitLab, …), then in the project folder:

```sh
git remote add origin <your-repo-url>
git push -u origin master
```

Share publishes only what is committed; it stops and says so while a file is uncommitted.

## 4. Share

**In the studio.** Install the **Share** library once ([Subscribe and install](subscribe-and-install.md)).
Click **Share** in the icon bar on the far left (a cloud with an arrow), check the project
and its version, and click **Share…**. The wizard goes through *Check the project*, *Review
and decide*, *Publish* and *Published*. When the first step finds something to fix, it says
what, and offers a fix where it can, such as committing your changes.

**On the command line**, from the project folder: look first, then publish.

```sh
uv run --frozen haywire share --dry-run
uv run --frozen haywire share --bump patch
```

Either way, sharing raises the version, writes `marketstall.toml` and the subscribe link in
your README, then commits, tags and pushes by itself.

## 5. Tell people

Your README now shows the link to your `marketstall.toml`. Others paste it into **Add
source…** in their Marketplace and install your library from there
([Subscribe and install](subscribe-and-install.md)).

Next time: [Share an update](../collaboration/share-an-update.md). Every detail, and what
the checks look at: [Sharing libraries](../guides/sharing-libraries.md).
