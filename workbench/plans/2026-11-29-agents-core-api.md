# C2: `list_volumes` in the Author API, a loopback flag on `SessionContext` (#292)

| | |
|---|---|
| Status | landed; decided 2026-11-29 (1a 2a 3b 4a) |
| Landed in | [#305](https://github.com/going-haywire/haywire/pull/305), ADR 0027, ADR 0065, `docs/architecture/volumes/volumes-arch.md`, `haywire.api` (`list_volumes`, `VolumeStatus`), `SessionContext.from_loopback` |

Core side of haybale-agents' S2, decisions 4b, 6b, 9a. Status: **decided 1a 2a 3b 4a (owner, 2026-11-29); implemented.** See *As built*.

**Lifted (lead, 2026-11-29):** the owner decided S2's 14a 15a 16a: a per-profile `local_only`
flag, on by default, binding admins too. haybale-agents refuses a chat on a `local_only` profile
when `from_loopback` is false, whatever the tier, so the flag is an authorization input and
fails closed everywhere below.

## What is there today

- `haywire.core.volumes` already has `list_volumes(store=None) -> list[VolumeStatus]`, used by
  the PathWidget, the `haywire volumes` CLI and the Volumes editor. `VolumeStatus` holds `key`,
  `label`, `description`, `location`, `exists`, `editable`, `suggested`. Neither name is in
  `haywire.api`; its neighbours (`ensure_volume`, `volume_location`, `volume_name`,
  `resolve_volume_path`, `VolumePath`, `VolumeError`) are. `volume_location()` already hands a
  library any volume's path, so `location` exposes nothing new.
- The owner library is the key's first part (`haybale-agents:volume:x`, `user:volume:x`,
  `haywire-core:volume:project`); nothing names it yet.
- `SessionContext.principal` is set in `HaywireApp.create_ui.main_page` from the request scope.
  That is the only place a browser session is made. The Farmhand bridge (stdio, then `/mcp`)
  makes no `SessionContext`: an agent has a `FarmhandContext` and its principal. The flag is about
  browser sessions only.
- The studio runs uvicorn with its defaults, **`proxy_headers=True` and
  `forwarded_allow_ips="127.0.0.1"`**. So uvicorn already rewrites `scope["client"]` from
  `X-Forwarded-For` when the TCP peer is 127.0.0.1. The studio's `IPAllowlistMiddleware`
  (installed only when exposed) then applies its own rightmost-untrusted rule with
  `network.trusted_proxies`.

## Change 1: `list_volumes` in `haywire.api`

- Export `list_volumes` and `VolumeStatus` (the return type a picker annotates) from
  `haywire.api`, next to `ensure_volume`. Add both to `tests/api/names.py`.
- Add `owner: str` to `VolumeStatus`, the key's library part (`"user"` for a user volume,
  `"haywire-core"` for the project volume), filled in `list_volumes`. A helper `volume_owner(key)`
  in `volumes/keys.py`, beside `volume_name`.
- Read-only: nothing else is exported, and the store stays internal.
- Docs: `volumes-arch.md` (the `VolumeStatus` line and *for a library author*), ADR 0065 gets a
  line under Consequences, glossary unchanged.
- Tests: `owner` for the three key kinds; `haywire.api.list_volumes is haywire.core.volumes.list_volumes`
  (the name-list test covers the rest).

## Change 2: `SessionContext.from_loopback`

- A plain field `from_loopback: bool`, set to `False` in `SessionContext.__init__` (fail closed:
  a test, headless or future session that nobody sets is not local), set in `main_page` beside
  `principal`.
- **What counts as loopback:** the session's client address, as resolved below, is in
  `127.0.0.0/8` or is `::1`, including the IPv4-mapped form `::ffff:127.x.x.x` (Python 3.12's
  `is_loopback` says no for that form, so it is unwrapped first). A missing or unparseable
  client is not loopback.
- **The resolved client** is one function, `client_address(scope, trusted_proxies)`, moved out
  of `IPAllowlistMiddleware._resolve_client` into `haywire_studio.network.ip_filter`, so the
  allowlist and the flag can never disagree. It starts from `scope["client"]`, which uvicorn has
  already resolved for a peer at 127.0.0.1, then applies `network.trusted_proxies`
  (rightmost-untrusted) from the security document, whether the studio is exposed or not.
- **Behind a proxy:**
  - A proxy on another machine: the TCP peer is that machine, so the session is not loopback
    unless the proxy is in `trusted_proxies` and forwards a loopback address (it never should).
  - A proxy on this machine that sends `X-Forwarded-For` (nginx, Caddy, Traefik by default):
    uvicorn takes the forwarded address, so a remote browser is not loopback. A browser on this
    machine through that proxy is loopback.
  - A proxy on this machine that sends **no** `X-Forwarded-For`: every client looks like
    127.0.0.1, so every session is "loopback". This cannot be told apart from a direct local
    browser by address. See decision 3.
  - A process on this machine that forges `X-Forwarded-For: <remote>` only makes its own session
    non-loopback: fail closed.
- **Per page load.** The flag is read once from the page request that makes the session; a
  reconnect keeps the session and its flag. A new page load makes a new session and reads it again.
- Docs: ADR 0027 gets a section (what the flag means, the rule above, that a library may gate on
  it, as `local_only` does, and what it cannot see: decision 3), `docs/guides/security.md` §4 a sentence for proxy setups,
  the `SessionContext` docstring. A new `.insights/` entry for the uvicorn `proxy_headers` default,
  which already affects the allowlist and which nobody wrote down.
- Tests: `client_address` / `is_loopback_client` for 127.0.0.1, 127.5.5.5, ::1, ::ffff:127.0.0.1,
  a LAN address, none, garbage, a trusted proxy with XFF loopback and remote; the allowlist's
  existing tests unchanged (same function). `main_page` sets the flag: a test through the page
  handler with a fake scope, like the `principal` one, if there is one; otherwise a unit test on
  a small `_session_origin(scope)` helper it calls.

No UI changes, so no live check.

## Needs a decision

1. **Names and shapes for the volumes.**
   a. Export the existing `list_volumes()` and `VolumeStatus`, with a new field `owner`.
   b. As a, without `owner`; a library splits the key itself (`key.split(":")[0]`).
   c. A new picker-only function, `volume_choices() -> list[(key, label, owner)]`, with no paths.
2. **Name of the flag on `SessionContext`.**
   a. `from_loopback: bool`.
   b. `is_loopback: bool`.
   c. `client_host: str | None` (the resolved address) plus `from_loopback`.
3. **A same-host proxy that sends no `X-Forwarded-For`.**
   a. Only document it (ADR 0027, security guide): the flag follows the address.
   b. Document it, and also treat a request that carries `Forwarded`, `X-Real-IP` or
      `X-Forwarded-Host` as non-loopback (fail closed on any sign of a proxy; a direct browser
      never sends them).
4. **Trusted proxies when not exposed.**
   a. Apply `network.trusted_proxies` to the flag always.
   b. Only when exposed, like the allowlist.

Recommended: 1a, 2a, 3b, 4a.

## As built

- Change 1 as planned (`volume_owner` in `keys.py`, `owner` on `VolumeStatus`).
- Change 2, 3b widened: `X-Forwarded-For` counts as a proxy sign too. uvicorn rewrites the
  client only for a peer at exactly `127.0.0.1`, so a proxy at `::1` would leave a forwarded
  remote client looking local. With every proxy header counting as remote, trusted proxies
  cannot turn a session local, so 4a has no effect and `client_address()` was not split out of
  the allowlist: the rule is `is_loopback_request(scope)` in `haywire_studio.network.ip_filter`.
- Documented in ADR 0027 (*Amendment (sessions from this machine)*), the security guide (*Reverse
  proxy with auth in front*), `.insights/project_uvicorn_proxy_headers.md`. `ssh -L` and a
  header-less proxy deliver a remote browser as local; the ADR names that.
