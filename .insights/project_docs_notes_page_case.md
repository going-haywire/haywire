---
name: haywire docs finds a lower-case notes.md only on macOS
description: The docs generator's default notes page is NOTES.md; a library whose file is notes.md gets a Notes section on macOS (case-insensitive disk) and none on Linux, so generated docs differ by machine
type: project
---

`_notes_page` (`packages/haywire-studio/src/haywire_studio/packaging/docs/generate.py`) reads
the page `haybale.toml` names in `notes`, else `NOTES.md`. On macOS's default filesystem
`NOTES.md` also opens `notes.md`; on Linux it does not. The builtin library has
`haywire/barn/builtin/notes.md` and no `notes` key, so `haywire docs` on a Mac adds a
`# Notes` section to its `OVERVIEW.md` that CI and Linux machines never write.

**How to apply:** after regenerating docs on a Mac, drop a `# Notes` section that appears in a
library with a lower-case `notes.md` and no `notes` key (`git checkout -- <OVERVIEW.md>`), or
name the page in `haybale.toml` (`notes = "notes.md"`) so every machine writes it.
