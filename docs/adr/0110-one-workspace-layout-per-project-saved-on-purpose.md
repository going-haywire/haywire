---
name: one-workspace-layout-per-project-saved-on-purpose
description: a project has one unnamed workspace layout, shared by every session and every principal, in .haywire/workspace_state.json; a page opens with the last saved layout, its own changes stay on the page, and the file changes only when someone with edit access saves it
status: accepted
see-also: ADR-0004, ADR-0027, ADR-0096
---

# One workspace layout per project, saved on purpose

**Context.**

- The studio's layout is its slots' tabs, the active one, whether each slot is shown and its
  size ([ADR 0004](0004-semantic-slot-names.md)). Several people, with different access, can
  have the same project open at once ([ADR 0027](0027-studio-authentication.md)).
- The layout lives in the project's local `.haywire/` folder, which is never committed
  ([ADR 0096](0096-a-projects-haywire-folder-is-local.md)).
- Recorded on 2026-12-10 from the code (#408); the concept page is
  [the app shell](../architecture/studio/app-shell/app-shell-arch.md#invariants).

**Decision.**

- **One layout per project.** `.haywire/workspace_state.json` holds one layout, with no name,
  shared by every session and every principal. A new page opens with the last saved one.
- **A page's changes are its own.** Opening, switching, resizing and folding change only the
  page that did them.
- **Saved on purpose, with edit access.** The file changes only when someone with edit
  access chooses *Save workspace layout*; the button is shown to no one else, and the save is
  refused below edit.
- **Each slot owns its part.** A slot writes and reads its own entry; the file's holder knows
  nothing of slots. A `required` editor, an editor no longer installed and a document never
  saved are not written.

**Considered.**

- *Save on every change*: two sessions would overwrite each other's layout all the time, and
  a viewer's clicks would rearrange the studio for everyone.
- *A layout per principal*: what [#87](https://github.com/going-haywire/haywire/issues/87)
  asks; it is still open. A demoted principal's saved layout can still name editors above
  their tier; the slot does not draw them. Choosing per principal would supersede this ADR.
- *Named layouts*: no user has needed more than one per project.

**Consequences.**

- A person who wants a different arrangement rearranges the page and does not save.
- The layout follows the checkout, not the person: a clone starts with none.
