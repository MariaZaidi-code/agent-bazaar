# AgentBazaar — Complete Viva Preparation Guide

This document explains **everything** about the AgentBazaar project in plain language so
you can answer any viva question. It covers the objective, architecture, every type of
agent, reasoning modes, how agents talk to each other, the framework, MCP, the API, the
LLM, the databases (including embeddings), why an ontology was chosen over letting the
LLM free-run, the security model, the 3D interfaces, testing, and an honest list of
limitations.

No formulas. No jargon left unexplained. No secret values — API keys stay on the
server and never reach the browser (this was verified by scanning the frontend code).

---

## 1. The 60-second summary (memorise this first)

> "AgentBazaar is a working multi-domain AI agent platform. A user signs in, installs
> agents from a marketplace of 158 real tools, uploads documents, asks questions, runs
> single agents or teams of agents that hand work to each other, and builds repeatable
> workflows — all of it audited, traced and visualised in 3D. Every answer is produced
> by real execution against real tools and real files; nothing is mocked. A curated
> **ontology** (a validated map of what each tool can do) decides *which* tool runs with
> *which* inputs, while the **LLM** (Groq `qwen/qwen3.8-27b`) handles language —
> understanding the user and writing the answer. Agents communicate over the
> industry-standard **A2A protocol** through our own message broker, streamed to the
> browser live. The stack is FastAPI + Jinja2 + vanilla JavaScript, workflows run on
> LangGraph, retrieval is TF-IDF over SQLite-stored chunks, and MCP lets external tool
> servers plug in."

---

## 2. Project objective

**Why the project exists**

1. **One platform for many domains** — research, documents, data analysis, APIs,
   code, productivity and finance all work in the same place, with the same
   guarantees (traces, trust scores, audit log).
2. **Real agents, real work** — agents are not chat personas. Each one is a registered
   component with instructions, capabilities, an input/output schema and a version, and
   when it runs it actually calls tools (HTTP APIs, SQL databases, document retrieval).
3. **Trustworthy answers** — every run is traced step by step; every tool call is
   recorded; a trust registry scores how reliable each agent/tool has been; an auditor
   checks claims and drift; a human review gate governs what enters the ontology.
4. **Collaboration** — agents hand tasks to each other (A2A messages), teams coordinate,
   and a coordinator agent decomposes a hard question into specialist sub-tasks and
   synthesises their results.
5. **Automation** — workflows (DAGs) chain agents and tools into repeatable pipelines.
6. **Honesty as a feature** — when something is not available (for example the NVIDIA
   ontology generator), the platform says so with a clear error instead of faking a
   result. This is deliberate: "no mock execution, no hardcoded answers".

**Success criteria used during development**: every journey must be demonstrated in a
browser with a screenshot and a real execution ID, and everything must survive logout,
login and a server restart.

---

## 3. Technology stack and the framework question

| Layer | Choice | Why |
|---|---|---|
| Backend | Python + **FastAPI** + Uvicorn | async, fast, typed (Pydantic), one process |
| Templates | **Jinja2** server-rendered pages | simple, no build step |
| Frontend | **Vanilla JS + CSS** (no React/Next) | tiny bundle, strict CSP, no toolchain |
| 3D | **Three.js** (loaded locally) | WebGL scenes for dashboard & collaboration |
| Workflows | **LangGraph** StateGraph | the single orchestration engine for DAGs |
| Agent messaging | **A2A Python SDK** (`a2a-sdk`) + our own Broker | protocol compliance + workspace features |
| Knowledge layer | **RDF (rdflib) + SHACL (pyshacl)** | ontology storage and shape validation |
| Vector maths | **numpy** | vector index and similarity |
| Database | **SQLite** (several focused files) | zero-ops, file-based, survives restart |
| LLM | **Groq** hosted `qwen/qwen3.8-27b` | fast, cheap, server-side key |
| Tests | **pytest** (backend) + **vitest** (frontend) | |

### "Which agent framework did you use?"

Answer in three honest parts:

1. **Our own agent pipeline** (`app/agents/` — planner, client, synthesis,
   reflection, ranking, auditor bridge). We did **not** build on LangChain or CrewAI:
   we needed full control over tracing, trust scoring, ontology-driven tool selection
   and honest fallback behaviour, and we wanted to be able to explain every line.
2. **LangGraph** (`app/workflow_langgraph.py`) is used as **the one orchestration
   engine** for workflow DAGs — typed state, explicit edges, reruns. We deliberately
   did not add a second orchestration engine on top of it.
3. **The official A2A SDK** (`app/a2a/sdk_server.py`, `sdk_client.py`) gives us
   standard agent-to-agent messaging; it is mounted on the same FastAPI app at
   `/a2a/sdk` and delegates to our Broker, so there is one source of truth for
   messages.

### "Why FastAPI + vanilla JS instead of React/Next or microservices?"

- One process, one deploy, no network hops between "services" — easier to run, debug
  and demo (no Docker/WSL required).
- Server-rendered Jinja2 + vanilla JS keeps the bundle small (JS ≈ 227 KB raw /
  ≈ 60 KB gzipped) and lets us enforce a strict Content-Security-Policy
  (`script-src 'self'`) with no inline-script exceptions.
- No build step means what you see in the source is what runs — valuable for a viva.

---

## 4. Architecture overview

```
Browser (Jinja2 pages + vanilla JS + Three.js)
   │  REST /api/*  (session cookie + CSRF header)     │  SSE /api/executions/events
   ▼                                                  ▼
FastAPI application (app/main.py)
   ├── Auth & workspaces      (platform.db: users, sessions, workspaces, agents,
   │                          workflows, teams, audit_log, …)
   ├── Agent pipeline         (app/agents/: planner → retriever → executor →
   │                          verifier/reflection → synthesizer → trust/audit)
   ├── A2A Broker + SDK       (app/a2a/: capability routing, pub-sub, history,
   │                          official SDK at /a2a/sdk + agent card)
   ├── Knowledge layer        (RDF graph data/out/graph.ttl, ontology.ttl,
   │                          Mapper, SHACL validator, vector index)
   ├── Retrieval / RAG        (app/knowledge/retrieval.py: TF-IDF over chunks
   │                          stored in documents.db)
   ├── MCP adapter            (config/mcp_servers*.yaml, app/mcp/adapter.py)
   ├── Workflows              (LangGraph DAGs, workflow_definitions/runs)
   └── Auditor & trust        (src/agent_bazaar_auditor + trust.db + traces.db)
   │
   ▼
External world: public tool APIs (weather, finance, arXiv, news, …), SQL sample
databases, Groq LLM, optional NVIDIA ontology service, optional MCP servers
```

**One request, start to finish:**

1. The page sends `POST /api/tasks` with the question, the chosen reasoning mode and
   any attached documents.
2. The **planner** decomposes it — deterministic rules first, LLM second (hybrid).
3. The **retriever** gathers evidence: document chunks (TF-IDF), SQL rows, live API
   responses, MCP tools, RDF graph facts.
4. The **executor** runs each planned tool call; results are recorded in the trace.
5. The **verifier/reflection** step checks the draft answer against the evidence and
   adds warnings if something is missing.
6. The **synthesizer** writes the final answer (structured sections: findings,
   problems, recommendations, sources, limitations).
7. Trust scoring and the audit log update; the run's events are persisted and pushed
   over SSE, so the 3D dashboard can replay exactly what happened.

---

## 5. Types of agents (the question you will definitely be asked)

There are **seven distinct kinds** of agents in the system:

### 5.1 Capability agents (the execution layer) — 158 tools, 85 capabilities
The "hands" of the platform. Each tool is a registered capability with a typed input
and output (weather forecasts, currency conversion, geocoding, SQL queries, document
answers, arXiv search, news, stocks, translation, …). The ontology (`app/data/ontology.json`)
lists **85 capabilities**; the marketplace exposes **158 tool installations**. Tools
are selected by capability, ranked by trust and relevance — never invented by the LLM.

### 5.2 Role-based pipeline agents (inside a single run)
- **Planner** — decides the steps (see reasoning modes).
- **Retriever** — collects evidence from documents, databases, APIs, MCP, RDF graph.
- **Executor** — performs the tool calls.
- **Verifier / reflector** — self-checks the answer ("self_reflection" trace stage),
  appends warnings, catches unsupported claims.
- **Synthesizer** — writes the final structured answer.
- **Trust scorer / Auditor** — scores the run and files it in the trust registry.

### 5.3 Registered specialist agents — 33 agents in 19 categories
User-visible agents with name, summary, category, instructions, input/output schema,
version and visibility (public/workspace/private). Current categories include research
(4), productivity (3), knowledge (3), support (2), software-development (2),
orchestration (2), education (2), documents (2), data-analytics (2), api (2), finance,
coding, news, business-intelligence, analytics, communication, integrations,
specialized. Examples: *Financial Analyst*, *Data Analyst*, *Research Agent*,
*Citation Assistant*, *Customer Support Agent*, *Ticket Classification Agent*,
*Workflow Coordinator*.

### 5.4 Custom agents (created by the user through the UI/API)
17 of the 33 agents belong to the demo account. A custom agent is defined by its
instructions and schemas, versioned (`agent_versions`), and then installed into the
workspace (**21 installations**). The platform even ships a built-in agent-creation
helper, so a non-programmer can make one.

### 5.5 The coordinator agent (multi-agent collaboration)
Runs in **`a2a` reasoning mode**: it decomposes the question, routes each sub-task to
the best specialist through the Broker, waits for their answers, then synthesises one
report. Evidence from the final acceptance run: coordinator `coord_56b0bb63602647fd`
with **3 handoffs, all completed, 9 persisted messages**.

### 5.6 Workflow agents (DAG nodes)
Agents used as nodes inside **LangGraph workflows**. There are **8 workflow
definitions** (A–G plus a board-review pipeline) and **11 recorded runs**, e.g.
E — Customer Support Triage, F — API Integration Report, G — Custom Agent Release
Notes.

### 5.7 External / registry agents and MCP tools
Agents that live outside the platform can be reached over the A2A protocol using their
**agent card** (a JSON description of who they are and what they do), and external tool
servers can be plugged in via **MCP** (section 9). Honest note: the local A2A SDK
server and MCP adapter are wired in and tested; the *external* registry success path
is not exercised in this environment (no third-party agent to call).

### 5.8 Supporting cast: teams and the auditor
- **Teams** (2: *Northwind Analysis Team*, *Platform Operations Team*) group agents
  with shared goals and a shared workspace view.
- **The auditor** (`src/agent_bazaar_auditor`) is an agent-like service that probes
  tools, evaluates claims, watches for behaviour drift, and can use an LLM judge —
  it is part of the trust story, not part of answer generation.

**Agent behaviour styles** (useful phrasing for the viva): *reactive* (call a tool and
respond), *deliberative* (plan first, then act), *collaborative* (hand work to other
agents), *reflective* (critique your own answer before showing it).

---

## 6. Reasoning types

The API field `reasoning_mode` accepts:

| Mode | What happens | When to use |
|---|---|---|
| **`none`** | No LLM planning. Direct, rule-based tool selection only. | Simple, deterministic questions; offline demos |
| **`llm`** | The LLM planner proposes the plan (skips the rule planner). | Open-ended or unusual requests |
| **`hybrid`** *(default)* | The **deterministic rule planner runs first**; if it cannot map the task, the **LLM planner** tries (`app/agents/planner.py:258`); if neither works, a clear, honest error explains what kinds of questions are supported. Every plan is then validated (duplicate step ids, unknown capabilities) and warnings are attached to the run. | Everyday use — predictable *and* flexible |
| **`a2a`** | Coordinator mode: the plan becomes **handoffs to specialist agents** through the Broker, then synthesis of their answers. | Multi-agent collaboration |

Extra reasoning machinery:

- **Self-reflection** — after drafting the answer the pipeline reviews it against the
  evidence and records a `self_reflection` stage with warnings (for example "answer
  lacks a source").
- **Ranking policy** — candidate tools/agents are ranked by trust score × relevance,
  so a historically reliable tool beats a shaky one when both could work.
- **Honest fallbacks** — if the LLM is disabled (`AB_LLM_PROVIDER=none`, used in the
  test suite) the whole pipeline still works, just without LLM planning or phrasing.

**Why hybrid rather than pure LLM?** Deterministic planning is instant, testable and
free; the LLM only spends tokens where rules genuinely fall short. That is also why
the tests can run with the provider switched off and still pass.

---

## 7. How the agents communicate

Three layers, one source of truth:

1. **Internal Broker** (`app/a2a/broker.py`)
   - `register_agent` / `agents` / `health` — who is available.
   - `route(task)` — picks the target agent **by capability** (not by hard-coded name).
   - `publish` / `subscribe` — publish/subscribe so any part of the system can react
     to messages.
   - `history(task_id)` — **every message is persisted**, which is what makes replay
     and auditing possible.

2. **Official A2A protocol** (`app/a2a/sdk_server.py`, `sdk_client.py`)
   - Mounted at `/a2a/sdk` (JSON-RPC) with the standard **agent card** at
     `/a2a/sdk/.well-known/agent-card.json`.
   - Implements tasks, messages, streaming events and task storage on top of the same
     Broker (adapter pattern) — so protocol clients and our own UI see identical data.

3. **To the browser: REST + Server-Sent Events**
   - `GET /api/executions/events` streams workspace-scoped events: it first **replays**
     persisted events (so a refreshing page sees history), then pushes live events, with
     a keep-alive ping every 15 seconds.
   - The 3D dashboard visualises **only persisted A2A/execution events** — if nothing
     happened, it honestly shows an idle stage rather than decorative fake motion.

Message anatomy: each A2A message carries a task id, a correlation id (linking a
handoff to the originating question), the sender/receiver, the capability, and the
payload — all stored, all visible in the collaboration timeline.

---

## 8. Knowledge retrieval — "which database do you use for embeddings?"

This is a favourite interview question. Give the layered answer:

### 8.1 Document search (RAG) — TF-IDF, chunks in SQLite
- When a document is uploaded it is split into chunks (paragraph-sized pieces) and
  stored in **`documents.db`** (currently **13 documents, 526 chunks**).
- At query time, `app/knowledge/retrieval.py` builds a **TF-IDF index in memory**:
  plain-language version — *common words like "the/and" are ignored; a word that is
  rare across documents but present in one chunk makes that chunk more relevant; the
  query is scored against every chunk and the top matches (8 by default) become the
  evidence.* Light word-stemming ("running" → "run") and stop-word removal happen first.
- The similarity measure is the standard text-similarity calculation (cosine
  similarity) implemented in ~50 lines of Python — **no ML library, no model download,
  no external vector database**.
- A `GraphRAGRetriever` layer sits on top: it links related chunks (shared terms and
  references) so a question can pull in supporting context from neighbouring chunks.

**Why TF-IDF instead of neural embeddings for RAG?** Deterministic (same input, same
result — testable), instant to build, zero dependencies and zero cost, fully explainable
("this chunk matched because of these words"), and it runs offline. For a 13-document
workspace it is honestly the right tool.

### 8.2 The knowledge-layer vector index — for mapping tools into the ontology
- The **Mapper** (`src/agent_bazaar/mapper/`) matches incoming tool/API descriptions
  against the ontology. To find similar existing specs it uses a **vector index**
  (`src/agent_bazaar/vec/`).
- Vectors are produced by a **deterministic hashing embedder**: each text is turned
  into **384 numbers** by hashing its words and 3-letter fragments into fixed buckets
  and weighting them (rare/heavier terms count more). Same text → same numbers, every
  time, with no model to download.
- By default, the vectors are stored as **local files** under
  `data/runtime/knowledge/vectors/` (a manifest plus numpy arrays), searched with
  numpy similarity.
- An **optional Qdrant** vector DB backend exists in `src/agent_bazaar/vec/vectordb.py`
  (local file mode, no server). It is **off by default**. To turn it on, install
  `requirements-vectordb.txt` and set `AB_VECTOR_DB_ENABLED=true`. Vectors then live
  in `data/runtime/knowledge/vector_db/`.
- A `sentence-transformers` backend exists as an option, but the app explicitly forces
  the hashing fallback (`app/integration/runtime.py:69`, `force_fallback=True`) for
  reproducibility and offline running.
- The knowledge layer activates when the published artifacts exist — they do:
  `data/out/graph.ttl` (≈391 KB RDF tool graph) and `data/out/ontology.ttl`.

### 8.3 Auditor embeddings
The auditor has its own embedding helpers for **drift detection** (comparing recent
behaviour against a baseline), again with a sentence-transformers option and a
hashing fallback.

### 8.4 Storage map (the "database" answer, all SQLite / local files)

| File under `data/runtime/` | Holds |
|---|---|
| `platform.db` | users, sessions, workspaces, agents + versions, installations, workflow definitions/runs, teams, audit log, settings |
| `documents.db` | uploaded documents + chunks (RAG source) |
| `traces.db` | step-by-step execution traces (what the timeline shows) |
| `trust.db` | trust registry (scores, evidence, demotion thresholds) |
| `cache.db`, `gateway.db`, `scheduled_runs.db` | tool result cache, gateway state, scheduled runs |
| `sample_sales.db`, `sample_university.db` | realistic sample SQL databases for data-analysis demos |
| `data/out/*.ttl` | RDF ontology + tool graph (knowledge layer) |
| `data/runtime/knowledge/vectors/` | vector index files |

**Default: no external vector DB is running.** The optional Qdrant backend is off by
default, so the demo uses local files. A PostgreSQL provider is not built; SQLite was
the deliberate choice for a single-process app.

---

## 9. MCP — Model Context Protocol

**What it is:** an open standard (from Anthropic, now industry-wide) for plugging
external tool servers into an AI app without writing custom glue for each one.

**How this project uses it:**

- **Configuration** — `config/mcp_servers.example.yaml` shows both transports:
  `stdio` (launch a command, e.g. `npx @modelcontextprotocol/server-filesystem`) and
  `sse` (connect to a URL), each with optional `scopes` (which tools are allowed).
- **Built-in local MCP server** — the platform exposes itself as an MCP server named
  *Local Agent Bazaar* with scopes `tools:read`, `tools:execute`, `resources:read`,
  `prompts:read`, so other MCP clients can browse and run our tools too.
- **Adapter** (`app/mcp/adapter.py`) — converts MCP tool listings into the platform's
  own tool format (`mcp_tool_to_spec`) and **merges them into candidate retrieval**
  (`app/agents/client.py:684-706`), so MCP tools compete for selection exactly like
  built-in tools, with their own relevance and reasons.
- **API** — `GET /api/mcp/servers` lists configured servers; `POST /api/mcp/discover/{server_id}`
  fetches a server's tools on demand; discovery also runs at startup
  (`services.start_mcp()`).
- **Relationship to A2A** — MCP is about *tools* (calling functions), A2A is about
  *agents* (delegating whole tasks). We use both, and we can explain the difference.

---

## 10. The API and the security model

**API style:** plain REST/JSON under `/api/*` (tasks, tools, agents, documents,
workflows, teams, runs, MCP, ontology, health…), documented by its FastAPI signatures.

**Security layers (each is a likely viva question):**

1. **Sessions** — login issues an HTTP-only session cookie stored (hashed) in
   `platform.db`; sessions expire (`expires_at`) and survive restarts.
2. **CSRF** — every state-changing request must carry an `X-CSRF-Token` header whose
   value matches the `csrf_token` cookie (double-submit pattern). Login/register are
   exempt by design. This is why browser automation must read the cookie and echo it.
3. **CSP** — `script-src 'self'` (plus locked-down defaults): no inline scripts, no
   CDN scripts, so injected content cannot execute.
4. **Secrets stay server-side** — the Groq key is read from the environment on the
   server; the frontend was scanned for key-like patterns (`gsk_…`, `sk-…`, `Bearer …`)
   and **contains none**. Templates contain no passwords or tokens.
5. **Input validation** — Pydantic models on every payload (length limits, allowed
   values), and the ontology's SHACL shapes validate tool inputs before execution.
6. **Audit log** — sign-ins, account changes, tool executions and ontology
   promotions are written to `audit_log`.

**Health endpoints:** `GET /readyz` → `{"ready":true,"providers":158,"mode":"live"}`;
`GET /api/health` → status, version, mode, tool count, `llm_enabled`, `llm_provider`,
`llm_model`.

---

## 11. The LLM: which one, where, what for

- **Provider:** Groq (hosted, fast inference).
- **Model:** `qwen/qwen3.8-27b` (confirmed by `/api/health`).
- **Key handling:** `GROQ_API_KEY` lives in the server environment only; it is never
  rendered into HTML or JavaScript (verified by scanning `app/web`).
- **What it is used for:**
  1. **Planning fallback** in `hybrid` mode when the deterministic planner cannot map
     the request (`planner.py:258`).
  2. **Answer synthesis** — turning evidence into clear, structured prose.
  3. **Coordinator reasoning** — decomposing multi-agent tasks and writing the final
     combined report from specialist handoffs.
  4. **Optional auditor LLM-judge** — a second opinion on claim quality.
- **When it is off:** `AB_LLM_PROVIDER=none` (the test-suite default) disables all of
  the above; the platform still answers using deterministic planning and tool results.
  The demo runs in **live** mode with the LLM enabled.
- **What it is NOT allowed to do:** pick tools by itself (the ontology + ranking
  policy does that), invent data (answers must cite evidence), or see the API key.

---

## 12. Why ontology instead of LLM? (expect this question verbatim)

**First, what the ontology is:** a curated, machine-readable map of the platform's
world — the 85 capabilities, their input/output shapes, the tools that provide them,
and how concepts relate. It is stored as RDF (`data/out/ontology.ttl`,
`data/out/graph.ttl`) and every tool input is validated against **SHACL shapes**
(structural rules). It is built through a governed pipeline:

```
Adapter → Normalization → Mapper → SHACL validation → Auditor → Human review → Promotion
```

Nothing enters the ontology without passing validation, the auditor and a human
approval step — and every promotion is audited.

**Why not just let the LLM decide?**

| Problem with LLM-only | What the ontology gives |
|---|---|
| **Hallucination** — an LLM can invent a tool, an argument or a number that does not exist | Only registered capabilities exist; an unknown tool is rejected before execution |
| **Unstable** — the same question can pick different tools on different days | Deterministic selection: same request → same tool → same shape of answer |
| **No validation** — wrong parameter types cause silent failures deep in a call | SHACL shapes check every input *before* the call, with a clear error if malformed |
| **No provenance** — you cannot prove where an answer came from | Every capability traces back to a tool, a version, a reviewer and an audit entry |
| **No governance** — anyone can change behaviour with a prompt edit | Changes go through Adapter→Mapper→SHACL→Auditor→Human review→Promotion |
| **Cost & latency** — reasoning over the whole tool catalogue for every call | The LLM only handles language over a small, pre-validated shortlist |

**The division of labour (say this sentence):** *"The ontology decides **what can be
done and with what inputs**; the LLM decides **how to say it**. The LLM never gets to
invent capabilities — it works inside a fenced, validated garden."*

**Why not ontology *instead of* LLM entirely?** Because understanding a vague human
request ("how did pumps do last quarter?") and writing a clear report are language
tasks — that is exactly what LLMs are good at. The hybrid design takes the strength of
each: LLM for language, ontology for truth.

**Optional upstream:** the NVIDIA Auto Ontology adapter can *generate* ontology
candidates from a source. In this environment it is **not configured**, so the platform
returns an honest `503` ("NVIDIA Auto Ontology is not configured; set
AB_NVIDIA_ONTOLOGY_URL") instead of pretending — the browser journey proves this.

---

## 13. Workflows and multi-agent collaboration

- **Workflow engine:** LangGraph `StateGraph` (`app/workflow_langgraph.py`) — the
  single orchestration engine; nodes are agents/tools, edges are data dependencies.
- **Definitions are immutable** (versioned in `workflow_versions`): changing a
  workflow means creating a new version; to alter a demo workflow we delete and
  recreate it through the API rather than mutating history.
- **8 definitions** (A–G + *Board review: document + database + research*),
  **11 runs** recorded, e.g. `wrun_5d6d2973a21575d9`, `wrun_acf12d7a8b6c9881`,
  `wrun_0fdac15d75396dfc`.
- **Collaboration flow:** coordinator receives a question → decomposes → routes
  handoffs via the Broker by capability → specialists execute (each with its own
  trace) → coordinator synthesises → everything persisted → collaboration page and
  3D stage replay it.
- **Teams** group agents for shared goals; team runs appear in the same audit trail.

---

## 14. Trust, audit and monitoring

- **Trust registry** (`trust.db`): every agent/tool accumulates evidence; scores rise
  with successful, verifiable runs and drop below a demotion threshold with failures —
  the ranking policy feeds these scores into tool/agent selection.
- **Auditor** (`src/agent_bazaar_auditor`): claim checking (is the answer supported by
  the evidence?), **drift detection** (is behaviour changing vs a baseline? — uses
  embeddings), probe suites against tools, and an optional **LLM judge**.
- **Traces** (`traces.db`): every stage of every run — plan, retrieval, tool calls,
  warnings, reflection — is queryable; the UI timeline and 3D replay read from here.
- **Audit log** (`platform.db`): security-relevant events (sign-ins, changes,
  ontology promotions).
- **Monitor page**: live activity, pause/resume, per-execution detail — fed by real
  persisted events only.

---

## 15. The user interface: two deliberately different 3D scenes

The requirement was that the dashboard animation must **not** look like the agent
collaboration scene. Final state (verified with screenshots):

| | Dashboard 3D stage | Collaboration page 3D |
|---|---|---|
| Variant flag | `variant: "dash"` | `variant: "collab"` |
| Environment | dark **indigo night deck**, light pylons, hexagonal pedestal, wireframe cage, briefing arc of agents | **green forest clearing**, trees, grass, round table in a circle |
| Palette | cool indigo/blue-green (measured hue ≈ 40° apart) | warm green |
| Camera | wider, higher home view (`radius 7.2`) | closer circle view |
| Data source | **persisted workspace events only** — honest idle state when quiet | live A2A replay (SSE), timeline |
| Label | "Dashboard collaboration stage" | "Live A2A replay" |

- Both scenes are **Three.js**, mounted on demand, and re-mounted when you navigate
  between pages (verified: back-navigation remounts with the right variant).
- **Accessibility:** under `prefers-reduced-motion` the 3D motion is off, a static
  frame is shown, and the control bar reads **"Motion: reduced"** (verified).
- Beyond 3D: marketplace, library/documents (RAG Q&A), workflows (DAG canvas),
  monitor, auditor, knowledge/ontology governance, settings, command palette.

---

## 16. Verification and quality gates (numbers to quote confidently)

| Gate | Result |
|---|---|
| Backend test suite (`pytest tests/ --ignore=tests/test_visual.py`) | green (full run) |
| Frontend unit tests (vitest) | **155 / 155** |
| Visual regression gate (`tests/test_visual.py`, 12 viewports × light/dark) | **PASS** (exit 0) |
| Bundle budget (`scripts/check_bundle_budget.py`, immutable) | CSS 210,635 B → 36,755 B gz; JS 232,504 B → 60,600 B gz — within budget |
| Multi-domain enrichment suite | **87 / 87** |
| §18 browser journeys (research, document, api, data, code, productivity, custom, multi-agent, 3 workflows, ontology honesty, persistence) | **11 / 11 PASS** with screenshots `70–82` |
| Dashboard 3D acceptance (replay, timeline, tech toggle, live task) | PASS, screenshots `50–54` |
| Dash vs collab variant check | PASS, screenshots `60–62` (hue delta ≈ 40°, zero console/API errors) |
| Reduced-motion check | PASS, screenshot `83` |
| Frontend secret scan | clean (no key material in `app/web`) |
| Persistence | logout/login and **server restart** both keep all data |

Everything above was run against the live server on port **8011** (default port in
docs is 3000).

---

## 17. Running the demo

```bash
cd agent-bazaar-freebuff
$env:AB_PORT = "8011"          # optional; default 3000
python run.py                  # live mode: real APIs, real SQL, real retrieval
# health check: GET http://127.0.0.1:8011/readyz
```

**Demo account (the enriched one):**

| | |
|---|---|
| Email | `maria@agentbazaar.local` |
| Password | `DemoPass12345!` |
| Display name | Maria |
| Workspace | `ws_7cfc7ff72c9b7f4b` — "Maria's workspace" |

Everything visible in that workspace (documents, agents, workflows, A2A history,
traces) was created **through the product's own API and UI** — that is the story the
demo tells.

**Evidence IDs to quote if asked "is this real?":**

- Coordinator run: `coord_56b0bb63602647fd` (3 handoffs completed, 9 messages)
- Workflow runs: `wrun_5d6d2973a21575d9`, `wrun_acf12d7a8b6c9881`, `wrun_0fdac15d75396dfc`
- §18 journey tasks: `task_a175db340f71` (research), `task_17c62a8ba588` (document),
  `task_98e840a4182f` (api), `task_c60d489c386d` (data), `task_cadd7c8ea202` (code),
  `task_1032b549a188` (productivity), `task_576b8bc78dfa` (custom)

---

## 18. Honest limitations (state these proudly — examiners respect honesty)

1. **NVIDIA ontology generation** returns an honest 503 until `AB_NVIDIA_ONTOLOGY_URL`
   (and its key) are configured; the governance store is therefore empty of
   *generated* ontologies (the curated ontology itself is in use).
2. **External A2A registry** — our SDK server/client and broker are wired and tested
   locally; there is no third-party agent in this environment to complete a remote
   success path.
3. **Gateway workers** — the gateway runs with 0/0 workers (feature present, not scaled).
4. **PostgreSQL provider** is not built; storage is SQLite by deliberate choice.
5. **GitHub import / document-upload event triggers** — deferred (the GitHub importer
   exists, but upload-driven automatic triggers are not switched on).
6. **USD cost per run** is not computed/displayed.
7. **3D characters** are procedural (built from primitives), not downloaded GLB models.
8. **Input/output schema authoring** — every agent version carries schemas and they are
   enforced during runs, but there is no dedicated interactive schema-editor API yet.
9. **Credentialed third-party APIs** beyond Groq are not exercised (they would need
   the supervisor's own keys).
10. **Sample data** — the sales database is a realistic sample (240 rows, revenue
    119,425.0, top product Epsilon Pump 39,040, peak month 2026-04), not a live feed.

---

## 19. Rapid-fire viva Q&A

**Q: What is AgentBazaar?**
A: A working multi-domain AI agent platform — marketplace, execution engine,
collaboration, workflows, knowledge/ontology governance, auditing and 3D monitoring —
built as one FastAPI app with real tools and real data.

**Q: What types of agents are there?**
A: Capability/tool agents (158 tools), pipeline-role agents (planner, retriever,
executor, verifier, synthesizer, trust/auditor), 33 registered specialist agents in 19
categories, user-created custom agents, a coordinator for multi-agent runs, workflow
(DAG) nodes, and external A2A/MCP-extensible agents. (Section 5.)

**Q: What reasoning modes do you support?**
A: `none` (rules only), `llm` (LLM plans), `hybrid` (default: rules first, LLM
fallback, validated with warnings), `a2a` (coordinator hands off to specialists), plus
a self-reflection stage after synthesis.

**Q: How do agents communicate?**
A: Via our A2A Broker (capability routing, pub-sub, persisted history), the official
A2A SDK mounted at `/a2a/sdk` with agent cards, and SSE (`/api/executions/events`)
that replays history then streams live events to the browser.

**Q: Which LLM? Where is the key?**
A: Groq `qwen/qwen3.8-27b`; the key is a server-side environment variable, never sent
to the browser (verified by scanning the frontend).

**Q: What database do you use for embeddings?**
A: Two layers — (1) document RAG uses a TF-IDF index in memory over chunks stored in
`documents.db`; (2) the ontology Mapper uses a local file-based vector index
(`data/runtime/knowledge/vectors`) with a deterministic 384-number hashing embedder
(sentence-transformers available but not required). No cloud vector DB.

**Q: Why TF-IDF and not neural embeddings?**
A: Deterministic, instant, explainable, free, offline — right-sized for the corpus;
neural embeddings would add model downloads and non-reproducibility for little gain.

**Q: What is MCP and how do you use it?**
A: A standard protocol for plugging external tool servers in. We support stdio and SSE
transports from YAML config, expose our own local MCP server (4 scopes), and merge
discovered MCP tools into normal tool selection via an adapter.

**Q: What is your API design?**
A: REST/JSON under `/api/*`, session cookies, CSRF token header for mutations,
strict CSP, Pydantic validation, health endpoints (`/readyz`, `/api/health`).

**Q: Why ontology instead of LLM?**
A: The LLM can hallucinate tools and inputs and cannot prove where an answer came
from; the ontology gives a validated, versioned, auditable map with SHACL input checks
and human-approved promotion. LLM handles language, ontology handles truth. (Section 12.)

**Q: What is SHACL?**
A: A standard way to write "shapes" — rules describing the exact structure an input
must have (required fields, types, allowed values). Every tool call is checked against
its shape before execution.

**Q: What framework did you use?**
A: Our own pipeline on FastAPI for agent execution (full control over tracing, trust
and ontology integration), LangGraph as the single workflow orchestration engine, and
the official A2A SDK for agent-to-agent protocol. No LangChain/CrewAI, no React, no
microservices.

**Q: How do you prevent hallucinated answers?**
A: Answers must be built from retrieved evidence; the reflection stage checks claims
against that evidence and adds warnings; the synthesizer includes a "limitations"
section; the auditor re-checks claims; tool selection is ontology-bound so the model
cannot invent capabilities.

**Q: How is everything persisted?**
A: SQLite files under `data/runtime/` — platform, documents, traces, trust, cache,
gateway, schedules — all verified to survive logout/login and server restart.

**Q: What is the trust score?**
A: Evidence-based reliability per agent/tool stored in `trust.db`; it feeds ranking
(high trust = preferred candidate) and drops agents below a demotion threshold when
they fail repeatedly.

**Q: How do you handle security?**
A: Session cookies, CSRF double-submit tokens, `script-src 'self'` CSP, server-side
secrets, Pydantic + SHACL validation, full audit log.

**Q: Why is the dashboard 3D different from the collaboration 3D?**
A: Deliberate design requirement — the dashboard shows the workspace's persisted
history on an indigo deck stage (variant `dash`), while the collaboration page replays
live A2A traffic in a forest clearing (variant `collab`); different layout, camera,
palette and light, verified by automated checks and screenshots.

**Q: How do you test?**
A: pytest for the backend, vitest for the frontend (155 tests), a visual regression
gate across 12 viewports, a bundle-size budget script, plus end-to-end browser journeys
with screenshots (§18 suite, 11/11).

**Q: What happens when the LLM provider fails or is disabled?**
A: Hybrid planning falls back to deterministic rules; answers still come from real tool
results; the test suite runs with the provider off (`AB_LLM_PROVIDER=none`).

**Q: Is anything mocked?**
A: No mock execution and no hardcoded answers. Sample datasets are clearly labelled
samples; unavailable integrations report honest errors (503/empty) instead of faking.

**Q: How do you add a new tool?**
A: Register it in the tool catalogue with typed input/output; the Mapper proposes the
ontology mapping; it passes SHACL validation and the auditor; a human reviews and
promotes it; then it becomes selectable by every agent.

**Q: Difference between MCP and A2A?**
A: MCP connects apps to *tools* (function calls); A2A connects *agents* to *agents*
(task delegation with cards, tasks and streaming). We use both.

**Q: What is an agent card?**
A: A JSON document (`/.well-known/agent-card.json`) advertising an agent's name,
description and capabilities — the standard way A2A agents discover each other.

**Q: Why SQLite and not PostgreSQL?**
A: Single-process app, zero operational setup, files are trivially backed up and demoed;
a PostgreSQL provider is on the honest-limitations list.

**Q: How does the dashboard animation get its data?**
A: Only from persisted execution/A2A events — it replays what really happened and shows
an honest idle state otherwise; motion is disabled under reduced-motion preferences.

---

## 20. Cheat sheet — numbers to remember

- **158** tools/marketplace entries · **85** ontology capabilities · **33** agents in
  **19** categories · **21** installations · **17** agents owned by the demo account
- **13** documents · **526** chunks · **8** workflow definitions · **11** workflow runs ·
  **2** teams
- **1** local MCP server · **4** MCP scopes · MCP transports: stdio + SSE
- LLM: **Groq `qwen/qwen3.8-27b`**, default mode **hybrid**, key server-side only
- Embeddings: TF-IDF for documents; **384-dimension** hashing vectors for the Mapper;
  vectors stored as files; no cloud vector DB
- Ontology pipeline: **Adapter → Normalization → Mapper → SHACL → Auditor → Human
  review → Promotion**
- A2A: broker + official SDK at **`/a2a/sdk`**, agent card at
  **`/a2a/sdk/.well-known/agent-card.json`**, SSE at **`/api/executions/events`**
- Tests: **155/155** vitest · visual gate **PASS** · **87/87** enrichment ·
  **11/11** §18 journeys
- Bundle: JS **≈60 KB** gzipped, CSS **≈37 KB** gzipped
- Demo: **Maria** / `maria@agentbazaar.local` / `DemoPass12345!` / port **8011**
- Sample sales truth: **240** rows, revenue **119,425.0**, Epsilon Pump **39,040**,
  peak **2026-04**

---

## 21. Where the code lives (for "show me" moments)

| Question | File |
|---|---|
| Planning & reasoning modes | `app/agents/planner.py` |
| Execution pipeline, reflection, MCP merge | `app/agents/client.py` |
| Answer synthesis | `app/agents/synthesis.py` |
| A2A broker (routing, pub-sub, history) | `app/a2a/broker.py` |
| Official A2A SDK server/client | `app/a2a/sdk_server.py`, `sdk_client.py` |
| SSE stream (replay + live) | `app/main.py` (~line 4792, `/api/executions/events`) |
| TF-IDF retrieval | `app/knowledge/retrieval.py` |
| Vector index + embedders | `src/agent_bazaar/vec/index.py`, `embedder.py` |
| Ontology pipeline (Mapper, SHACL, governance) | `src/agent_bazaar/mapper/`, `ontology/` |
| NVIDIA ontology adapter (honest 503) | `app/integration/nvidia_ontology_adapter.py` |
| Workflow DAG engine | `app/workflow_langgraph.py` |
| MCP config & adapter | `config/mcp_servers.example.yaml`, `app/mcp/adapter.py` |
| Auditor (claims, drift, trust, LLM judge) | `src/agent_bazaar_auditor/` |
| Two 3D scenes | `app/web/static/agentbazaar/immersive3d.js` |
| Frontend logic | `app/web/static/agentbazaar/app.js` |
| Visual/bundle gates | `tests/test_visual.py`, `scripts/check_bundle_budget.py` |
| Demo seeding | `qa/seed_demo.py`, `scripts/init_demo.py` |
| Supervisor walkthrough | `docs/SUPERVISOR_DEMO.md` |

---

## 22. Final tips for the viva

1. **Lead with honesty** — if asked about a limitation, name it and explain the
   workaround; examiners reward that over bluffing.
2. **Use the triangle answer** for most design questions: *requirement → choice →
   trade-off* ("we needed reproducible retrieval → TF-IDF → gave up semantic synonyms,
   compensated with stemming and graph-expansion").
3. **Quote evidence IDs** (coordinator run, workflow runs, screenshots) when someone
   asks "is this actually working?".
4. **Never read a secret aloud** — say "the key lives in the server environment; the
   frontend has none" and point at the CSP/security section.
5. **Return to the core message**: *the ontology fences what agents may do, the LLM
   handles language, and everything in between is traced, scored and audited.*
