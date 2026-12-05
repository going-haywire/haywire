---
name: docs-say-what-the-code-cant
description: code is the one truth for what and how; the docs hold only what code can't say (contracts and catalogues generated, tested examples embedded by tag, intent, orientation, process, traps); a sentence a behaviour-preserving refactor would change belongs in code; prose names code only as a checked reference; pages sit in audience tabs, one Diátaxis kind each, and the site and Farmhand serve the same pages
status: accepted
see-also: ADR-0085, ADR-0092, ADR-0093
level: architectural
---

# Docs say what the code can't

**Context.**

- 17 of the 52 line-range embeds show the wrong code, cut mid-statement or past the end of the file, and the same code is baked for agents. Nothing fails: `check_paths` checks that the file exists, not that the lines still hold what the page says.
- Canon and architecture pages name symbols and paths that no longer exist, and some pages' `status` contradicts their body.
- No pull request built the docs: the deploy built on `master` without `--strict`, and link problems surfaced only as INFO.
- The same pages reach people on the site and agents through the Farmhand bridge, with no rule saying which reader comes first.
- The owner decided the doctrine on 2026-12-05 (issue #352; plan `workbench/plans/2026-12-05-docs-quality.md`, *Doctrine* and *Structure*, 1a–8a).

**Decision.**

- **Code is the one truth for *what* and *how*.** The docs hold only what code can't say:

  | Kind | Content | Source of truth | Drift guard |
  |---|---|---|---|
  | Contract | public API: names, signatures, parameters, returns, raises, promises | docstrings in `haywire.api` and `haywire.api.workbench` | generated |
  | Catalogue | which components, CLI commands and file fields exist | code, decorators, `haybale.toml` | generated |
  | Example | one small, complete, tested example per extension point | real files in `barn/` | tag embed, tests |
  | Intent | why: decisions, rejected alternatives, invariants | ADRs, concept pages | review; rarely changes |
  | Orientation | mental model, vocabulary, map of parts, tutorials, how-tos | prose | code names only as checked references |
  | Process | workflow, roles, standards | prose | review |
  | Traps | non-obvious failure modes | `.insights/` | symbols grep-checked |

- **The refactor test.** A sentence that would have to change after a behaviour-preserving refactor belongs in code (a docstring, a type, a comment), not in prose.
- **Prose names code only as a checked reference:** an autoref into the API reference, or a tag embed. Code is embedded by tag only.
- **The API reference is generated** from the docstrings of `haywire.api` and `haywire.api.workbench`.
- **Architecture pages are concept pages:** purpose, parts and their responsibilities, invariants, links to ADRs and the API reference; no method-level walkthrough; one or two screens each.
- **Readers.** *Use* pages are for people first: short, visual, task first, with a "let your agent do it" path. *Build* and *Develop* pages are for agents first, people second. One source, two channels: the site and the Farmhand bridge serve the same pages.
- **Structure.** Tabs by audience (*Use*, *Build*, *Develop*, *Reference*), and inside each the Diátaxis kinds: tutorial, how-to, concept, reference. Each `doc_template` maps to exactly one kind; a page is one kind.

**Considered.**

- *Line-range embeds for `barn/` code*, the earlier rule in `doc-authoring.md`: quick to write, but a line inserted above the range shifts it with nothing failing, as 17 of 52 had.
- *Architecture pages that walk through methods*: they restate the code, and drift from it.

**Consequences.**

- `docs/reference/doc-authoring.md` holds the rules. CI builds the docs with `mkdocs build --strict` on every pull request, with dead links, bad anchors and links out of `docs/` raised to warnings, so each fails the build; so does a missing snippet file or tag.
- The rest follows in the plan's packages: the generated API reference that checked references point to (P2), every embed by tag and every code name in prose checked or gone (P3), concept pages (P4), the nav by audience and kind (P5).
