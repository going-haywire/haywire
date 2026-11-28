# haybale-agents: research before design

Branch `docs/haybale-agents-research`, 2026-11-28. No issue yet (proposed text at the end).

**Goal.** A new library, *haybale-agents* (working name), that runs an agent chat inside the
studio. The agent reaches Haywire through MCP (the Farmhand bridge), and the library connects
to agent harnesses and AI providers, open-source ones on the user's own machine included.

**Decided by the brief:** research and a plan only. The agent reaches Haywire through MCP, not
through a new in-process API. Local, open-source providers are a first-class target.

**Status of the facts.** Every claim carries its source. Where only a secondary source was found
it says so. Facts about Haywire link to this repository. The spike (§0) was run on this machine
on 2026-11-28.

## Summary

- **ACP is the right protocol to build on.** The Agent Client Protocol is an Apache-2.0
  JSON-RPC protocol over stdio between a *client* (an editor, here the studio) and an *agent*
  subprocess. Zed and JetBrains govern it jointly. About 50 agents are in its registry: Claude
  (adapter), Codex (adapter), Gemini CLI, goose, OpenCode, Cline, Copilot CLI, fast-agent and
  others. Its Python SDK reached 1.0 on 2026-11-09 and 1.1.0 on 2026-11-26. **v1 is stable. v2
  is in preview** and removes the client-side file and terminal methods.
- **The spike works end to end.** Python SDK 1.1.0 drove `opencode acp` (free models, no
  sign-in). The agent took the Farmhand bridge as its MCP server in `session/new`, listed the
  bridge's tools, called `farmhand_studio_status` and wrote a file. It asked permission only for
  the file write, and only once an `ask` policy was set. **It never asked before calling an MCP
  tool**, and it wrote the file to disk itself, not through the client's `fs/write_text_file`.
- **What follows from that:** the ACP permission prompt is a courtesy the agent extends. It is
  not a boundary the studio enforces. The one boundary Haywire enforces is the one it already
  has: the Farmhand principal's tier (ADR 0027, ADR 0093).
- **Local models come through ACP agents that support them** (goose, OpenCode, fast-agent,
  Cline: each speaks to Ollama, llama-server, vLLM or LM Studio through an OpenAI-compatible
  endpoint). The first slice needs no agent loop of Haywire's own. Writing one is a later,
  optional slice.
- **Shape:** an ordinary haybale with an ASIDE-slot *Chat* editor, a `ChatState` (AppState)
  that owns the agent subprocesses, and agent profiles made by an admin in an Agents editor (design round 2). It reuses the
  Questionnaire's pattern: an editor in the ASIDE slot, an AppState that persists to
  `library_storage_dir`, and cross-session broadcast.
- **Home:** an org repository, `going-haywire/haybale-agents`. The protocol SDK, agent binaries
  and provider churn move faster than core's lockstep release.

## 0. The spike

[workbench/playground/acp_spike/acp_client_spike.py](../playground/acp_spike/acp_client_spike.py),
run as

```sh
uv run --no-project --with agent-client-protocol==1.1.0 \
    python workbench/playground/acp_spike/acp_client_spike.py          # opencode acp
OPENCODE_CONFIG_CONTENT='{"permission":{"edit":"ask","bash":"ask"}}' uv run … # second run
```

A `Client` subclass logs every `session/update`, answers `session/request_permission` by policy,
and serves `fs/read_text_file`/`fs/write_text_file`. It spawns the agent with
`spawn_agent_process`, calls `initialize`, `new_session(cwd, mcp_servers=[bridge])` with the
bridge as `McpServerStdio(command=<abs uv>, args=["--directory", <repo>, "run", "--frozen",
"--quiet", "haywire", "farmhand", "bridge"])`, then two prompts: "list the tools of `farmhand`
and call its status tool", then "create hello.txt".

| Question | Result |
|---|---|
| Does the SDK drive a real agent? | Yes. `initialize` → OpenCode 2.4.2, `protocolVersion 1`, capabilities `loadSession`, `mcpCapabilities.http`, `session/list/resume/fork/close`. Streams `agent_thought_chunk`, `tool_call`, `tool_call_update`, `usage_update`, `available_commands_update`; `stop_reason end_turn`. |
| Does the agent take the bridge from `session/new`? | Yes. It answered `farmhand_studio_connect, farmhand_studio_status` and "No studio is connected". It reached them through OpenCode's own code-mode tool (`execute` with `tools.farmhand.farmhand_studio_status({})`), so the client sees an `execute` tool call of kind `other`, not the MCP tool's name. |
| Permission on a file write, default config | **None asked**; the file was written. |
| Permission with `edit: ask` | `request_permission` with options `once`/`allow_once`, `always`/`allow_always`, `reject`/`reject_once`, title = the path, kind `edit`. |
| Permission on an MCP tool call, either config | **Never asked.** |
| Does the agent use the client's `fs/*`? | No, although the client advertised both. It wrote to disk itself. |

Settled: the SDK is usable as is; the bridge works as the agent's MCP server with no change;
approval and file access are the agent's choice, not the client's (§4).

## 1. The Agent Client Protocol

**What it is.** A JSON-RPC 2.0 protocol between a code editor (client) and a coding agent. Local
agents run as subprocesses and talk over stdio. Remote transport (streamable HTTP, WebSocket) is
"a work in progress", specified in a separate RFD
([introduction](https://agentclientprotocol.com/overview/introduction),
[overview](https://agentclientprotocol.com/protocol/overview.md),
[llms.txt](https://agentclientprotocol.com/llms.txt)). It is unrelated to IBM's older
*Agent Communication Protocol* (also "ACP"), which merged into A2A
([secondary](https://www.danilchenko.dev/posts/agent-client-protocol/)).

**How it works (v1)**
([overview](https://agentclientprotocol.com/protocol/overview.md),
[session setup](https://agentclientprotocol.com/protocol/session-setup.md),
[prompt turn](https://agentclientprotocol.com/protocol/prompt-turn.md),
[tool calls](https://agentclientprotocol.com/protocol/tool-calls.md)):

- The client calls `initialize`, then `authenticate` if needed, then `session/new {cwd,
  mcpServers}`, then `session/prompt`. The agent streams `session/update` notifications: message
  and thought chunks, `tool_call` and `tool_call_update`, `plan`, `usage_update`,
  `current_mode_update` and `config_option_update`. A turn ends with a `stopReason`:
  `end_turn`, `max_tokens`, `max_turn_requests`, `refusal` or `cancelled`. `session/cancel`
  stops a turn.
- **MCP servers belong to the client and are handed to the agent** in `session/new`. Every
  agent must accept stdio servers (`name`, absolute `command`, `args`, `env`). `http` and `sse`
  are gated by `mcpCapabilities`. Agents "should not" echo `env` or `headers` into updates or
  logs ([session setup](https://agentclientprotocol.com/protocol/session-setup.md)).
- **Permissions:** the agent calls `session/request_permission {sessionId, toolCall, options}`,
  and the client answers `{outcome: selected, optionId}` or `{outcome: cancelled}`. The option
  kinds are `allow_once`, `allow_always`, `reject_once` and `reject_always`. *The agent owns
  remembered decisions; `kind` is a UI hint.* The tool kinds are `read`, `edit`, `delete`,
  `move`, `search`, `execute`, `think`, `fetch`, `switch_mode` and `other`
  ([tool calls](https://agentclientprotocol.com/protocol/tool-calls.md)).
- **The client may offer** `fs/read_text_file`, `fs/write_text_file` and `terminal/*`
  ([file system](https://agentclientprotocol.com/protocol/file-system.md),
  [terminals](https://agentclientprotocol.com/protocol/terminals.md)). Whether an agent uses
  them is up to the agent (§0).
- **Sessions** can be loaded (`session/load` replays history), resumed, listed and closed, each
  behind a capability ([session setup](https://agentclientprotocol.com/protocol/session-setup.md)).
- **v2** ([migration](https://agentclientprotocol.com/protocol/v2/migration.md),
  [v2 overview](https://agentclientprotocol.com/protocol/v2/overview.md)) is "in Preview" and
  "not frozen". It makes `session/list`, `resume` and `close` baseline. It replaces modes with
  config options (`mode`, `model`, `thought_level`, …). It restructures permission requests
  around a `title` and `subject`. `session/prompt` returns a `messageId` and progress arrives as
  `state_update`. **It removes `fs/*` and `terminal/*`**: client-side tools go through
  client-provided MCP servers. That suits Haywire, whose client-side tools are already an MCP
  server.

**Maturity, licence, governance.** Apache-2.0 for every repository in the organisation, with no
CLA. Jointly governed by Zed and JetBrains as an interim model, with the stated aim of an
independent foundation; lead maintainers from Zed and JetBrains; decisions by RFD
([governance](https://agentclientprotocol.com/community/governance.md)). The spec repository
was last pushed 2026-11-26, and the ACP agent registry launched in beta on 2026-01-28
([JetBrains](https://blog.jetbrains.com/ai/2026/01/acp-agent-registry/),
[Zed](https://zed.dev/blog/acp-registry)).

**The python-sdk** ([repo](https://github.com/agentclientprotocol/python-sdk),
[PyPI](https://pypi.org/project/agent-client-protocol/),
[docs](https://agentclientprotocol.github.io/python-sdk/quickstart/)):

| | |
|---|---|
| Licence | Apache-2.0 ([LICENSE](https://github.com/agentclientprotocol/python-sdk/blob/main/LICENSE)) |
| Latest | 1.1.0, 2026-11-26; 1.0.0, 2026-11-09, "the first stable 1.x release" ([releases](https://github.com/agentclientprotocol/python-sdk/releases)) |
| Cadence | every 2–4 weeks since July 2026: 0.11.0 (07-05), 0.11.1 (07-27), 0.12.0 (08-01), 0.12.1 (08-16), 1.0.0rc1–rc3 (09-11, 09-21, 10-12), 1.0.0, 1.1.0 |
| Python | `>=3.10,<3.16` |
| Dependencies | `pydantic>=2.7`, `pydantic-core`; extras `http` (httpx, websockets, starlette) and `logfire` ([pyproject](https://raw.githubusercontent.com/agentclientprotocol/python-sdk/main/pyproject.toml)) |
| Protocol | stable v1 bindings (`schema-v1.35.0`); v2 experimental ([1.1.0 notes](https://github.com/agentclientprotocol/python-sdk/releases/tag/1.1.0)) |
| Client API | `spawn_agent_process(client, cmd, *args, env, cwd)` → `(conn, proc)`; a `Client` protocol with `session_update`, `request_permission`, `read_text_file`, `write_text_file`, `create_terminal`, … ([interfaces.py](https://raw.githubusercontent.com/agentclientprotocol/python-sdk/main/src/acp/interfaces.py)) |
| Caveats | 1.1.0 already broke unstable APIs (`mcp_message`, `connect_mcp`); docs lag the code |

The SDK also carries an unstable `McpServerAcp` / `mcp_message`: *MCP over ACP*, where the
client serves an MCP server through the ACP pipe itself. OpenCode reports `mcpCapabilities.acp:
false` (§0), so nothing depends on it yet.

**Who speaks it** ([agents](https://agentclientprotocol.com/get-started/agents),
[registry](https://github.com/agentclientprotocol/registry), its
[protocol matrix of 2026-11-27](https://github.com/agentclientprotocol/registry/blob/main/.protocol-matrix/latest.md):
42 agents probed, 41 `initialize` fine):

| Agent | How | Registry distribution, licence |
|---|---|---|
| Claude Code | adapter [`claude-agent-acp`](https://github.com/agentclientprotocol/claude-agent-acp) (Apache-2.0) over the Claude Agent SDK | `claude-acp` 0.113.0: binary (sha256) or npx; listed "proprietary" (the Claude backend) |
| Codex | adapter [`codex-acp`](https://github.com/agentclientprotocol/codex-acp) (the older zed-industries repository is archived) | npx `@agentclientprotocol/codex-acp@2.12.1`, Apache-2.0 |
| Gemini CLI | native, `--acp`; the first ACP agent | npx `@google/gemini-cli@0.71.1`, Apache-2.0 |
| goose | native, `goose acp` | binary (sha256), Apache-2.0 |
| OpenCode | native, `opencode acp` | binary (sha256), MIT |
| Cline | native, `--acp` | npx `cline@3.0.76`, Apache-2.0 |
| fast-agent (Python) | native | **uvx** `fast-agent-acp==0.10.66`, Apache-2.0 |
| GitHub Copilot CLI | native, `--acp` | npx, proprietary |
| also | Cursor, Junie, Kiro, Qwen Code, Mistral Vibe, Kimi, OpenHands, Devin, Pi (adapter) … | |

Registry entries pin a version and ship `binary` (per platform, with sha256), `npx` or `uvx`
distributions; clients fetch `https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json`
([registry page](https://agentclientprotocol.com/get-started/registry.md)). 26 of the 42
answer `session/new` with `auth_required` until the user logs in
([matrix](https://github.com/agentclientprotocol/registry/blob/main/.protocol-matrix/latest.md)).

**Clients:** Zed, JetBrains IDEs (from 2025.3.2; ACP agents need no JetBrains AI subscription
([JetBrains help](https://www.jetbrains.com/help/ai-assistant/2025.3/acp.html))), Neovim,
Emacs, Obsidian, several VS Code extensions, about 150 in all
([clients](https://agentclientprotocol.com/get-started/clients)), and T3 Code (§2).

## 2. How others solve it

| Product | Chat ↔ agent | Providers | MCP | Approvals |
|---|---|---|---|---|
| **T3 Code** | Per-provider adapters behind one `ProviderAdapter` boundary; "orchestration and clients read declared capabilities, never provider names" ([providers](https://github.com/pingdotgg/t3code/blob/main/docs/internals/03_providers.md)). Codex through `codex app-server` (JSON-RPC child process) ([CodexProvider.ts](https://github.com/pingdotgg/t3code/blob/main/apps/server/src/provider/CodexProvider.ts)); Claude through `@anthropic-ai/claude-agent-sdk` (`ClaudeProvider.ts`, read via the GitHub API); **every other agent through a strict, generic ACP adapter**, v2 preview with v1 fallback, installed from the registry with sha256 checks ([ACP providers](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-acp.md)) | whatever the agent supports | T3 injects its own authenticated MCP server into every session, and turns go on if it is unreachable | Four modes per thread (Supervised, Auto-accept edits, Auto, Full access). **"Never emulate missing permission modes … do not fake a mode by auto-answering approvals"**; "a misleading permission guarantee in T3 is a T3 bug" ([permission modes](https://github.com/pingdotgg/t3code/blob/main/docs/user/permission-modes.md), [providers](https://github.com/pingdotgg/t3code/blob/main/docs/internals/03_providers.md)) |
| **Zed** | Its own agent (Zed Agent) plus external agents over ACP, which "own auth, model, tool, and native instruction configuration" ([agent panel](https://zed.dev/docs/ai/agent-panel.html), [quick start](https://zed.dev/docs/ai/quick-start)) | Zed Agent: Anthropic, OpenAI, Google, Ollama, LM Studio, OpenAI-compatible, … | Zed passes its context servers to agents | Tool permissions (allow, deny, confirm) for Zed Agent ([agent settings](https://zed.dev/docs/ai/agent-settings)) |
| **JetBrains** | AI Chat hosts Junie, Claude Agent, Codex and registry agents over ACP ([blog](https://blog.jetbrains.com/ai/2025/12/bring-your-own-ai-agent-to-jetbrains-ides/), [help](https://www.jetbrains.com/help/ai-assistant/2025.3/acp.html)) | agent's own | — | agent's own |
| **VS Code / Copilot** | Its own agent mode; extensions contribute models through the *Language Model Chat Provider API* (1.104) ([language models](https://code.visualstudio.com/docs/copilot/customization/language-models)) | BYOK including local models, no sign-in for Ollama; the built-in Ollama provider is deprecated in favour of an extension ([BYOK](https://code.visualstudio.com/blogs/2026/06/18/byok-vscode)) | Local agents use all configured MCP tools, BYOK models "when the model supports the required capabilities" ([local agents](https://code.visualstudio.com/docs/agents/agent-types/local-agents)) | per-tool confirmation |
| **Cline, Roo Code** | Their own agent loop in a VS Code extension; Cline also ships as an ACP agent (`cline --acp`, registry) | many, including Ollama and LM Studio ([Cline local](https://docs.cline.bot/llms.txt)) | MCP client | per-action approval |
| **Continue** | Its own loop; `config.yaml` with `models` and `mcpServers`; MCP only in agent mode, which needs `capabilities: [tool_use]` on local models ([MCP](https://docs.continue.dev/customize/deep-dives/mcp), [Ollama guide](https://docs.continue.dev/guides/ollama-guide)) | Ollama, llama.cpp, LM Studio, … | yes | per tool |
| **Open WebUI** | A web chat with its own tool loop | Ollama, OpenAI-compatible | native MCP over streamable HTTP, or `mcpo` (MCP → OpenAPI) ([MCP](https://docs.openwebui.com/features/mcp), [mcpo](https://github.com/open-webui/mcpo)) | — |
| **LM Studio** | Local chat app and server | its own runtime (llama.cpp, MLX) | MCP host since 0.3.17, `mcp.json` in Cursor notation ([blog](https://www.lmstudio.ai/blog/mcp)) | confirms each tool call |
| **Jan** | Local chat app | its own runtime and remote APIs | MCP servers in settings; local models need tool calling turned on per model; "not all models … may be good at tool calling" ([docs](https://www.jan.ai/docs/desktop/mcp)) | an *Allow all MCP tool permission* switch |

Three patterns stand out:

- **(A) Host an agent: ACP or a vendor protocol.** Zed, JetBrains and T3 Code do this. The
  agent owns its loop, model choice, login and approvals. The host renders the stream and
  answers requests.
- **(B) Own the loop, plug in models.** VS Code, Cline, Continue, Open WebUI, LM Studio and Jan
  do this. The host owns tools and approvals and calls models through provider SDKs or an
  OpenAI-compatible endpoint.
- **Zed does both**, behind one panel.

**The alternatives compared with ACP:**

| Option | What it buys | What it costs Haywire |
|---|---|---|
| **ACP client** (A) | ~50 agents at once, each with its own login, model choice, local-model support and tool loop; the user's existing subscriptions (Claude, Codex, Copilot) work | the agent's permissions are the agent's (§0); a v1→v2 migration ahead; agent binaries to install (§4) |
| **Direct vendor SDKs** (T3's Claude and Codex path) | full fidelity per vendor | one adapter per vendor, each with its own churn; T3 needs a provider package per vendor ([providers](https://github.com/pingdotgg/t3code/blob/main/docs/internals/03_providers.md)) |
| **Own loop on an OpenAI-compatible endpoint** (B) | one wire format reaches Ollama, llama-server, vLLM, LM Studio, LocalAI and most clouds; Haywire owns approvals | Haywire writes and maintains an agent loop, tool-call repair, context management |
| **Own loop through a gateway (LiteLLM)** | 100+ providers behind one call | a large dependency with a history of compromise: credential stealers shipped in 1.82.7/1.82.8 in March 2026 ([BleepingComputer](https://bleepingcomputer.com/news/security/litellm-release-pipeline-hacked-to-distribute-info-stealer-malware), [Trend Micro](https://www.trendmicro.com/en_us/research/26/c/your-ai-stack-just-handed-over-your-root-keys-inside-the-litellm-pypi-breach.html)), and a second reported in 1.107.0 in October (one source only: [Mend](https://www.mend.io/?p=26750)) |
| **MCP sampling** (the studio asks the connected client's model) | no model configuration in Haywire | it reverses the direction: it needs an external client already attached, so no chat in the studio; tools in sampling only since 2025-11-25 ([sampling](https://modelcontextprotocol.io/specification/2025-11-25/client/sampling)), and **deprecated by SEP-2577 in the 2026-07-28 revision** ([SEP-2577](https://modelcontextprotocol.io/seps/2577-deprecate-roots-sampling-and-logging), [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog.md)). Ruled out. |

A Python agent framework (PydanticAI, which is an MCP client and talks to Ollama through its
OpenAI-compatible API ([MCP client](https://ai.pydantic.dev/mcp/client),
[Ollama](https://pydantic.dev/docs/ai/models/ollama/index.md))) would make the own-loop option
smaller. fast-agent already packages that idea as an ACP agent installable with `uvx` (§1), so
even "own loop" can stay behind ACP.

## 3. Local and open-source providers

All five servers expose an OpenAI-compatible `/v1/chat/completions` with `tools`. None of them
speaks MCP to the agent itself (LocalAI's model-level MCP aside). The MCP client is always the
agent harness ([secondary](https://www.morphllm.com/ollama-mcp)).

| Server | Tool calling | Context | What a loop must handle |
|---|---|---|---|
| **Ollama** | supported, streamed tool calls since May 2025 ([OpenAI compat](https://docs.ollama.com/API/openai-compatibility), [blog](https://registry.ollama.ai/blog/streaming-tool)); clients report streaming + tools glitches on `/v1` and turn streaming off ([OpenClaw](https://docs.openclaw.ai/providers/ollama/advanced)) | **4096 tokens by default per the FAQ**, raised with `OLLAMA_CONTEXT_LENGTH` or `num_ctx` ([FAQ](https://docs.ollama.com/faq), [context length](https://docs.ollama.com/context-length)); secondary sources report a VRAM-tiered default in newer versions | Haywire's tool list and instructions alone exceed 4K: **the context must be raised** or the agent loses its tools silently ([secondary](https://particula.tech/blog/ollama-num-ctx-silent-prompt-truncation)) |
| **llama.cpp `llama-server`** | only with `--jinja`; native handlers for Llama 3.x, Functionary, DeepSeek R1, generic otherwise ([function-calling.md](https://sources.debian.org/src/llama.cpp/8064%2Bdfsg-2/docs/function-calling.md)) | `-c` at start | template overrides for some models |
| **vLLM** | needs `--enable-auto-tool-choice --tool-call-parser <model's>`, else HTTP 400 ([tool calling](https://docs.vllm.ai/en/v0.33.0/features/tool_calling/)) | per model | parser must match the model |
| **LM Studio** | OpenAI-compatible server; itself an MCP host ([blog](https://www.lmstudio.ai/blog/mcp)) | per model load | — |
| **LocalAI** | OpenAI-compatible; MCP per model in YAML, an agent loop capped at 10 iterations by default ([MCP](https://localai.io/features/mcp/)) | per model | — |

**Model quality.** Tool use is reliable only on capable, tool-tuned open models. Qwen leads the
open-weight entries on BFCL v4 (secondary: [d-central](https://d-central.tech/local-llm-agent-capability/);
the leaderboard: [gorilla](https://gorilla.cs.berkeley.edu/leaderboard), which Epoch AI rates
"flawed" ([review](https://epoch.ai/benchmarks/berkeley-function-calling-leaderboard/review))).
Jan says small models (under 7B) handle tools poorly ([docs](https://www.jan.ai/docs/desktop/mcp)).
Bug trackers show the fragility: Cline with Ollama looping on JSON tool calls
([secondary](https://dev.to/jovan_chan_9500711396d4e6/cline-ollama-stuck-in-a-loop-in-2026-the-qwen25-coder-json-tool-call-bug-and-the-90-second-98i)),
Continue showing tool calls as raw text ([#9249](https://github.com/continuedev/continue/issues/9249)),
Roo Code with LM Studio breaking after 3.36.16 ([#10541](https://github.com/RooCodeInc/Roo-Code/issues/10541)),
and OpenCode with small local models failing file writes
([secondary](https://dev.to/jovan_chan_9500711396d4e6/opencode-ollama-in-2026-the-setup-that-works-and-the-file-write-bug-you-need-to-know-about-5bi8)).

**Local agent harnesses that speak ACP and take a local model:**

- **goose:** Ollama is a built-in provider (`GOOSE_PROVIDER=ollama`, `goose configure`)
  ([providers](https://block.github.io/goose/docs/getting-started/providers),
  [Ollama docs](https://docs.ollama.com/integrations/goose)).
- **OpenCode:** an `ollama` provider entry in `opencode.json`, or `ollama launch`
  ([NVIDIA playbook](https://build.nvidia.com/playbooks/cli-coding-agent/opencode)).
- **fast-agent:** `generic.<model>` with `base_url` pointing at Ollama
  ([config, secondary mirror](https://mintlify.com/evalstate/fast-agent/configuration/models),
  [issue](https://github.com/evalstate/fast-agent-docs/issues/2)).
- **Cline:** Ollama and LM Studio.

**What Haywire would add for local models:**

1. **Agent recipes** for a local stack: goose or OpenCode pointed at a local base URL, with the
   context length set.
2. **A context-budget check**: count the bridge's tool schemas and instructions, and warn when a
   model's context cannot hold them.
3. **A smaller tool surface on demand.** A small model drowns in 50 tools. The bridge could
   serve a reduced set; that is a bridge change and is reserved (decision 6).
4. **Later, optionally:** a Haywire-maintained ACP agent of its own (PydanticAI or plain
   OpenAI-compatible calls) as a tested local default.

## 4. Security risks

The studio's own model is the frame. There is one watertight line, no-access against access.
The tiers guard against accidents, not malice, because "an edit principal can author a Python
node" ([ADR 0027](../../docs/adr/0027-studio-authentication.md)). The studio has "no sandbox, no
multi-tenancy" ([security guide §11](../../docs/guides/security.md)). An agent's surface is an
enumerated API: a `view` agent never receives the write tools (ADR 0027). Through the bridge the
agent acts as the `farmhand` principal (or `$FARMHAND_PRINCIPAL`), and the token never passes
through the agent ([ADR 0093](../../docs/adr/0093-the-farmhand-bridge-replaces-the-proxy.md)).

What an `edit` Farmhand principal can already do through MCP (the tools in `barn/*/farmhands/`):

- write component source, which hot-reload then executes in the studio process
  (`haybale-studio_write_component_source`);
- install libraries from a marketplace (`haybale-marketplace_install_library`);
- download models (`haybale-models_fetch`);
- start and stop graphs, and edit any graph.

An ACP agent also has **its own** file, shell and web tools in its `cwd`, outside the studio
altogether (§0).

| # | Risk | Mitigation |
|---|---|---|
| R1 | **Prompt injection through graph or file content.** Node docstrings, graph metadata, component source, a library's `OVERVIEW.md`, a fetched web page or a downloaded library can carry instructions the agent follows. With private data, untrusted content and a way out together ("the lethal trifecta" ([Willison](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/))) it can exfiltrate data. The studio's own tools supply all three legs (source reads, marketplace content, `install_library` / web fetch) | Remove a leg rather than trust a prompt. The **chat agent's principal defaults to `view`**; the user raises it per session. Offer an "offline" agent profile (a local model, the agent's web tools off) for untrusted projects. Show every tool call's name and arguments in the chat, so injected actions are visible. Treat this as unsolved: say so in the library's docs |
| R2 | **Approval is the agent's, not the studio's.** ACP permission requests are optional; OpenCode skipped them for MCP tools and, by default, for writes (§0); "the agent owns remembered decisions" ([tool calls](https://agentclientprotocol.com/protocol/tool-calls.md)) | Never present an ACP approval as a guarantee (T3's rule, §2). The enforced boundary is the **Farmhand principal's tier** (ADR 0027): `list_tools` filters and `call_tool` re-checks. Approval prompts are an added courtesy, shown with the agent's own options, never auto-answered |
| R3 | **Privilege escalation through chat.** A user with the `view` or `operate` tier types into the chat, and the agent acts as `farmhand` with `edit` | The Chat editor `requires=EDIT` by default. The agent's principal must never outrank the user who started the session: spawn it with a principal no higher than the user's tier (`FARMHAND_PRINCIPAL`, an existing mechanism) |
| R4 | **Secrets in settings.** `LibrarySettings` persist to `~/.haywire/settings.toml` *and* `<workspace>/.haywire/settings.toml` ([setting canon](../../docs/components/settings/setting-canon.md)); a workspace file can be committed; there is no secret field kind | Store **no** API keys in Haywire. Agents keep their own logins (ACP `authenticate`, the agent's config). Where a key must be given, pass it in the agent's `env` from the process environment, never from a setting. ACP says agents should not log `env` ([session setup](https://agentclientprotocol.com/protocol/session-setup.md)) |
| R5 | **The agent's own tools escape the studio** (shell, file writes in `cwd`) | `cwd` is the project folder, never `$HOME`. Recommend the agent's own sandbox and mode (Codex's sandbox, Claude's permission modes, OpenCode's `permission` config) and expose its mode selector (`session/set_mode`, v2 config options). Do not claim isolation Haywire cannot give |
| R6 | **Network exposure.** The studio can be exposed to a LAN behind auth ([security guide §4](../../docs/guides/security.md)); an agent subprocess runs on the studio's machine with the studio's user, so a remote browser user drives a local shell | The agent runs on the studio host only. A chat started from a non-loopback session needs `admin` (or is refused) until an ADR says otherwise. The bridge stays stdio, and `/mcp` keeps its loopback check and gate unchanged ([security guide §6](../../docs/guides/security.md)) |
| R7 | **Supply chain of agent binaries.** `npx pkg@ver` and `uvx` run code fresh from a registry; LiteLLM shows Python AI packages being backdoored (§2) | Install only **pinned registry versions with sha256** (the registry carries them; T3 verifies them ([ACP providers](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-acp.md))), into a Haywire-owned tools folder, never on the user's `PATH`. Show the version and source before the first run. No auto-update without the user's word. Pin the library's own dependencies (Dependabot, the lockfile) |
| R8 | **Supply chain of models.** A GGUF, or a model's chat template (Jinja), from an unknown uploader | Models come through the user's runtime (Ollama, LM Studio). Haywire downloads none for chat. Recipes name official model sources |
| R9 | **History holds secrets and injected text** | Store sessions under `library_storage_dir`, per user, never in the workspace; a *Delete history* action; tool results stay truncated as the Farmhand canon already requires |
| R10 | **Runaway agent**: loops, cost, an unattended `start_graph` during a show | Cancel button (`session/cancel`); a turn limit; the live-show *canvas lock* ([ADR 0051](../../docs/adr/0051-operate-tier-and-the-canvas-lock.md)) applies to the agent's principal like any other |

## 5. Design principles

**It is an ordinary Library.** In the glossary's terms it is meaning 1, a `@library` class, and
meaning 3, a haybale package `haybale-agents`
([glossary](../../docs/reference/glossary.md), [haybale canon](../../docs/haybale/haybale-canon.md)).
It imports only the Author API: the Workbench API for editors and states
([ADR 0084](../../docs/adr/0084-a-library-imports-the-framework-through-the-author-api.md)). It
needs nothing from core: no new core dependency and no core change for the first slices.

**Where the chat lives: an editor, not a panel or a node.** A panel is stateless and
redrawn on every change. A chat holds drafts, a stream and a session, which is an editor's job
([panel canon §1.5](../../docs/components/panels/panel-canon.md)). The ASIDE slot exists for
exactly this, a tool next to the canvas
([aside plan](2026-11-15-aside-slot-questionnaire.md)). Its first user, the Questionnaire, is the
closest existing pattern. A node is the wrong shape for the chat itself. An *Agent node* that
sends a prompt from a graph is a separate, later idea (decision 8).

**Mapping onto Haywire concepts:**

| Concept | Haywire equivalent | Reused pattern |
|---|---|---|
| Chat UI | `@editor(default_slot=SlotName.ASIDE)`, one binding per chat session; `draw_tab` shows a running or waiting badge | Questionnaire editor; `Reveal` |
| Agent processes and sessions | `ChatState(AppState)`: owns the ACP connections, spawned with `asyncio.create_subprocess_exec` (as `library_manager.py` and `publishing/git.py` already do); `on_disable` kills them | `QuestionnaireState` (AppState, storage, broadcast) |
| Streaming into every open tab | session signals published by the state, `@redraw_on` in the editor | signal bus ([editor canon](../../docs/components/editors/editor-canon.md)) |
| History | JSON lines under `library_storage_dir(__name__) / "sessions"`; plus the agent's own `session/load` and `resume` where advertised | `QuestionnaireState` storage |
| Agent definitions (command, args, env names, model) | profiles in a per-user file under `library_storage_dir`, edited in an admin Agents editor (round 2, 2.1: not `LibrarySettings`, which a workspace can override) | Volumes editor (admin) |
| Who the agent acts as | the agent principal its profile names (round 2, 2.2); its tier caps the tools | ADR 0027, `FARMHAND_PRINCIPAL` (ADR 0093) |
| Approval prompts | an inline card in the chat; the user picks one of the agent's options | Questionnaire answers (structured user input) |
| Reaching the studio | the Farmhand bridge as a stdio MCP server in `session/new` | `.mcp.json`'s command, unchanged (§0) |
| Errors | `FarmhandError`-style codes in the state's events | Farmhand canon |

The design principles hold without strain. The framework refuses only what breaks: no special
gate per agent. Use simple, general machinery: one ACP client for every agent, T3's "capabilities,
never provider names". No in-band sentinels: a missing capability is an absent flag, never a
reserved value.

**Points with no existing equivalent** (each needs a decision or an ADR before it is built):

1. **A library owning long-lived child processes.** States hold device handles and connections,
   but nothing yet spawns and supervises a third-party binary for the life of the studio:
   restart, kill on disable, kill on hot-reload, orphan cleanup. A hot-reload of the library
   must not leak agent processes.
2. **The studio connecting to itself through the bridge.** Studio → agent → bridge → the
   studio's `/mcp`. It works (§0), but a loop like this is new. It costs a process per session
   and the bridge's discovery must find *this* studio (it reads `.haywire/studio.json`).
3. **A per-session principal for an agent**, chosen by the user who opens the chat: the roster
   has agent principals, but none is bound to a chat session or capped by its user (R3).
4. **An installer for agent binaries** (registry, sha256, a tools folder). The marketplace
   installs Python libraries, not executables.
5. **Secrets.** No secret field kind exists, and this plan proposes none (R4).
6. **An approval prompt rendered for an outside process.** Questionnaires go agent → user
   through Farmhand; an ACP permission request is the same idea arriving over a different pipe.

## 6. Where it lives

| | Monorepo `barn/haybale-agents` | Org repository `going-haywire/haybale-agents` |
|---|---|---|
| Release | lockstep with core (the Workbench libraries, `/release`) | its own; the [new-org-library](../../docs/collaboration/new-org-library.md) path: PRs, CI against core's `master`, PyPI |
| Dependencies | `agent-client-protocol` (pydantic) joins the monorepo lock; every core user's environment resolves it if the studio pulls the library in | only those who install it |
| Churn | ACP SDK minor releases every 2–4 weeks, v2 coming, agent versions weekly (§1): each bump would ride a core release | released when ACP moves, independent of core |
| CI | core's | `.github`'s `library-ci.yml`, nightly against core's `master`, catching Author API drift |
| Core API stability | can use Internal names (the Workbench libraries keep an allowlist) | must stay on the Author API; the Workbench API is provisional, so nightly CI is the guard |
| Agent tooling | in place | from core beside it, nothing to install ([agent tooling](../../docs/collaboration/agent-tooling.md)) |
| Optional for users | no: shipped with the studio | yes: a marketplace install (ADR 0086's simple path is unaffected) |

**Recommendation: its own repository.** It is optional, it brings a fast-moving dependency and
external binaries, and its security posture should be opted into, not shipped by default. The
Author API is enough for it (§5). The cost is one nightly CI and the new-library setup steps,
which are now one command and one script.

## Recommended architecture

Updated after design round 2 (below); the round's numbers are cited in brackets.

```text
studio process (haybale-agents)                          agent process (any ACP agent)
┌───────────────────────────────────────┐  ACP v1, stdio ┌───────────────────────────┐
│ ChatEditor (ASIDE) ⇄ ChatState        │ ─────────────► │ goose / OpenCode / Claude  │
│   stream, approval cards,  (AppState) │ ◄── updates,   │ (adapter) / Codex / …      │
│   cancel, shared history              │    permission  │ own model: cloud, or       │
│ AgentsEditor (admin) → profiles file  │                │ Ollama / llama-server      │
│   agent profiles · LLM endpoints      │                │ starts in a volume [2.12]  │
│ LLM node ──► LLM endpoint (HTTP)      │                └─────────────┬─────────────┘
└───────────────┬───────────────────────┘                              │ spawns (mcpServers:
                │ /mcp (gate, roster token)                            │  the bridge only)
                ▼                                                      ▼
         FarmhandHost ◄─────────────── HTTP ─────────────── haywire farmhand bridge (stdio)
         tools filtered by the profile's principal [2.2]    FARMHAND_PRINCIPAL from the profile
```

- **One protocol: ACP v1 through `agent-client-protocol`**, with v2 later behind the same state.
  The client advertises no `fs` or `terminal` capabilities (v2 drops them, and agents ignore
  them anyway, §0). The studio hands the agent the Farmhand bridge and nothing else [2.9].
- **Profiles, made by an admin** [2.1]: in the Agents editor, stored in a per-user file under
  `library_storage_dir`. An *agent profile* is the harness command, the names of the
  environment variables it passes, its agent principal [2.2], its starting volume [2.12], and
  whether its own tools are locked or sandboxed [2.11]. An *LLM endpoint* is an
  OpenAI-compatible base URL, a model name and the name of the variable holding the key
  [2.5]. No per-agent code (T3's "strict ACP" rule).
- **Who sees an agent** [2.3, 2.7]: a user whose tier is at least the agent's, read live from
  the roster through a core read; an agent whose own tools are not locked counts as at least
  `edit`. Conversations are shared by everyone who may see the agent [2.4].
- **Local first:** the first recipe is goose or OpenCode on Ollama, with the context length set.
  The cloud agents (Claude, Codex, Gemini) work the same way with the user's own login.
- **Security:** the principal's tier is Haywire's boundary; approval prompts are shown, never
  faked; trust and sandboxing of the machine belong to the harness [2.11]; no keys in settings;
  binaries pinned and hashed.

## Slice plan

Updated after design round 2. **C** is a task in core (`going-haywire/haywire`), **S** a task in
`going-haywire/haybale-agents`.

| Slice | What | Needs | Testable by |
|---|---|---|---|
| **S0** | The org repository: `haywire init haybale-agents --dev --distname haybale-agents --org-files`, then the owner's steps ①–③ of [new-org-library](../../docs/collaboration/new-org-library.md) (repository, settings, PyPI) | the owner | its first CI run |
| **C1** | A read-only `agent_principals()` in the Workbench API (names and tiers, never tokens or hashes), amending ADR 0027 [2.7] | — | core tests; runs beside S0 and S1 |
| **S1** | `ChatState` (AppState) starts the one agent profile in the profiles file (written by hand for now): `FARMHAND_PRINCIPAL` from the profile, the bridge as its only MCP server, the library's own volume as starting folder. The ASIDE `ChatEditor` sends a prompt, streams text and tool calls, cancels; approval requests show as cards. The chat is `requires=ADMIN` until S2 brings the visibility rule. No history, no installer | S0 | unit tests against the SDK's `echo_agent.py` (no network, no model); a live check with `opencode acp` or goose on Ollama |
| S2 | The **Agents editor** (`requires=ADMIN`): agent profiles made and edited, the principal picker, the volume picker, the *own tools locked / sandboxed* flag. The chat shows the agents a user may see [2.3]; a chat from a non-loopback session needs `admin` (R6) | C1 released, S1 | tests with two scripted agents and principals of different tiers |
| S3 | Shared conversations [2.4]: history on disk under `library_storage_dir`, `session/load` or resume where the agent supports it, several chats as tabs, *Delete history* | S2 | tests; a live check |
| S4 | **LLM endpoints** [2.5]: the second kind of profile in the Agents editor, and an LLM node (a prompt in, text out) naming an endpoint by profile name; a missing endpoint is a node error | S2 | tests against a fake OpenAI-compatible server |
| S5 | The ACP backend for the LLM node [2.6]: an agent profile started with no MCP servers and its own tools locked, so a Claude or Codex subscription serves a node | S4 | tests against a scripted agent |
| S6 | Registry install: pinned version, sha256, a tools folder, shown before the first run (R7) | S2 | tests with a fixture registry |
| S7 | Recipes: per-harness lockdown (OpenCode's `permission`, Claude's disallowed tools, goose's extensions, Codex's sandbox) and local models (Ollama, llama-server, the context-budget check) | S2 | tests on the budget arithmetic; each recipe checked once live |
| S8 | ACP v2 when it leaves preview; config options (mode, model) in the chat | the SDK's v2 runtime | tests |
| later | a Haywire-maintained local ACP agent; prompt-injection screening in the Farmhand host (a core change) | — | each its own plan |

S1 is small: one state, one editor, one hand-written profile, tests against a scripted agent.

## Needs a decision

1. **The library's name.**
   a. `haybale-agents`. b. `haybale-chat`. c. `haybale-acp`.
   Recommended **a**: it names what the user gets (agents), not the wire protocol (c), and
   leaves room for an agent node (b is too narrow).
2. **Its home.**
   a. Its own repository `going-haywire/haybale-agents`. b. `barn/haybale-agents` in the
   monorepo.
   Recommended **a**: optional, fast-moving dependency and external binaries, and the Author
   API suffices (§6).
3. **The protocol.**
   a. ACP only (v1 now, v2 later). b. ACP plus Haywire's own loop on an OpenAI-compatible
   endpoint from the start. c. Vendor SDKs (Claude Agent SDK, Codex app-server) like T3.
   Recommended **a**: one protocol reaches ~50 agents, local ones included through goose,
   OpenCode and fast-agent; an own loop can come later as an ACP agent without changing the
   client.
4. **Where the chat lives.**
   a. An editor in the ASIDE slot. b. An EDIT-slot tab. c. A node.
   Recommended **a**: beside the canvas, the Questionnaire's proven place; a node comes later
   for prompts from graphs.
5. **The chat agent's principal.**
   a. A separate agent principal per chat, capped at the starting user's tier, default `view`
   for new profiles. b. The existing `farmhand` principal.
   Recommended **a**: it closes the escalation (R3) with the existing `FARMHAND_PRINCIPAL`
   mechanism; it is a use of the roster, not a change to the security model. Confirm that it
   is not a change you reserve.
6. **Changes to the bridge or core** (reserved for you).
   a. None for S1–S5; revisit a reduced tool set and a per-session principal binding only if
   S2 shows a need. b. Plan a bridge change now (tool filtering per profile).
   Recommended **a**: the spike shows the bridge works unchanged.
7. **New dependency** `agent-client-protocol` (Apache-2.0, pydantic only) in the library, not in
   core.
   a. Yes, pinned. b. Write the JSON-RPC client ourselves.
   Recommended **a**: it is 1.x, maintained by the protocol's own organisation, and small.
8. **An Agent node** (a prompt sent from a graph).
   a. Out of scope now, a later plan. b. In S1.
   Recommended **a**: a chat proves the plumbing first.
9. **File the issue** below in `going-haywire/haywire` now (it moves to the new repository once
   that exists).
   a. Yes. b. Wait for the repository.
   Recommended **a**.

Recommended: 1 a · 2 a · 3 a · 4 a · 5 a · 6 a · 7 a · 8 a · 9 a

## Decisions, round 1 (2026-11-28)

1 a `haybale-agents` · 2 a its own org repository · 3 a ACP only · 4 a an ASIDE editor ·
6 a no bridge or core change for S1–S5 · 7 a `agent-client-protocol`, pinned · 9 a issue filed:
[#292](https://github.com/going-haywire/haywire/issues/292). Questions 5 (the principal) and 8 (nodes)
moved to round 2.

## Design round 2: setting agents up, principals, nodes

**Decided (2026-11-28):**

| # | Decision |
|---|---|
| 2.1 | Agents are app-level **profiles**, made and managed in an **Agents editor** with `requires=ADMIN` (precedent: the Volumes editor). They are stored in a per-user file under `library_storage_dir`, never in `LibrarySettings`, which a workspace's `settings.toml` can override: a cloned project must not be able to set a command line the studio runs. |
| 2.2 | **One static agent principal per agent profile**, a roster entry (`haywire user add <name> --agent --tier <t>`). The library sets `FARMHAND_PRINCIPAL` in the environment of the agent process it starts, and the bridge sends that principal's token: the existing mechanism, unchanged. `farmhand` stays the terminal harnesses' principal. |
| 2.3 | **Visibility:** an agent appears to a user when its tier is equal to or below the user's tier, the shape of `requires=` (a denied surface vanishes, ADR 0027). A profile whose agent keeps its own shell or file tools counts as at least `edit`: a shell holds the machine authority a Python node does. |
| 2.4 | **Conversations are shared** by everyone who may see the agent, as graphs and the Questionnaire are. |
| 2.5 | **Nodes use LLM endpoints** (the term, chosen because the glossary's "model" belongs to haybale-models): an OpenAI-compatible base URL, a model name and the name of the environment variable holding the key; a second kind of profile in the Agents editor. No tools, no MCP, no studio. A graph names an endpoint by profile name, resolved per machine; a missing one is a node error, never a fallback. The tier rule cannot protect nodes (a node runs whoever watches, ADR 0027), which is acceptable only because an endpoint cannot touch the studio. |
| 2.6 | **Subscriptions (Claude, Codex) from nodes are a requirement**, met later by a second backend: an ACP agent profile started with no MCP servers and its own tools off. Endpoints come first; the node-facing interface stays open for that backend. |
| 2.7 | **Core gains a read-only roster read** for agent principals, `agent_principals()` or similar, in the Workbench API: names and tiers, never tokens or hashes. Called in-process by the Agents editor (its principal picker), by the chat at every redraw (the tier comparison of 2.3, so a demotion takes effect at the next redraw) and before an agent starts (an unknown principal fails in the studio). It amends ADR 0027 and is its own core task before the slice that brings visibility (S2). The alternative, the tier typed into the profile, would drift when the principal is demoted. |
| 2.8 | **What ACP lets the studio control, whatever the harness:** the MCP servers it hands over (it can only add, never remove the agent's own), its answers to the permission requests the agent chooses to send, the process environment (which credentials exist), the starting folder, and cancel or kill. Not the agent's built-in tools (shell, file edit, web) or the MCP servers in its own config. Spike run 3 (OpenCode with `edit`, `bash`, `webfetch` denied): the write tools were gone, the agent searched its tool index for another way to write, then started a subagent; the turn ended before the subagent did, and no file was written. |
| 2.9 | **The Agents editor offers only what ACP guarantees.** It hands the agent the Farmhand bridge and nothing else: no extra MCP servers and no per-tool switches. More access (web, GitLab, …) is set up by the user in the harness's own config. The profile holds the harness command, its principal, the names of the environment variables it passes, and its starting folder. |
| 2.10 | **Starting folder:** the agent's own empty folder by default, or the project, at the user's responsibility (project files are then something the agent reads, R1). The starting folder does not confine the agent. |
| 2.11 | **Trust and sandboxing belong to the harness.** Haywire does not need to trust the harness for the studio, because the tier caps everything it does there; for the machine it is the same trust the user gives that harness in a terminal. Real isolation is a sandbox the harness provides (Claude Code and Codex have their own), not something haybale-agents builds. The library uses a harness's sandbox where it has one and never passes a flag that weakens it; the profile records, as the admin's declaration, whether the harness runs with its own tools locked or sandboxed, and one that does not counts as at least `edit` (2.3). Full isolation today: the whole studio in a container or VM (security guide §11). If ACP standardises sandboxing, the library adopts it. Haywire wrapping the agent in a sandbox of its own is out of scope, and with it the question of the bridge reading the roster from inside one. |
| 2.12 | **The starting folder is a volume** (ADR 0065), chosen by the admin in the profile: the library's own per-profile volume `haybale-agents:volume:<profile>` (added with `ensure_volume`, the default), the project volume `haywire-core:volume:project`, or any other volume. The profile stores the volume key, resolved per machine like a graph's; a profile whose volume is missing does not start. Supersedes the two choices of 2.10. |

**Later ideas:**

- **Prompt-injection screening** in the Farmhand host, the one place that sees every tool result
  the agent reads from Haywire, with a local classifier (Llama Prompt Guard 2,
  [protectai/deberta-v3-base-prompt-injection-v2](https://huggingface.co/protectai/deberta-v3-base-prompt-injection-v2),
  [Sentinel](https://arxiv.org/abs/2506.05446),
  [NeuralTrust prompt-guard-oss-small](https://huggingface.co/NeuralTrust/prompt-guard-oss-small)) or
  a hosted one ([Jev](https://developers.cloudflare.com/ai/models/typesafe/jev/), closed, text sent
  to TypeSafe). Probabilistic, so a layer that lowers the risk, never a boundary; a core change.
  It cannot see what the agent reads with its own tools.

## Proposed issue

**Title:** feat: haybale-agents: an agent chat in the studio over ACP, local models first

**Body:**

> An ASIDE-slot chat in the studio that runs any Agent Client Protocol agent (goose, OpenCode,
> Claude through `claude-agent-acp`, Codex through `codex-acp`, Gemini CLI, …) as a subprocess
> and hands it the Farmhand bridge as its MCP server, so the agent drives the running studio
> through the existing Farmhand tools. Local, open-source models are a first-class target,
> through agents that support Ollama, llama-server, vLLM or LM Studio.
>
> Research and plan: `workbench/plans/2026-11-28-haybale-agents-research.md`.
>
> - New library `haybale-agents` in its own org repository; Author API only; dependency
>   `agent-client-protocol` (Apache-2.0).
> - Slice 1: one configured agent, streamed text and tool calls, cancel, approval cards; tested
>   against a scripted ACP agent; a live check on a local model.
> - Security: the agent's principal caps its tools (never above the user's tier); ACP approvals
>   are shown, never presented as a guarantee; no API keys in settings; agent binaries pinned
>   with sha256.
> - Not in scope: changes to core or to the bridge's security model; an Agent node; an agent
>   loop of Haywire's own.
