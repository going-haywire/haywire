# A worktree studio's environment outlives `studio start`

Date: 2026-11-28 · Branch: `fix/worktree-studio-env` · Issue: [#299](https://github.com/going-haywire/haywire/issues/299) (and its comment)

| Status | landed; decided 2026-11-28 (1a–5a); checked live by the agent (below; [#301](https://github.com/going-haywire/haywire/pull/301#live-check)) |
|---|---|
| Landed in | [#301](https://github.com/going-haywire/haywire/pull/301) (the check), [going-haywire/umbrella#4](https://github.com/going-haywire/umbrella/pull/4) (the lasting environment), `dev/scripts/studio.py`, `docs/collaboration/workflow.md` (*Parallel sessions*) |

## Reproduced (this machine, 2026-11-28)

In this worktree, `python3 dev/scripts/studio.py start` (through the umbrella's
`~/.local/bin/haywire-studio`), 60 s until "is up" (temporary environment built: 99 packages,
haybale-agents built):

| What | Value |
|---|---|
| studio pid (sidecar) | 3709413, parent `systemd` (pid 1063): detached, `uv run` gone |
| `/proc/<pid>/cmdline` | `~/.cache/uv/builds-v0/.tmp7SRMvR/bin/python ~/.cache/uv/builds-v0/.tmp7SRMvR/bin/haywire --no-browser` |
| `VIRTUAL_ENV` = `sys.prefix` | `~/.cache/uv/builds-v0/.tmp7SRMvR` |
| `/proc/<pid>/exe` | `~/.local/share/uv/python/cpython-3.12.12-linux-x86_64-gnu/bin/python3.12` (the base interpreter, which stays; the venv's `bin/python` was a link to it) |
| `ls ~/.cache/uv/builds-v0/.tmp7SRMvR` | No such file or directory |
| `…/.tmp7SRMvR/bin/python -c 'print(1)'` (what `sys.executable` names) | No such file or directory |

So the process lives on its base interpreter, but `sys.executable` and `sys.prefix` name a
folder that is gone: everything that runs them later fails.

## The fix as the issue's comment proposes it, measured

Prototype (not committed, umbrella untouched): `<worktree>/.haywire/studio-env`.

1. `UV_PROJECT_ENVIRONMENT=<env> uv sync --project <umbrella> --frozen`
2. `uv pip install --python <env>/bin/python -e packages/* -e barn/*` (built without `--no-deps`: it resolves in 2.2 s and still installs a dependency a worktree added, as `--with-editable` did)
3. `exec <env>/bin/haywire "$@"`

Result: `haywire_studio` imports from the worktree; the env's scripts' shebangs name
`<env>/bin/python`, which stays.

| Cost | Measured |
|---|---|
| first build (step 1) | 1.7 s (uv's cache warm) |
| overlay (step 2) | 5.5–10.7 s: builds the 16 editable packages each time |
| sync on a later start (step 1 again) | under 2 s, but it puts the umbrella's copies back, so step 2 runs every start |
| per start in all | about 8–12 s before the studio boots (today: the temporary environment, 60 s to "up" including boot) |
| disk | 6.4 GiB apparent, **3.6 MiB exclusive** (btrfs: uv clones from its cache). On ext4 uv hard-links (shared too); a full copy only when the cache is on another filesystem than the worktree |
| cleanup | none needed: `.haywire/` is git-ignored and `git worktree remove` (what `finish` runs) deletes ignored files with the worktree; tested on a throwaway repository |

## The check after start (core)

- `write_identity` ([identity.py](../../packages/haywire-studio/src/haywire_studio/farmhand/identity.py)) adds `"executable": sys.executable`.
- `dev/scripts/studio.py start`, once `start` returns, reads `.haywire/studio.json`; if
  `executable` names no file it exits 1: "the studio runs from an environment that no longer
  exists (<folder>)". A sidecar without the key (older studio) passes silently.
- `haywire studio status` says the same, so `stop`/`status` name it too.
- Tests: `write_identity` writes the key; `studio.py`'s check on a sidecar with a present, a
  missing and no `executable`.

## Decisions

1. **Where the fix lives.**
   a. Both: the lasting environment in the umbrella's `bin/haywire-studio` (its own PR in
      going-haywire/umbrella), the check in core (this branch's PR).
   b. Umbrella only: no check; the trap can come back silently.
   c. Core only: `studio start` refuses or re-execs when `sys.prefix` is under uv's cache;
      core learns uv's cache layout for one caller's sake, and nothing is fixed, only reported.
   Recommended a: the cause is the umbrella's `uv run --with-editable`; the check is what
   makes it loud next time.
2. **When the environment is rebuilt.**
   a. Every start: sync, then the overlay (8–12 s).
   b. Only when the umbrella's `uv.lock` or the worktree's package list changed since the last
      build (a stamp in `.haywire/`): about 0 s on a restart, but an editable package whose
      metadata (entry points, dependencies) changed needs the stamp to notice it.
   Recommended a: simplest and still faster than today; b can follow if starts feel slow.
3. **Where it lives.** a. `<worktree>/.haywire/studio-env` (ignored, goes with the worktree).
   b. A folder under uv's cache keyed by worktree path (survives `finish`, needs its own cleanup).
   Recommended a: cleanup is free.
4. **The check's reach.** a. Sidecar `executable` + `studio.py start` fails + `haywire studio
   status` reports it. b. `studio.py start` only. Recommended a: `status` is what an agent
   runs when something looks wrong.
5. **haybale-agents' workaround** (`bridge_command()` through `uv --directory <project> run`,
   haybale-agents#3): a. keep it (matches `.mcp.json`). b. revert it after this. Recommended a:
   it is right on its own, and a project's studio never had the bug.

Then: docs (`workflow.md` *Parallel sessions*, `development.md` where a worktree studio
starts), an `.insights/` entry only if 1 b or c, and the live check (start a worktree studio,
interpreter still on disk, a dry-run marketplace install runs `sys.executable`).

Recommended: 1 a · 2 a · 3 a · 4 a · 5 a

## Checked (2026-11-28)

- New `bin/haywire-studio`, from a scratch umbrella linking this machine's repositories:
  `studio start` up in 15 s (was 60 s); the studio's `cmdline` and `VIRTUAL_ENV` name
  `<worktree>/.haywire/studio-env`, the sidecar records its `bin/python`, which exists after
  start and runs `-m haywire_studio farmhand bridge --help`; the marketplace dry run of
  `haybale-protokol-osc==0.0.4` (`uv pip … --python <sys.prefix>`) answered.
- The current umbrella script: `studio.py start` now prints "the studio runs from an
  environment that no longer exists (~/.cache/uv/builds-v0/.tmpELfsGl)" and exits 1;
  `haywire studio status` says the same.
