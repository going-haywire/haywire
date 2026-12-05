# A read-only roster read for agent principals

| | |
|---|---|
| Status | landed; decided 2026-11-28 (1–4) |
| Landed in | [#296](https://github.com/going-haywire/haywire/pull/296), ADR 0027 (amended), `packages/haywire-core/src/haywire/core/access/provider.py`, `haywire.api.workbench` |

Branch `feat/agent-principals`, 2026-11-28. Issue: [#292](https://github.com/going-haywire/haywire/issues/292).
Design round 2, 2.7 of [the research](2026-11-28-haybale-agents-research.md).

**Goal.** haybale-agents' Agents editor (principal picker), its chat (visibility, 2.3) and its
check before an agent starts need the agent principals' names and tiers, read live, through
the Workbench API. Never a token, hash or workspace path.

**Decided (2026-11-28):**

1. With authentication off, `agent_principals()` returns `None` (no roster in force); `()`
   means a roster with no agent that reaches this studio, and is also the fail-closed answer.
2. Agents scoped to another workspace are left out (the gate refuses them here).
3. Names: `agent_principals()` and `AgentPrincipal`.
4. One `AccessProvider` replaces the single-callable hook `set_access_resolver`; authentication
   stays in the studio (ADR 0027's layering holds).

## Steps

1. **Core, `haywire/core/access/provider.py`** (was `resolver.py`): `AgentPrincipal` (frozen:
   `name`, `tier`), the `AccessProvider` protocol (`tier`, `agent_principals`),
   `set_access_provider` / `access_provider`, `resolve_tier`, `agent_principals`.
2. **Studio, `haywire_studio/auth/live.py`:** `RosterAccessProvider` over the `RosterCache`,
   `install_access_provider(cache, workspace_root=...)` (was `install_resolver`), and
   `workspace_allows`, shared with the gate. `app.py` passes its workspace root.
3. **Author API:** `AgentPrincipal`, `agent_principals` in `haywire.api.workbench`.
4. **Docs:** ADR 0027 amendment; glossary (Agent Principal, strategy hook); CS-S3 wording.
5. **Tests:** `tests/access_stubs.py` (`TierStub`) for tests that set a tier; new tests in
   `tests/core/test_access/test_provider.py`, `tests/auth/test_live.py`,
   `tests/auth/test_app_wiring.py`.

## Not in scope

Roster writes, the bridge, the gate's behaviour, any UI.
