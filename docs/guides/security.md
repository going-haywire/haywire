---
status: current
doc_template: guide
scope: Read before opening the studio to other machines — network location, authentication, TLS and the Farmhand MCP mount, as one security document and one set of CLI commands
see-also:
  - ../adr/0028-security-document.md
  - ../adr/0026-studio-network-exposure.md
  - ../adr/0027-studio-authentication.md
  - ../reference/glossary.md
---

# You are safe ... but

If you are running the studio without any special configuration described in this guide means: You are safe.

Nevertheless, there is no way to sugar coat the fact, that haywire is from a computer security perspective one big code injection surface. Whoever can reach the studio can execute arbitrary Python through the graph editor. This is by design: It assumes that whoever is using it is trusted to do so.

But if you choose to leave the safe default configuration because you want to give access to the studio from outside the local machine, it is thus of paramount importance to understand the security model and to configure it correctly. Haywire Studio comes with a set of CLI commands to configure its security. They are designed to make it hard to misconfigure the setup in a way that would leave it exposed to untrusted users (or whatever lurks nowadays in the dark corners of the internet).

This guide covers everything that decides *who that is* and *what
they can prove before they get in*: where the studio can be reached from, who
may connect once it's reachable, whether the wire between them is encrypted,
and what the Farmhand MCP mount adds on top. For the design rationale behind
the shape of these controls, see [ADR-0028](../adr/0028-security-document.md);
for the network-layer mechanics specifically, see
[ADR-0026](../adr/0026-studio-network-exposure.md); for the authentication
gate, see [ADR-0027](../adr/0027-studio-authentication.md).

Sandboxing the graph editor is out of scope for all of it — a principal who
can edit a graph holds the authority of the studio process, by design. See
[§11](#11-no-sandbox-no-multi-tenancy).

## 1. Default: local only

Out of the box, `uv run haywire` binds to `127.0.0.1` only. Nothing off-box
can reach the studio, the code-intelligence endpoints, or the Farmhand MCP
server, regardless of what else is configured — the OS refuses the
connection before any application-level check runs.

Every control that decides who can reach this studio lives in one file,
`~/.haywire/security.json`, changed only from the command line, with the
studio stopped. The default is loopback-only, authentication off,
for every fresh installation.

## 2. The four axes

Everything in this guide is one of four independent axes, each read once at
process startup — **changing any of them requires restarting the studio**;
there is no live-reload path for any of them.

| Axis | Question it answers | Command | Covered in |
| --- | --- | --- | --- |
| Network location | Which machines can open a connection at all? | `haywire network` | [§4](#4-opening-the-studio-up), [§5](#5-cidr-syntax), [§7](#7-running-on-a-server) |
| Authentication | Who, once connected, is let in? | `haywire auth`, `haywire user` | [§9](#9-managing-principals) |
| TLS | Is the traffic between them encrypted? | `haywire ssl` | [§8](#8-serving-https) |
| Farmhand | Is the MCP tool endpoint served, and to whom? | `haywire farmhand` | [§6](#6-the-mcp-endpoint) |

All four are fields of one document, `~/.haywire/security.json`
([§10](#10-the-security-document)), and none of them is a checkbox in a
settings panel. That is not an accident of implementation — a checkbox
cannot express "you may only turn this on if the other three axes are
already in a safe state," and three of these four axes have exactly that
kind of precondition. `haywire security status` reads all four together and
reports the combinations a single-axis view cannot see — see
[ADR-0028](../adr/0028-security-document.md) for why the axes were split out
of the settings system that used to hold them.

## 3. What you are exposing

This is the honest inventory. Turning on network exposure (and widening the
allowlist beyond your own machine) puts the following in front of anyone in
the allowed range:

- **The studio UI itself.** Full graph editing is **arbitrary code
  execution** — a graph runs Python in-process. Anyone who can reach the UI
  and authenticate as a `view`, `operate`, `edit` or `admin` principal can run
  arbitrary code. There is no sandbox around what a graph can do. `view`, `operate`, `edit` and `admin` are only UI roles, not fine granular execution permissions. They are meant to prevent accidental changes, not to prevent malicious intent.
- **`/api/code-intel/complete`, `/info`, `/hover`.** Unauthenticated by
  design (they back inline editor autocomplete). The studio confines their
  `path` argument to the current workspace root plus everything on
  `sys.path` — a caller cannot walk the
  filesystem to arbitrary locations. Within those roots, though, the
  endpoints will happily disclose names, signatures, and docstrings via
  jedi's static analysis. This is not new capability beyond what a graph node
  could already obtain by importing the same modules, but it's reachable
  without going through the graph editor at all.
- **`/mcp` (the Farmhand MCP server).** Behind the same authentication gate
  as everything else once the studio is exposed — see
  [§6](#6-the-mcp-endpoint) for what guards it and why a second, MCP-specific
  credential is no longer part of the picture.

## 4. Opening the studio up

`haywire network expose` is a verb, not a switch, because safe exposure is
three coordinated preconditions and a checkbox cannot enforce any of them:

```sh
# with the studio stopped
uv run haywire auth enable          # need at least one admin first
uv run haywire ssl setup            # need TLS configured
uv run haywire network expose --ranges 192.168.1.0/24
```

Each of the three refusals below names the command that clears it, and
`expose` checks all three every time it runs — there is no way to end up
with a network binding wider than loopback while any one of them is false:

- **"the studio cannot be exposed with authentication off"** — run
  `haywire auth enable` first. Anyone who could reach an unauthenticated,
  exposed studio would be a full operator with no login required; see
  [§9](#9-managing-principals).
- **"the studio cannot be exposed without TLS"** — run `haywire ssl setup`
  first. Passwords and session cookies would otherwise cross the network in
  cleartext the moment authentication has anything to protect; see
  [§8](#8-serving-https).
- **"the studio cannot be exposed with an empty allowlist"** — pass
  `--ranges` naming at least one CIDR block. An exposed studio with no
  allowed ranges rejects every remote peer, which is real but not what
  "expose" plausibly means to type; see [§5](#5-cidr-syntax).

`haywire network seal` reverses the bind — the studio answers on loopback
again — and **keeps the allowlist you configured**. Sealing is the usual
temporary case (a laptop leaving the venue, a demo that just ended); keeping
the ranges means opening back up later is `haywire network expose --ranges
<same subnet>` again, not re-deriving the CIDR block from memory.

```sh
uv run haywire network status       # where the studio can currently be reached from
uv run haywire security status      # the full four-axis picture
```

## 5. CIDR syntax

The `--ranges` and `--trusted-proxies` arguments both take CIDR ranges,
in the notation Python's `ipaddress` module reads (host bits set in a block
are accepted). A few worked examples:

| Entry | Meaning |
| --- | --- |
| `192.168.1.42/32` | A single host — `/32` matches exactly one address. |
| `192.168.1.0/24` | A subnet — the whole `192.168.1.x` range. |
| `10.21.36.0/21` | A subnet — the whole `10.21.36.x` - `10.21.43.x` range. |
| `10.0.0.0/8` | The entire RFC-1918 `10.x.x.x` block. |

Multiple entries are comma-separated in one argument:

```sh
uv run haywire network expose --ranges "192.168.1.0/24, 10.0.0.0/8"
```

**Loopback is implicit.** `127.0.0.1`/`::1` are allowed unconditionally, before any list
membership check runs. You never
need to list loopback yourself, and — importantly — there is no way to
*exclude* it either.

Be careful reading the empty case the other way round, though: an
unreachable-by-others allowlist does **not** mean "allow everyone."
A peer is let in when its address falls in one of the ranges, which an
empty list never matches — this is exactly why `--ranges` is a
required argument to `expose` rather than an optional one, so the confusing
empty-list state is never reachable through the CLI at all. An invalid entry
refuses the write, with a clear error naming the offending value, rather
than a silently-unprotected process or a failure buried until the first
request.

## 6. The MCP endpoint

`haywire farmhand` configures the Farmhand MCP mount at `/mcp`:

```sh
uv run haywire farmhand enable          # serve /mcp
uv run haywire farmhand disable         # stop serving it
uv run haywire farmhand local-only      # reject requests whose Host isn't loopback (default)
uv run haywire farmhand allow-remote    # accept requests from any Host
uv run haywire farmhand status
```

`/mcp` is mounted inside the same ASGI app as the rest of the studio, so it
sits behind the same authentication gate as everything else: a bearer token
is required whenever authentication is on, and the studio cannot be exposed
with authentication off ([§4](#4-opening-the-studio-up)). An agent
connects with a roster token, the same roster that authenticates a browser
session. An agent in the project connects through the Farmhand bridge, which
sends the token of the agent principal `farmhand` itself (create it once with
`haywire user add farmhand --agent --tier edit`), so the token never passes
through the agent.

### `restrict_to_loopback`

This is the setting most likely to matter to you without your knowing it
exists, so it gets called out explicitly rather than left to a settings
table.

**What DNS rebinding is.** A page open in your browser — any page, not one
you'd suspect — can be scripted to resolve an attacker-controlled domain
name to `127.0.0.1` *after* it has already loaded, then issue requests to
that domain from JavaScript. Your browser sees a same-origin request to
`127.0.0.1` and attaches cookies and local trust to it exactly as it would
for any other request to localhost. If a local MCP server happens to be
listening on that port, the malicious page can talk to it as if it were an
invited client.

**Why a header check defeats it.** `restrict_to_loopback` has the MCP
SDK's transport security reject any `/mcp` request whose `Host`
or `Origin` header is not loopback. A browser sets that header honestly on
requests it issues itself — it is the one signal in this whole system a
browser cannot be talked into lying about — so a rebinding attempt shows up
with a `Host` value the browser wrote truthfully, and it's rejected.

**Why it does not stop `curl`.** The header is client-supplied, full stop.
`curl -H 'Host: 127.0.0.1:8124' http://<lan-ip>:8124/mcp` sails straight
through the check, because nothing about the header contradicts itself —
the check has no way to know the `Host` value doesn't match how the request
actually arrived. `restrict_to_loopback` is not a network-location control
and was never meant to be one; the peer-address allowlist
([§5](#5-cidr-syntax)) and the authentication gate are what actually decide
who can reach `/mcp` at all. This setting closes exactly one specific
attack — a browser talked into betraying itself — and nothing wider.

**When you would legitimately turn it off.** An MCP client running on
another machine — a colleague's laptop, a CI runner, an agent host that
isn't this box — needs the studio to accept a `Host` header that genuinely
isn't loopback, because from that client's point of view the studio's
address isn't `127.0.0.1`. That is exactly what `haywire farmhand
allow-remote` is for.

**Why doing so requires authentication.** With the header check off, the one
thing standing between an arbitrary web page and this studio's MCP tools —
including a tool that can add and execute a Python node — is whatever
guards `/mcp` otherwise. Without authentication, that is nothing.
`haywire farmhand allow-remote` therefore refuses to turn the check off while
`auth.enabled` is `false`: run `haywire auth enable` first. This is a
constraint on the *transition*, not on the resulting state — a document
that already has both off is not treated as corrupt on load, since that
combination can be reached by disabling authentication afterward, and
refusing to boot over it would be a lockout. `haywire security status`
reports it if it happens.

## 7. Running on a server

If you want to reach the studio from somewhere other than the machine it
runs on, three approaches work with today's trust model — all three keep
the studio itself talking loopback-only or allowlisted-only, rather than
trusting the open network directly.

### VPN / Tailscale (recommended)

Put the studio's host on a VPN or a Tailscale/WireGuard-style mesh network,
and leave network exposure off (or scope `--ranges` to just the VPN's own
subnet). Every peer on the VPN is implicitly trusted at the network layer,
which matches the studio's own trust model — anyone who can reach it is a
full operator either way, once authenticated. No studio-side change beyond
what's already required to expose at all.

### Reverse proxy with auth in front

Put nginx (or similar) in front of the studio, terminate TLS and
authentication there, and forward to the studio's loopback port. Two
arguments to `haywire network expose` matter for this shape:

- **`--trusted-proxies`** — set to the proxy's own peer IP (or CIDR range)
  so the studio's allowlist honours `X-Forwarded-For` from it when
  deciding the real client IP. Leaving it unset while exposed means every
  request appears to originate from the proxy itself — `haywire security
  status` flags this as a NOTE. The command refuses an entry that is not a
  CIDR range. If one gets into `~/.haywire/security.json` anyway (edited by
  hand), the studio starts **unexposed**, on loopback only, because a proxy
  it cannot trust would make every client behind it look like the proxy. The
  startup log has a `CRITICAL` line naming the entry, and `haywire security
  status` reports it. To fix it, run `haywire network expose --ranges <cidr>
  --trusted-proxies <cidr>` again with the corrected value, then restart the
  studio.
- **`--hostname`** — set to the hostname the proxy fronts, e.g.
  `haywire.example.com` or `haywire.example.com:443`. When
  `restrict_to_loopback` is on (the default), the studio adds this hostname to the MCP `allowed_hosts` and
  `allowed_origins` lists so the DNS-rebinding check doesn't reject
  legitimate proxied traffic. Concretely, it adds both the bare hostname and
  a `:port`-qualified form (skipping the port-qualified duplicate if you
  already included a port) to `allowed_hosts`, and both `http://` and
  `https://` origin forms to `allowed_origins` — the studio can't know which
  scheme the proxy terminates as, so it allows both. Leave `--hostname`
  unset and this list stays loopback-only, exactly as before.

The usual failure mode proxying this app specifically is the WebSocket
upgrade: the studio's entire live UI runs over Socket.IO after the initial
page load, so a proxy config that only forwards plain HTTP will load the
page and then go dead on every interaction. Make sure `Upgrade`/`Connection`
headers are forwarded:

```nginx
location / {
    proxy_pass http://127.0.0.1:8124;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

See [ADR-0026](../adr/0026-studio-network-exposure.md#pure-asgi-over-basehttpmiddleware-the-socketio-hole)
for why this matters at the ASGI layer, not just for nginx configuration.

A session through a proxy never counts as one from this machine, even a browser
on the proxy's own machine: a request carrying `X-Forwarded-For`, `Forwarded`,
`X-Forwarded-Host` or `X-Real-IP` is remote. Whatever a library allows only from
this machine (an agent profile marked *local only*, for example) is then refused
through the proxy. A proxy or tunnel that adds none of those headers makes every
browser behind it look local, so configure the proxy to send `X-Forwarded-For`, as
above ([ADR-0027](../adr/0027-studio-authentication.md#amendment-sessions-from-this-machine)).

### `ssh -L` (zero config)

`ssh -L 8124:localhost:8124 user@host` tunnels a local port to the studio's
loopback port on the remote machine. Works today with the default settings
— network exposure can stay off, since the tunnel presents as loopback
traffic on the remote end. No studio-side configuration at all.

## 8. Serving HTTPS

Without TLS the studio serves plain HTTP. On a loopback-only studio that is
fine — the traffic never leaves the machine, and this is reported as the
correct configuration it is, not as a warning. Once the studio is exposed,
`haywire network expose` already refuses to run without TLS configured
first, so this section covers how to configure it.

Two things follow once traffic does cross the network unencrypted (which
`expose` no longer permits, but is worth understanding as the reason the
precondition exists):

- The session cookie that *is* a principal's identity travels in cleartext
  on every request, as do passwords at login and agent bearer tokens.
  Anyone who can observe one request can replay it.
- **Browser features that require a secure context are unavailable.**
  `http://192.168.…` is not a
  [secure context](https://developer.mozilla.org/en-US/docs/Web/Security/Secure_Contexts)
  (`http://localhost` is, which is why this never reproduces on the machine
  you develop on), and there is no override.

    In practice this costs Haywire nothing today. `navigator.clipboard` is
    restricted this way, but the copy helper falls back to
    `document.execCommand`, so copy buttons still work. Camera and
    microphone are not affected at all — Haywire captures video server-side
    in Python (OpenCV, DepthAI), so no browser permission is
    involved. The rule only starts to bite if a library reaches for
    `navigator.mediaDevices`, geolocation, notifications or a service worker
    from the front end.

### One command

```sh
uv run haywire ssl setup
```

This generates a self-signed certificate, stores it in `~/.haywire/certs/`
(key `0600`, certificate `0644`), and writes the certificate and key paths
into `~/.haywire/security.json`. Restart the studio and it serves HTTPS.

The certificate covers `localhost`, `127.0.0.1`, `::1`, every non-link-local
address the machine currently has, the machine's hostname, its `<host>.local`
mDNS name, and the hostname you passed to `haywire network expose
--hostname`, if any. Add more with `--also`, repeatable:

```sh
uv run haywire ssl setup --also studio.example.com --also 10.21.136.88
```

### What the browser does

A self-signed certificate produces a full-page warning on first visit —
`NET::ERR_CERT_AUTHORITY_INVALID` in Chrome, `SEC_ERROR_UNKNOWN_ISSUER` in
Firefox, "This Connection Is Not Private" in Safari. This is **not** about
weak encryption. The connection is fully encrypted either way; the browser
is telling you it cannot verify *who* is on the other end, because the only
thing vouching for the certificate is the certificate itself.

You can click through ("Advanced" → proceed), and the origin then counts as
a secure context. But the exception is per-browser and per-device, and
non-browser clients (an MCP agent, `curl`, `httpx`) reject the certificate
outright with no interstitial to click.

To remove the warning entirely, make the machine trust the certificate:

```sh
uv run haywire ssl trust
```

That prints the platform command — `security add-trusted-cert` on macOS,
`update-ca-certificates` on Linux, `Import-Certificate` on Windows. Haywire
prints it rather than running it: it needs `sudo` and it modifies a system
trust store, which is not something a subcommand should do unannounced. Run
it once per machine that connects.

### Checking what you have

```sh
uv run haywire ssl status
```

Reports whether TLS is configured, which names the certificate covers, when
it expires, and — importantly — whether the address you are currently
reachable at is one of them. It always exits `0`; it reports rather than
judges, and "loopback only, no TLS" is reported as the correct configuration
it is.

It also catches the three states that make the studio refuse to start: a
missing certificate file, only one of the pair configured, and a key that
does not match its certificate.

### Moving between networks

A certificate is valid only for the names baked into it when it was signed.
A laptop that moves between a home LAN and a university network gets a
different IP in each, so a certificate listing only the home address will
be rejected at the other one.

Two things handle this. First, the `<host>.local` mDNS name is covered by
default and follows the machine, so `https://your-machine.local:8124` often
keeps working with no change at all — `ssl status` tells you when that
applies. Second, when you do need the new address in the certificate:

```sh
uv run haywire ssl update --refresh
```

`update` re-signs **reusing the existing private key** and preserves names
you added by hand, so it amends the certificate rather than starting over.
Use `--add` / `--remove` to change the list explicitly. Loopback names
cannot be removed.

Because trust stores pin the certificate rather than the key, anyone who
ran `ssl trust` must run it again after an update. The command says so.

### When a real certificate is the better answer

`haywire ssl setup` is deliberately limited to self-signed certificates,
which suit a LAN. If the studio is reachable from the public internet under
a real domain name, terminate TLS at a reverse proxy with a CA-issued
certificate instead (see [§7](#7-running-on-a-server)) and leave the
certificate/key paths unset — a proxy-terminated setup has no browser
warning and needs no per-machine trust step.

## 9. Managing principals

Authentication is a separate, independent layer from network location — off
by default. With it off, anyone who can reach the studio is a full
operator, and `haywire network expose` will not let you turn on network
exposure until it's on.

### Enabling it

Authentication needs at least one admin principal before it can be turned
on — the roster is empty otherwise and nobody could sign back in.

```sh
# with the studio stopped
uv run haywire user add alice --tier admin
uv run haywire auth enable
```

`auth enable` prompts for an admin username and password and verifies them
before writing the flag — a proof of recoverability, not a barrier against
an attacker (anyone who can run the command can also edit the JSON by
hand). It makes the realistic failure unreachable: turning on authentication
with a roster whose passwords nobody remembers, on a machine whose UI is
now the only way to fix it.

### Managing principals

```sh
uv run haywire user add <name> --tier {view,operate,edit,admin}      # a password-holding user
uv run haywire user add <name> --agent --tier {view,operate,edit,admin} # a token-holding agent
uv run haywire user add <name> --agent --tier edit --workspace <path> # scoped to one project
uv run haywire user token <name>                                      # an agent's token, nothing else
uv run haywire user list
uv run haywire user tier <name> {view,operate,edit,admin}
uv run haywire user passwd <name>
uv run haywire user remove <name>
uv run haywire auth status
uv run haywire auth disable
```

Once signed in, an admin can do all of this from the studio itself — the
account menu behind the `account_circle` icon at the bottom of the action
bar opens a roster editor with the same add/remove/re-tier/re-key
operations, plus live effect: a re-tiered or removed principal's open
session is evicted immediately, no re-login needed to see it take hold. The
account menu also shows who else is currently connected (both browser
sessions and MCP agents, the latter by last-seen time rather than a
possibly-stale online/offline flag).

Every mutation — CLI or UI — goes through the same document, so the two
surfaces can never disagree about who's allowed in.

An agent principal's token is the credential an MCP client presents. No
command prints it unasked: `haywire user add` and the studio's startup line
leave it out, so neither a terminal an agent reads nor the studio's log holds
it. An agent in the project needs none of this (the Farmhand bridge sends the
`farmhand` principal's token itself). For an agent elsewhere, fill the token
in on your own terminal: `claude mcp add --transport http farmhand
http://127.0.0.1:8124/mcp --header "Authorization: Bearer $(haywire user token
<name>)"`, or no header at all when authentication is off.

### What each tier and the lock allow

Tiers are cumulative: `view` < `operate` < `edit` < `admin`.

- **`view`** sees the graph, haystack, component docs, errors, log, shortcuts and activity. It can pan and zoom on the document level and select a haystack entry to look at it. It can select nodes and edges on the canvas (click, Shift-click, box select, `Mod+A`), which points Component Docs at the selected node, but cannot act on the selection, enter a Group, change a value, or start a graph; the Properties editor needs `edit`. The read-only affordances on cards (the diagnostics badge and its menu, the comment, pin tooltips) work at every tier.
- **`operate`** can additionally enter Groups and macro placements, change values on the operable widgets on node cards and the stage, and start and stop a graph in the haystack. It can select but cannot copy, has no context menus, no selection toolbar, no paste, cut, delete or duplicate, no Undo/Redo, no Properties writes, and cannot unlock.
- **`edit`** can copy and act on the selection, change the graph and its settings, use the Properties editor's writable panels, and save, the workspace layout included (one file per project). **`admin`** can also manage principals and write into a library: New Node, Clone to Library, Save new Macro…, Update Macro… and Edit Macro…; each is hidden below `admin` and refuses below it as well, whichever route raises it. Saving a macro document (`.hwm`) needs `admin` too, in the graph editor, the haystack editor and the `haybale-haystack_save_graph` tool alike. The editors of the project's code need `admin` as well: Files, the File Viewer, the Code Editor and the Component Source editor, and every control that opens one (the rows of the Files editor's menu, the canvas menus' Edit Source, the Errors editor's Open file and Open component, a settings row's Develop entries, the Marketplace's Edit marketplace file… and Library Detail's Open source and Open in CodeEditor); each is hidden below `admin` and refused below it. `edit` changes graphs, not the project's code, and loads a graph through the haystack editor's Load Graph.

The **lock** is a per-session, per-level switch (the document, an entered Group or a macro placement), never saved. The header lock button or `Mod+E` toggles it; unlocking needs the real `edit` tier. A locked level caps the session's level mode at `operate` for that level and keeps its selection; the cap never raises a lower tier. A graph can ask for a level to start locked (`open_locked`); a level inside a macro placement always opens locked, and a placement's own level unlocks only through Edit Instance (which detaches the placement and needs `edit`); deeper levels stay refused. Revert to Macro and Forget Macro Origin also need `edit`; Update Macro…, Save new Macro… and Edit Macro… need `admin`. Save needs the principal's real `edit` tier and ignores the lock; this holds in the graph editor header and in the haystack editor's entry Save and Save-as and its header Save and Save As. Stage view adds no rule of its own: the lock and the tiers apply in both views alike. An unlocked stage view allows every edit patch view allows, at the same level mode, and a locked stage view caps the session at `operate` like a locked patch view. The view switch itself needs only `view`. Delete is not remapped: in stage view it deletes the node from the graph. See [ADR 0054](../adr/0054-the-stage-view.md). Agents are not subject to the lock; the `haybale-graph-editor_operate` tool writes a value to a shown widget at `operate`. See [ADR 0051](../adr/0051-operate-tier-and-the-canvas-lock.md) and [ADR 0052](../adr/0052-instance-edit-by-detach-with-origin.md).

Enforcement has two layers. On the server, canvas handlers declare a level mode (a refused drag or resize snaps back), context menus and the selection toolbar do not open below level mode `edit`, and every user edit takes the edit route, which refuses an edit the session's level mode does not allow (see [ADR 0055](../adr/0055-every-user-edit-takes-the-edit-route.md)). In the browser, each canvas carries its level mode: below `edit` it starts no editing gesture and card content takes no pointer input, except the read-only affordances (diagnostics badge, comment, pin tooltips) in every mode and, from `operate` on, the operable widgets. The route is the refusal that counts; the browser gate is a second layer against accidents, and it is not access control: `pointer-events` does not stop keyboard focus. A fold opens and closes from `operate` on; an annotation's text needs `edit`, because its port is not [`operable`](../reference/api/DataPort.md#operable).

Editors and panels need `edit` unless they declare otherwise, so a surface that forgets to declare is hidden below `edit`. In the haystack editor, every action other than selecting an entry needs `edit`, except Start and Stop, which need `operate`; a control is not drawn below its tier, and its handler refuses too.

These are UI roles against accidents, not a sandbox: do not read `view` as "cannot mutate anything".

## 10. The security document

Everything in this guide is one axis of `~/.haywire/security.json`: mode
`0600`, three blocks (`auth`, `network`, `farmhand`), one file. It is
**machine-global**, never per-project, and it must never be committed to a
repository — nothing under `~/.haywire/` belongs in a project's version
control, and this file specifically holds password hashes, agent tokens,
and this machine's exposure decisions.

You do not normally edit it by hand — every CLI command in this guide reads
and writes it for you, validating as it goes so an invalid combination
(exposed with authentication off, TLS half-configured, an unparseable CIDR
entry) is refused before it's written. If you do edit it by hand anyway, or
it's touched by a bad merge or a partial write, the studio does not refuse
to start over it. At boot, the document is **sanitized**: any violation is
repaired in the safe direction (exposure off, TLS off, authentication off),
the reasons are logged at `CRITICAL`, and the same list is available on
demand:

```sh
uv run haywire security status
```

This is the one command that reads all four axes together and reports the
combinations a single-axis view can't — authentication on with TLS off, for
instance, which turns "enabling auth" into "putting a password on a wire
that reads in cleartext," a finding that `auth status` and `ssl status`
alone cannot each independently produce.

An allowed range that is not a CIDR range is dropped, so fewer peers
get in, and exposure goes off if none is left; a trusted proxy that is not a
CIDR range turns exposure off ([§7](#reverse-proxy-with-auth-in-front)). The
repair holds for that start only: the file stays as you wrote it until a
command rewrites it.

## 11. No sandbox, no multi-tenancy

The studio is one process, one filesystem, with no sandbox between whoever
reaches it and the host machine it runs on. Authentication adds *who* a
connection is — separate view/operate/edit/admin principals with their own
identity — but not *isolation*: there is no "read-only copy of the studio"
and no per-graph, per-node or per-file permission. Every principal who can
reach the studio sees the same live graphs, the same running execution and
the same haystack; a `view` principal cannot mutate them through the
studio's surfaces. None of the settings in this guide add a sandbox
around the graph editor — a principal who can edit a graph holds the
authority of the studio process, by design.
See [ADR-0026](../adr/0026-studio-network-exposure.md#consequences) and
[ADR-0027's non-goals](../adr/0027-studio-authentication.md#explicit-non-goals)
for the full framing.
