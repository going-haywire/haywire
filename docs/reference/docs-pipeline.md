---
status: current
doc_template: reference
scope: Read when changing how the docs are generated, checked, deployed or shipped — the hand-written and generated parts and the script that makes each, the three pipelines (pull request, merge to master, release), the bake's link rewrites, and the two Farmhand channels with the order the docs folder is picked
see-also:
  - doc-authoring.md
  - publish_releases.md
  - ../guides/development.md
  - ../adr/0098-docs-say-what-the-code-cant.md
---

# How the docs are built and published

One source, `docs/`, reaches its readers three ways: the site on GitHub Pages, the
`farmhand://docs/…` resources inside the haywire-core wheel, and the `farmhand://dev/…`
resources a checkout of the org's repositories serves. This page says which parts are
written by hand, which are generated, and where each pipeline runs. How to write a page is
[Writing a doc page](doc-authoring.md); why the generated parts are never committed is
[ADR 0098](../adr/0098-docs-say-what-the-code-cant.md).

## Hand-written and generated parts

| Part | Where | Made by | Committed |
|---|---|---|---|
| Pages: guides, canons, concepts, ADRs, reference | `docs/**/*.md` | hand | yes |
| API reference | `docs/reference/api/` | [`scripts/generate_reference.py`](https://github.com/going-haywire/haywire/blob/master/scripts/generate_reference.py), from the docstrings of `haywire.api` and `haywire.api.workbench` | no |
| CLI reference | `docs/reference/cli/` | the same script, from the parser of the `haywire` command | no |
| ADR index | `docs/adr/index.md` | the same script, from each ADR's front matter and heading | no |
| Studio pictures | `docs/images/scenes/` | [`scripts/generate_scenes.py`](https://github.com/going-haywire/haywire/blob/master/scripts/generate_scenes.py), one scene each in [`scripts/scenes.py`](https://github.com/going-haywire/haywire/blob/master/scripts/scenes.py) | no |
| Embedded code | inlined at build time | `--8<--` tag embeds of real files in `barn/` | the source file |
| Baked docs | `packages/haywire-core/src/haywire/_baked_docs/` | [`scripts/bake_docs.py`](https://github.com/going-haywire/haywire/blob/master/scripts/bake_docs.py) ([below](#the-bake)) | no |
| Library docs | each library's `README.md`, `OVERVIEW.md`, `QUICKREF.md`, `docs/*.md` | `uv run haywire docs` ([CLI reference](cli/index.md)) | yes |

The library docs are a separate pipeline: they live in each library, not in `docs/`, and
are committed. CI's `docs` job regenerates them for every in-repo library and fails when
anything changed; the share pipeline regenerates a library's docs with the version it
publishes.

## The three pipelines

```mermaid
sequenceDiagram
    autonumber
    participant PR as Pull request<br/>ci.yml, job docs
    participant M as Merge to master<br/>docs.yml
    participant R as Release<br/>publish.yml, publish-testpypi.yml
    participant P as GitHub Pages
    participant W as haywire-core wheel

    Note over PR: generate_reference.py --check<br/>(every public name has a docstring,<br/>every command a help text)
    Note over PR: haywire docs --all, no diff<br/>(library docs current)
    Note over PR: generate_scenes.py --check<br/>(scenes and picture links match)
    Note over PR: generate_reference.py<br/>generate_scenes.py (uploads docs-scenes)<br/>mkdocs build --strict
    PR->>M: merged
    Note over M: generate_reference.py<br/>generate_scenes.py<br/>mkdocs build --strict
    M->>P: deploy site/ to gh-pages under /docs/
    M->>R: a version bump on master, or a tag
    Note over R: generate_reference.py --version vX.Y.Z<br/>bake_docs.py --version vX.Y.Z
    R->>W: uv build force-includes _baked_docs/ as haywire/docs/
```

| Trigger | Workflow | What it does with the docs |
|---|---|---|
| Every pull request | [`ci.yml`](https://github.com/going-haywire/haywire/blob/master/.github/workflows/ci.yml), job `docs` | checks docstrings and help texts, the library docs and the scene links; generates the references and the pictures (artifact `docs-scenes`); builds the site strictly. Nothing is deployed. |
| Every push to `master` | [`docs.yml`](https://github.com/going-haywire/haywire/blob/master/.github/workflows/docs.yml) | generates the references and the pictures, builds the site strictly and deploys it to the `gh-pages` branch under `/docs/`, beside the marketplace feed at the root, which it leaves alone. A newer run cancels an older one. |
| A release | [`publish.yml`](https://github.com/going-haywire/haywire/blob/master/.github/workflows/publish.yml), job `build` | generates the API reference and the ADR index at the release's tag, bakes the docs, builds the wheels. The pictures are not generated: the bake needs only their paths. |
| A `vTEST-X.Y.Z` tag | [`publish-testpypi.yml`](https://github.com/going-haywire/haywire/blob/master/.github/workflows/publish-testpypi.yml) | the same, with the tag read as `vX.Y.Z`, published to TestPyPI. |

When a release is made, and what else its workflow does: [Publishing releases](publish_releases.md).

## The bake

Raw `docs/` cannot be served over MCP: snippet directives ship unexpanded, relative links
resolve to nothing, and a link to a source file names a path the wheel does not hold.
`scripts/bake_docs.py` turns every `docs/*.md` into plain markdown, after
`generate_reference.py` has run (it refuses without the API reference):

| In the source | In the baked page |
|---|---|
| `--8<--` embed | the embedded code, expanded; a missing file or tag fails the bake |
| link to another page (`../guides/ports.md`) | `farmhand://docs/guides/ports.md` |
| link to a source file or folder of the repository | its GitHub `blob` or `tree` URL at the release's tag |
| picture under `docs/` (`![…](../images/scenes/first-graph.png)`) | its URL on the published site, from `site_url` in `mkdocs.yml`, alt text kept: the wheel ships no pictures, and the bake reads only the link, not the file |

The output goes to `packages/haywire-core/src/haywire/_baked_docs/`, gitignored but for a
`.gitkeep` that keeps editable installs building. The haywire-core wheel and sdist
include it as `haywire/docs/`. The link rewrite is shared with the developer channel
(below), in `haywire/core/docs/links.py`.

[`tests/farmhand/test_doc_keys_resolve.py`](https://github.com/going-haywire/haywire/blob/master/tests/farmhand/test_doc_keys_resolve.py)
fails CI when a registry key written in a page (`lib:kind:id`) no longer resolves.

## The two Farmhand channels

| Channel | Pages | Read from | Snippets | Links |
|---|---|---|---|---|
| `farmhand://docs/…` (product) | every page; the index lists those marked `serve: product` | the docs folder below | expanded when baked | `farmhand://docs/…` |
| `farmhand://dev/…` (developer) | the pages marked `serve: developer` | the folder `[tool.haywire.agents] developer-docs` names in the project's `pyproject.toml` (core: `docs`) | as written | `farmhand://dev/…` for another developer page, `farmhand://docs/…` for any other |

The front-matter key `serve` is defined in [Writing a doc page](doc-authoring.md#5-front-matter).

The product channel reads the first of these that exists, `docs_root()` in
`packages/haywire-core/src/haywire/core/docs/tree.py`:

1. `haywire/docs/` inside the installed package: an installed wheel, baked.
2. `_baked_docs/` beside the package: a checkout that ran the bake. Skipped once a page of
   the checkout's `docs/` is newer than the bake.
3. The checkout's `docs/`: raw, with snippet directives and relative links as written.

So a checkout that never baked serves raw pages, and one that baked serves the bake until a
page changes. The generated references reach either only after `generate_reference.py` ran.

## Previewing locally

The commands to generate the references and pictures and to serve or build the site are in
[Developing Haywire](../guides/development.md#build-packages-and-docs). A local picture is
a preview: the ones the site shows are CI's.
