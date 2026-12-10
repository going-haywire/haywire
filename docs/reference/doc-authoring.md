---
status: current
version: dev
doc_template: reference
scope: The rules a page of this docs site follows — the kinds of docs and where each one's truth lives, the refactor test, the templates and their Diátaxis kinds, embedding and naming code, the shape of a concept page, front matter (an ADR's status and its missing numbers included), and the strict build
see-also:
  - ../adr/0098-docs-say-what-the-code-cant.md
  - coding-standards.md
  - glossary.md
---

# Writing a doc page

The rules for a page in this site (`docs/`, built by `mkdocs.yml`). The reasons are
[ADR 0098](../adr/0098-docs-say-what-the-code-cant.md). The library docs that
`uv run haywire docs` generates are a separate pipeline.

## 1. Docs say what the code can't

Code is the one truth for *what* and *how*. A page holds only what code can't say:

| Kind | Content | Its truth lives in | Drift guard |
|---|---|---|---|
| Contract | public API: names, signatures, parameters, returns, raises, promises | docstrings in `haywire.api` and `haywire.api.workbench` | generated |
| Catalogue | which components, CLI commands and file fields exist | code, decorators, `haybale.toml` | generated |
| Example | one small, complete, tested example per extension point | real files in `barn/` | tag embed, tests |
| Intent | why: decisions, rejected alternatives, invariants | ADRs, concept pages | review |
| Orientation | mental model, vocabulary, map of parts, tutorials, how-tos | prose | code names only as checked references |
| Process | workflow, roles, standards | prose | review |
| Traps | non-obvious failure modes | `.insights/` | symbols grep-checked |

**The refactor test.** A sentence that would have to change after a refactor that keeps
behaviour the same belongs in code (a docstring, a type, a comment:
[CS-D1](coding-standards.md#cs-d1-each-kind-of-information-has-one-place)), not on a page.

## 2. Readers, kinds and templates

**Readers.** *Use* pages (studio users) are for people first: short, visual, task first,
with a "let your agent do it" path. *Build* (library authors) and *Develop* (contributors)
pages are for agents first, people second. *Reference* serves all. One source, two
channels: the site and the Farmhand bridge serve the same page (`serve`, §5).

**Kinds.** Inside each audience a page is one Diátaxis kind: a **tutorial** takes a
newcomer to a first success, a **how-to** gets a competent reader through one task, a
**concept** page explains a part of the system (§3), a **reference** page is looked up.
Each `doc_template` is one kind:

| `doc_template` | Kind | Shape | Copy from |
|---|---|---|---|
| `tutorial` | tutorial | a newcomer's first success: what you will make → before you start → numbered steps, each saying what you see → what you learned → next | `use/first-graph.md` |
| `guide` | how-to | cross-cutting how-to, not tied to one extension point | `guides/panels.md` |
| `workflow` | how-to | who it is for → a sequence diagram (a lane per actor, the user's decisions ①②③) → a step table linking each step to the one home of its rule or command; restates no rule | `collaboration/task-with-live-check.md` |
| `canonical-example` | how-to | extension-point authoring guide: what it solves → how it fits → worked example → pitfalls | `components/nodes/node-canon.md` |
| `system-reference` | concept | framework-internals deep dive: overview → lifecycle → key types → extension points | `architecture/session-and-state/session-and-state-arch.md` |
| `impl-spec` | concept | implementation-level spec (data flow, file formats, internal contracts) | `haybale/metadata-flow.md` |
| `tour` | concept | a part of the product as a person sees it: what it is for → its parts, where each is and what it is for → what holds across them → next | `use/studio-tour.md` |
| `reference` | reference | lookup table / field-by-field spec | `reference/files/marketstall-toml.md` |
| `glossary` | reference | the one term-definitions page | `reference/glossary.md` |
| `design-guide` | reference | the one design-tokens page | `reference/design-guide.md` |
| `landing` | — | the one home page, outside the tabs: what Haywire is, the three doors, how to start | `index.md` |

A template is a promise other pages of its kind keep: use an existing one before adding
one.

## 3. A concept page

- **Purpose:** what the part is for, in a paragraph.
- **Parts and their responsibilities:** one line each.
- **Invariants:** what always holds.
- **Links:** the ADRs that decided it, and the API reference.
- **No walkthrough of methods:** what a method does is its docstring.
- **One or two screens.**

## 4. Code on a page

### Embed by tag only

Mark the region in the source file, named for what it shows, unique in the file:

```python
# ;--8<-- [start:math_op_worker]
def worker(self, context: ExecutionContext, value_a: float, value_b: float, operator: str) -> str | None:
    ...
# ;--8<-- [end:math_op_worker]
```

and embed it by tag:

```text
;--8<-- "barn/haybale-example/haybale_example/nodes/math_operation.py:math_op_worker"
```

The build inlines it, and fails when the file or the tag is gone (`check_paths: true`).
The line-range form (`path:start:end`) is not used: when lines move it shows the wrong
code and nothing fails. `tests/scripts/test_docs_embeds.py` fails on one. To show the
syntax itself, as this page does, write `;--8<--`: the build drops the `;` and embeds
nothing.

One exception: a file that cannot carry comment markers (a JSON catalog entry), or one
that is copied whole (a node template), is embedded whole, `--8<-- "path"`.

A library component's embed also prints its registry key,
`<library>:<component type>:<class name or registry_id>` (see the
[glossary](glossary.md)): from `MathOperationNode`, registry key
`haybale-example:node:MathOperationNode`. Read the library's distribution name from its
`pyproject.toml` and an explicit `registry_id=` from the decorator, not from memory.

### Name code only as a checked reference

Prose names a symbol only as a checked reference: a link to its page in the generated
[API reference](api/index.md), or a tag embed. The link is relative, with the name in
backticks as its text:

```markdown
[`BaseNode`](../reference/api/BaseNode.md)                 <!-- from a page in guides/ -->
[`BaseNode.value`](../reference/api/BaseNode.md#value)     <!-- a member: its section -->
[`FLOAT`](../reference/api/types.md#float)                 <!-- a builtin datatype -->
```

- A class or function of `haywire.api` or `haywire.api.workbench` has the page
  `reference/api/<Name>.md`, and each of its members a section, anchored by the member's
  name in lower case. A function whose name differs from a class's only in case is
  `<name>-function.md` (`settings-function.md` beside `Settings.md`).
- A constant is a section of `constants.md`, a builtin datatype (`FLOAT`, `VEC2F`, …) of
  `types.md`; the [API index](api/index.md) lists every page.
- The strict build checks the page and the anchor, so a renamed or removed name fails it.
- A name outside the two modules is internal and has no page: name as few as you can, in
  backticks. P4 of `workbench/plans/2026-12-05-docs-quality.md` removes the existing ones
  that fail the refactor test (§1) as it rewrites each page.

The pages are generated from the docstrings and never committed (§6): what a name does
is its docstring's to say, the page's to link.

A path to source is a backticked path or a GitHub URL, never a markdown link: a link to a
file outside `docs/` fails the build.

### Links between pages

Relative `.md` paths, never a built URL or a bare folder (`orchestrators/index.md`, not
`orchestrators/`). An anchor is the heading as MkDocs writes it: lowercase, spaces to
hyphens, punctuation dropped (`### 5.1 Dry run` → `#51-dry-run`).

## 5. Front matter

```yaml
---
status: draft
doc_template: guide
scope: Read when … — what the page covers
serve: product
see-also:
  - ../reference/glossary.md
---
```

| Key | | Values |
|---|---|---|
| `status` | required | `placeholder`: not written yet, and the body says so. `draft`: written, not checked against the code. `current`: checked against the code it describes. |
| `doc_template` | required | one value of §2 |
| `scope` | required | one sentence, third person: what the page covers. A served page's scope is all an agent sees of it before reading, as its line in the bridge's index, so it opens with when to read the page, *Read when …* or *Read before …*, then a dash and what the page covers: `Read when declaring a node's ports — as_inlet / as_outlet / as_config, …`. Keep it to one line of the index. |
| `see-also` | optional | relative paths to the few pages a reader goes to next |
| `serve` | optional | `product`: listed in the index the Farmhand bridge gives every agent session, served as `farmhand://docs/<path>` from the docs haywire-core ships (snippets expanded, links rewritten). `developer`: listed for sessions in the org's repositories, served as `farmhand://dev/<path>` from the folder `[tool.haywire.agents] developer-docs` names, snippets as written, links rewritten (to `farmhand://dev/…` for another `developer` page, `farmhand://docs/…` for any other). Every canon is `product`; beyond them, mark only the pages an agent should read before a task; every page is in `farmhand://docs/_manifest`. |
| `version` | optional | `dev`: the page describes how we work on Haywire (the workflow, the commands of a checkout, the rules code and pages are written by), which follows `master`, not what a release does. In every released version of the site (`latest`, `0.6`, …) the page opens with a note linking the same page under `dev` ([the versions](docs-pipeline.md#versions)). Every page in `collaboration/` takes it except the Build pages (`share-an-update.md`, `rename-then-share.md`); so does any other page a contributor reads for today's way of working. |

Front matter is YAML: quote a value that holds `: ` (`scope: "Core perspective: …"`).
MkDocs drops front matter it cannot parse without a word. An ADR in `docs/adr/` has its
own front matter (below).

### ADRs

An ADR's front matter (`name`, `description`, `status`, `see-also`) is copied
from the latest ADR. Its `status` is one of:

| `status` | Meaning |
|---|---|
| `accepted` | The decision holds. |
| `superseded-in-part by ADR-NNNN` | A later ADR replaced part of it; more than one successor is a list (`by ADR-0073, ADR-0074`). The body says which part and links the successor. |
| `superseded by ADR-NNNN` | A later ADR replaced all of it, and the body says so. |

The [ADR index](../adr/index.md) lists every ADR with its status and successor, generated
from this front matter (§6). A number is never reused. Eleven are missing:

| Number | What happened |
|---|---|
| 0015 | *Promotion storage-key id*, folded into [ADR 0014](../adr/0014-promotion-as-direction.md) as its amendment on 2026-07-05 (`b07aca751`). |
| 0016 | *Cell-authoritative settings*, folded into [ADR 0013](../adr/0013-settings-single-cell.md) as its amendment on 2026-07-05 (`b07aca751`). |
| 0020 | *UiState, three-valued chrome*: named by the commits that built it (2026-07-06, `54552b7a5`) and linked from the setting canon, but the file was never committed; the dead link went on 2026-08-12 (`da98951b8`). The decision lives in the [setting canon](../components/settings/setting-canon.md) and the glossary's *UiState*; ADR 0033 still cites it. |
| 0021 | *watch() is a shadow() preset*, added on 2026-07-07 (`062c36e48`) and deleted in the ADR clean-up of 2026-08-12 (`306279714`). The decision lives in the [setting canon](../components/settings/setting-canon.md). |
| 0024 | *Library metadata, single source*, folded into [ADR 0025](../adr/0025-haybale-toml-is-canon.md) on 2026-08-12 (`306279714`). |
| 0039 | *Propagation mode replaces is_lazy*, folded into [ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md) and deleted on 2026-12-10 ([#465](https://github.com/going-haywire/haywire/pull/465)). |
| 0040 | *Unlinking reveals the own value*, folded into [ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md) and deleted on 2026-12-10 ([#465](https://github.com/going-haywire/haywire/pull/465)). |
| 0042 | *Wire types replace FlowType*, folded into [ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md) and deleted on 2026-12-10 ([#465](https://github.com/going-haywire/haywire/pull/465)). |
| 0044 | *The link ceiling*, folded into [ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md) and deleted on 2026-12-10 ([#465](https://github.com/going-haywire/haywire/pull/465)). |
| 0046 | *Callback absence and the immediate guards*, folded into [ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md) and deleted on 2026-12-10 ([#465](https://github.com/going-haywire/haywire/pull/465)). |
| 0048 | *Swinglets*, folded into [ADR 0105](../adr/0105-how-an-edge-carries-a-value-to-a-port.md) and deleted on 2026-12-10 ([#465](https://github.com/going-haywire/haywire/pull/465)). |

## 6. The build

```sh
uv run python scripts/generate_reference.py   # the API and CLI references and the ADR index, gitignored
uv run mkdocs build --strict
```

The script writes `reference/api/` from the docstrings of `haywire.api` and
`haywire.api.workbench`, the [CLI reference](cli/index.md) (`reference/cli/`) from the
parser of the `haywire` command, and the [ADR index](../adr/index.md) from each ADR's front
matter (`status`, `supersedes`) and heading; the build links to them, so it runs first. CI
runs both on every pull request, and the script once more with `--check`, which fails when a
public name, or a public method or property of a public class, has no docstring, and when a
command or an argument of the command line has no help text. The build fails on a dead link,
a missing anchor, a link to a file outside `docs/`, and a missing snippet file or tag. Run
both after you change a link, an embed, a public docstring or a command.

Which workflow runs these, how the site is deployed and how the docs reach the wheel and
Farmhand: [How the docs are built and published](docs-pipeline.md).

### Pictures of the studio

A picture of the studio is never taken by hand: it is a **scene**, a function in
`scripts/scenes.py` that drives a scratch studio to a state (Farmhand builds the graph,
Playwright sets the view by `data-testid`) and names what to capture. A page shows it by
linking the file it makes, with alt text that says what the picture shows, since agents get
the alt text only:

```markdown
![What the picture shows, in words](../images/scenes/<scene>.png)
```

```sh
uv run python scripts/generate_scenes.py --check   # every scene linked from a page, every linked picture made
uv run python scripts/generate_scenes.py           # docs/images/scenes/, gitignored; needs Playwright's Chromium
```

The pictures are gitignored like the references, so a page that links one builds only after
the generator ran. The pictures that ship are CI's (Linux); a local run is a preview. CI's
`docs` job uploads them as the `docs-scenes` artifact. The design:
[UI documented by script](https://github.com/going-haywire/haywire/blob/master/workbench/plans/2026-12-06-ui-by-script.md).

## 7. Where a page lives, and style

- `components/<area>/<area>-canon.md`: extension points. `architecture/<area>/<area>-arch.md`:
  framework parts. `haybale/`: libraries, packaging, marketplaces. `guides/`: tasks across
  components. `use/`: working in the studio, from installing it to sharing a library.
  `collaboration/`: how people work together. `reference/`: shared truth.
  `archive/`: kept, not maintained. A folder is a topic, not a reader: a new page also goes
  into `nav:` in `mkdocs.yml`, under its reader's tab and its kind.
- Second person, present tense; what a page solves before how it works.
- A page changes in the same change as the behaviour it describes. Glossary entries and
  ADRs describe what landed and are written with the code; a design session collects
  candidate terms and ADRs in its plan in `workbench/plans/`.
