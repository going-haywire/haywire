---
status: current
doc_template: guide
scope: Installing Haywire on your computer — uv and git, a project made by haywire init, and the studio open in your browser, or an agent doing it for you
see-also:
  - first-graph.md
  - ../agents/start.md
  - ../guides/security.md
---

# Install and run

At the end you have a project folder of your own with Haywire in it, and the studio open in
your browser.

**Let your agent do it.** Tell your coding agent (Claude Code, Codex, Cursor, …):

> Set me up for Haywire: read
> https://raw.githubusercontent.com/going-haywire/haywire/master/docs/agents/start.md and
> follow it.

## 1. Two tools

| Tool | Check | If it is missing |
|---|---|---|
| uv | `uv --version` | macOS, Linux: `curl -LsSf https://astral.sh/uv/install.sh \| sh`; Windows: `winget install --id=astral-sh.uv -e` |
| git | `git --version` | macOS: `xcode-select --install`; Linux: your distribution's package (`sudo apt install git`); Windows: `winget install --id Git.Git -e` |

uv fetches the Python Haywire needs by itself.

## 2. A project

In the folder where the project should live:

```sh
uvx --python 3.12 --from haywire-studio haywire init my-project
```

This makes the folder `my-project`: an empty `graphs/` folder for your graphs, one
[library](../reference/glossary.md#library-plugin-system) of your own in `barn/`, and
Haywire installed into the project. The folder is a git repository with a first commit. It
ends with *Project 'my-project' created successfully!*

Your library is called `hay-my-project`. A `hay-` name stays on your computer; to share the
library one day, give it a public name now, as [Create and share](create-and-share.md) says.

## 3. Open the studio

```sh
cd my-project
uv run haywire
```

The studio starts in this terminal and opens in your browser at `http://127.0.0.1:8124`.
Ctrl+C in the terminal stops it.

To keep the terminal free, run it in the background and stop it when you are done:

```sh
uv run haywire studio start --browser
uv run haywire studio stop
```

The studio answers only on this computer. A sign-in page instead of the studio means
authentication was turned on on this computer: [Security](../guides/security.md).

Every command and its options: the [CLI reference](../reference/cli/index.md).

Next: [Your first graph](first-graph.md).
