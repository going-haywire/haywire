---
name: project_uvicorn_proxy_headers
description: uvicorn's proxy_headers default rewrites scope["client"] from X-Forwarded-For for a peer at 127.0.0.1, before any studio middleware sees the request
type: project
---

The studio calls `ui.run` without `proxy_headers` or `forwarded_allow_ips`, so uvicorn runs its
defaults: `proxy_headers=True`, `forwarded_allow_ips="127.0.0.1"` (or `$FORWARDED_ALLOW_IPS`).
For a request whose TCP peer is exactly `127.0.0.1` and that carries `X-Forwarded-For`, uvicorn
replaces `scope["client"]` with the forwarded address before `IPAllowlistMiddleware`, the auth
gate or a page handler run. A peer at `::1` or `127.0.0.2` is left alone.

**Why:** `scope["client"]` is then not always the TCP peer. A process on this machine can make its
request look like any address by sending `X-Forwarded-For`, and a proxy at `::1` with a forwarded
remote client still looks like loopback.

**How to apply:** never decide "this machine" from `scope["client"]` alone. Use
`is_loopback_request` (`haywire_studio.network.ip_filter`), which also counts any proxy header as
remote. The allowlist lets every loopback peer in, so the rewrite can only make it stricter there.
