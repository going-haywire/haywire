---
status: draft
doc_template: landing
scope: The home page — what Haywire is, the three ways in (Use, Build, Develop) with the first page of each, and how to start, yourself or through an agent
---

# Haywire

Visual programming for you and your agent. Build graphs together in the browser, with as many people and agents as you like. New nodes run the moment they're written. Share yours with one button; install what others share.

## Three ways in

- **Use**: working in the studio. Start with
  [Subscribe and install](collaboration/subscribe-and-install.md).
- **Build**: writing your own nodes and libraries. Start with
  [Nodes](components/nodes/node-canon.md).
- **Develop**: working on Haywire itself. Start with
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
