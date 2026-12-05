---
status: draft
doc_template: landing
scope: The home page — what Haywire is, the three ways in (Use, Build, Develop) with the first page of each, and how to start, yourself or through an agent
---

# Haywire

Haywire is a visual programming studio that runs in your browser. You build a program as a
graph: nodes do the work, and you wire them together. Some wires carry data from node to
node, others set the order in which the nodes run. The nodes come from libraries, Python
packages that you install from a marketplace or write yourself, and a change to a library's
code shows up in the studio while you work.

## Three ways in

- **Use**: build and run graphs in the studio, with libraries that others share.
  Start with [Subscribe and install](collaboration/subscribe-and-install.md).
- **Build**: write your own nodes and other components, then package and share them as a
  library. Start with [Nodes](components/nodes/node-canon.md).
- **Develop**: work on Haywire itself, alone or with agents. Start with
  [Setup and commands](guides/development.md).

The [Reference](reference/index.md) (glossary, file formats, standards) serves all three.

## Start

**Yourself.** With [uv](https://docs.astral.sh/uv/getting-started/installation/) and git
installed, create a project and open the studio:

```sh
uvx --python 3.12 --from haywire-studio haywire init my-project
cd my-project
uv run haywire
```

To work on Haywire itself, set up the clones as [Setup and commands](guides/development.md)
says.

**Ask your agent.** Tell your coding agent (Claude Code, Codex, Cursor, …):

> Set me up for Haywire: read
> https://raw.githubusercontent.com/going-haywire/haywire/master/docs/agents/start.md and
> follow it.

It checks your tools, asks whether you want to use Haywire or develop it, and takes you to a
running studio with its tools in your agent session ([the page it follows](agents/start.md)).
