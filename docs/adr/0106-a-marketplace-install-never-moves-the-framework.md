---
name: a-marketplace-install-never-moves-the-framework
description: a marketplace install is one uv resolve into the studio's own environment with haywire-core, haywire-studio and nicegui pinned to their running versions, so a library that needs another framework fails at the resolver instead of replacing the running studio; each install resolves on its own, so it may still move another library's dependency
status: accepted
see-also: ADR-0001, ADR-0005, ADR-0081
---

# A marketplace install never moves the framework

**Context.**

- The Library Manager installs a catalog row into the environment the studio is running in,
  and enables it without a restart ([ADR 0001](0001-haybale-marketplace-carveout.md)).
- A library declares the framework it needs. A resolver left free would satisfy a library
  that wants another `haywire-core` by replacing the one the studio has loaded.
- Recorded on 2026-12-10 from the code (#405); the concept page is
  [the Library Manager](../haybale/marketplace/haybale-marketplace-arch.md#invariants).

**Decision.**

- **The framework is pinned on every install.** `haywire-core`, `haywire-studio` and
  `nicegui` are pinned (`uv pip install -c`) to the versions the running environment has,
  read from it, not from any declared requirement. A library that needs another version
  fails at uv's resolver, and the studio keeps running as it was.
- **Only these three.** The `haybale-*` libraries the framework is published with are not
  pinned: upgrading a library is what an install is for.
- **One resolve per install.** An install resolves the one row into the studio's
  environment; it is not a resolve of the whole project.
- **uv is the authority.** The marketplace's check of a row's declared `haywire-core`
  requirement is advisory, before the install; it may be missing or wrong, and the resolver
  decides.

**Considered.**

- *Let the resolver move the framework*: the studio's loaded code and the code on disk
  would differ until a restart, and a failed upgrade would leave the studio unable to start.
- *Resolve the whole project on each install*: it would keep every library consistent with
  every other, but each install would touch everything installed, and the framework could
  still move.
- *Pin every installed package*: no library could ever be upgraded through the marketplace.

**Consequences.**

- Installing one library can upgrade a package another library needed at an older version.
  Only a set proven to install together closes that: the
  [curated marketplace](../haybale/marketplace/curated-marketplace.md).
- Upgrading the framework is never a marketplace install; it is a step of its own outside the
  studio.
