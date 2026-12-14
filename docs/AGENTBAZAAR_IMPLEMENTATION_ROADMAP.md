# AgentBazaar Implementation Roadmap

**Created:** 2026-12-14 · **Source:** user master expansion plan (10 features, "AI Agent
Operating Platform"). Recorded here as the roadmap; implemented incrementally behind
evidence. Statuses: NOT STARTED · IN PROGRESS · BLOCKED · IMPLEMENTED · VERIFIED · DEFERRED.

## Delivered before this plan (Gates 0–7, sealed 2026-12-14)

- Agent registry + lifecycle, Groq live reasoning, tool registry (160 providers),
  ontology-governed capability selection, durable DAG workflows (Journey F),
  A2A handoffs with persisted messages, grounded answer synthesis (Journey J /
  groundedness), documents + RAG, skills marketplace, trust center, scheduling,
  audit. Final gates: pytest 1,210 passed / 1 skipped / 0 failed (115 files,
  1,211 tests), visual 20/20 (`DIFF_LIMIT 0.006` untouched), Vitest 155/155.
  See `FINAL_PRODUCT_VERIFICATION_REPORT.md`.

## MVP — GitHub Agent Importer (Phase 2 headline) · VERIFIED 2026-12-14

Fast demo slice built on the existing runtime (no duplicate registry/runtime):

- `app/github_import.py` — **static inspection only**: GitHub REST metadata → README
  → root tree (≤1.5 MB cap with non-recursive fallback) → dependency manifests
  (structure-aware parsing) → ≤3 candidate entry-point files (production files
  preferred over tests/docs) → framework detection → capability mapping onto the
  **real** tool graph → danger-pattern risk sweep → verdict
  `compatible | partial | unsupported` + conversion proposal for unsupported repos.
  **Repository code is never executed** (`code_executed: false` in every response).
- `POST /api/github-import/inspect`, `POST /api/github-import/approve`
  (`app/main.py`) — auth-gated; approve requires `acknowledged: true`; capabilities
  filtered against the live tool graph (unknown ones reported, never attached);
  registers through the existing `platform.create_agent`; audit entries
  `github_import.inspected` / `github_import.approved`.
- Frontend: **My Agents → Import from GitHub** (`app.js` `showGitHubImport`/
  `ghRender`) — URL → assessment (frameworks, entry points, files inspected,
  deps, env vars, LLM requirements, security findings) → editable contract →
  approve → lands on the new agent's detail page.
- Security: allow-listed hosts only (`github.com`, `api.github.com`,
  `raw.githubusercontent.com`), IP-literal/port/private-range refusal,
  no redirects followed, size + time caps, files-read disclosed in UI.
- **Live proof** (`qa-browser/gate-mvp/`): inspected `langchain-ai/langgraph`
  (46,306★, MIT, LangGraph+LangChain, env `LANGSMITH_API_KEY`/`OPENAI_API_KEY`)
  in-browser; approved → agent `agent_725cc36a9ab4ddc6` (category `imported`,
  caps `github-search`, `ipify-ip`, `worldbank-indicator`); published, installed
  (`inst_7f0684808b20d236`), executed — live GitHub search returned
  `langchain-ai/langgraph (46306 stars)` and `microsoft/autogen (62002 stars)`.
- Tests: `tests/test_github_import.py` — **21 passed** (URL/SSRF refusals,
  scanners, mocked-transport verdicts, endpoint auth/ack/filtering).
  Regression: `test_premium_shell.py` + `test_api.py` green; bundle budget OK.

**Honest limits:** imported agents run on AgentBazaar's runtime with registered
tools — the repository's own code does not run (no Docker/WSL sandbox claimed).
Unsupported (non-Python) repos get a conversion proposal via API Marketplace
import instead of a fake success. Entry-point/framework detection is heuristic
and disclosed as such in the assessment.

## Remaining phases (priority order from the master plan)

| Phase | Scope | Status | Next acceptance test |
|---|---|---|---|
| 0 | Audit + this roadmap | DONE (Gates 0–7 reports) | — |
| 1 | Reliable execution foundation (Groq, contracts, DAG, A2A, synthesis) | VERIFIED (Journeys F/J) | — |
| 2 | GitHub Agent Importer | **VERIFIED (MVP slice above)** | Adapter-deepening deferred: per-framework executors behind isolation, dependency validation, version updates |
| 3 | Reusable skills + integrations (GitHub/PostgreSQL/web research/docs) | **VERIFIED (reuse slice)** — skill→agent bindings recorded; upgrade propagates new instructions/caps to bound agents as **drafts**; `GET /api/skills/{id}/agents` + "Used by N agents" badge; browser+test proof: 1 skill → 2 agents → 2-node DAG run. GitHub search accepts optional server-side `GITHUB_TOKEN`. PostgreSQL provider still NOT built (no driver dependency introduced) | Per-framework skill executors; Postgres read-only provider |
| 4 | Agent teams (coordinator/specialists via A2A) | **VERIFIED** — `teams` table + POST/GET `/api/teams`; Live Collaboration team builder (coordinator + members + responsibilities); coordinator honors `team_id` (dynamic member specs on the existing Broker; persisted messages; audit `team:<id>`). Browser proof: `workflow-coordinator → langgraph-ddc6` | — |
| 5 | Memory + human approval policies | **VERIFIED** — agent-scoped documents (`scope=agent`, auto-unioned into installation runs, Memory tab, deletable); `DELETE /api/tasks/{id}` owner-scoped purge; `GET /api/approvals` queue feeding the fixed Approvals page (approve/reject); sync run path refuses approval-gated graphs (409); node `permissions.restricted_tools` auto-sets `require_approval` | Non-workflow task pauses deferred |
| 6 | Evaluation + versioning | **VERIFIED** — `GET /api/agents/{id}/versions[/compare][/{id}]`, rollback-to-new-draft endpoint + Versions tab (compare/reinstall/rollback); `evaluation_runs` persistence incl. suite-run rows; `POST /api/evaluations/agent` live capability probes per version + history/compare endpoints + Evaluations panel | — |
| 7 | Workflow marketplace + automation triggers | **VERIFIED** — workflow templates (publish/install, Marketplace → Workflows tab, Publish from Workflow runs); schedule history (`last_run_at/status/result/error`); signed inbound webhook trigger `POST /api/webhooks/inbound/{schedule_id}` (HMAC, fires bound workflow, history recorded, shown on Schedules page) | GitHub/doc-upload event triggers deferred |
| 8 | Debugger/observability polish | **VERIFIED** — step-by-step Debugger panels on execution + workflow-run detail (all steps incl. failures, first-failure root cause, tokens); real token accounting (`LLMClient.tokens_total` delta per run, workflow step `tokens`); task replay `POST /api/tasks/{id}/rerun` + rerun/delete buttons | Cost in USD still not computed (no pricing data — tokens only, never invented) |

**Phase 3–8 verification (2026-12-14):** `tests/test_expansions.py` **10 passed**; regression
suites for every touched subsystem green; **full suite: 1,241 passed, 0 failed, exit 0**
(visual excluded; log `qa-browser/phase3-8/pytest-full.log`). Browser journey (11 screenshots + JSON) in
`qa-browser/phase3-8/` (`journey.py`, `phase3-8-evidence.json`): skills badge, team
builder + team run (`langgraph-ddc6`), approvals queue pausing a real durable run,
agent memory upload, versions tab, live agent evaluation (50% recorded honestly),
template publish/install, signed webhook firing a completed workflow run, schedules
history, execution debugger with tokens. 0 page errors.

Blocked (honest states, no fakes): external A2A registry success path,
NVIDIA live proposal→promotion, gateway workers (0/0), credentialed-API live
journeys — each needs its external dependency supplied.

## Immersive 3D collaboration + DAG visualization · VERIFIED 2026-12-14

- `app/web/static/agentbazaar/immersive3d.js` + `immersive3d.css`, Three.js r128
  vendored locally (`vendor/three.min.js`, lazy-loaded; CSP-safe). Original
  procedural articulated characters (head/eyes/blinking/brows/mouth/torso/
  jointed arms/legs/feet, role accessories + colours, desks, shared table,
  forest miniature workspace, soft shadows).
- Animation states map 1:1 from real events: idle (breathing, desynced blink,
  look-around), listening (turns to speaker), speaking (mouth + gestures, real
  speech bubble), thinking, working (at desk), completed, failed. Message
  packets travel only along actual sender→receiver / `depends_on` edges.
- Surfaces: Live Collaboration (3D ↔ Technical graph toggle, play/pause/step/
  replay, live via SSE sync) and Workflow Run detail (recorded-timeline replay,
  parallel branches animate simultaneously, final answer panel stays central).
  Dashboard + Workflow Studio renderers untouched (frozen); reduced-motion
  supported. Acceptance (12 checks, `qa-browser/immersive3d/`): characters
  activate on real runs, correct parties, bubble text provenance-verified
  against persisted payloads, packets only on real edges, parallel working
  observed, final result shown, replay from persisted events, failed node
  shows real error, 0 fabricated messages, 0 page errors.

## Showcase account (for the live demo)

- **Email:** `agentbazaar-showcase@example.test` · **Password:** `Showcase-Demo-2026!`
- Fresh workspace populated with real completed runs: 6 workflows (research
  pipeline, market snapshot, parallel frameworks, document QA/RAG, country+FX,
  approval-gated durable), team run with both handoffs completed, template
  published+installed, signed inbound webhook fired (`completed`), skill→2
  agents upgraded, GitHub import (microsoft/autogen), agent evaluation recorded.
  Evidence: `qa-browser/immersive3d/showcase-account.json`.

## End-to-end hardening round (browser-verified 2026-12-14)

All fixes below were reproduced in a real browser first, fixed at the root
cause, then re-verified end-to-end (`qa-browser/fixes/`: diagnosis.json,
verify-fixes.json, verify-ui.json, e2e-fixes.json + screenshots 01–32).

- **Immersive 3D visibility**: the Collaboration 3D stage sat below the fold
  (y≈888 in a 900px viewport) and historical replays jumped straight to the
  end state. The view bar + stage now render directly under the page heading
  (y≈345), historical replays autoplay through idle→listening→speaking→
  working→completed (reduced-motion still settles instantly), and the default
  execution is chosen as the first run with real A2A traffic (≥3 messages)
  instead of an arbitrary run. Workflow-run detail: 3D panel moved to second
  position (above the fold) and autoplays.
- **Planner coverage**: `stack exchange` added to developer intent; World Bank
  indicator branch (GDP/inflation/unemployment → ISO-3 country mapping) and
  stock-quote branch (company→ticker mapping) added; answer formatters for
  `GetCountryIndicator` and `GetStockQuote` (previously "No step produced an
  answer").
- **Tool liveness**: arXiv paced to ≤1 req/3s (arXiv etiquette; prevents
  self-inflicted 429 breaker trips), Open-Meteo paced to 1s.
- **Trust recovery (real evidence path)**: `POST /api/auditor/verify/{id}
  ?live=true` now records the live probe result into the app TrustRegistry
  (`trust_recorded` in the response), so a demoted provider can genuinely earn
  its score back — verified: arXiv 0.26 → 0.42, `demoted: true → false` across
  real HTTP200 probes.
- **Circuit-breaker deadlocks fixed**:
  1. `CircuitBreakerRegistry.state()` never transitioned open→half-open after
     the cool-down, so ranking excluded the provider forever (the read path is
     where eligibility is decided, and it never called `allow()`). It now
     honours the cool-down and reports half-open, allowing the trial call.
  2. The Client re-tripped every stored drift alert at the start of *every*
     task, resetting the cool-down indefinitely. Quarantine now happens once,
     at detection (`AuditorBridge._store_alerts`, new alerts only), and tasks
     only surface the alerts in their trace.
- **Self-review key** (D-01): `llm_review` always present in checks, with an
  explicit "not run" state; failed reviews recorded. **Messages race** (D-02):
  in-flight coordinator runs no longer 404 the messages endpoint.
- **Workspace members** (D-06): full management API
  (`GET/POST/PATCH/DELETE /api/workspaces/{id}/members`, admin-gated, last-admin
  protected, audited) + a Workspace members panel in Settings → Administration
  with add/role-change/remove in the browser.
- **E2E proof on one session** (fresh instance, showcase login): arXiv search →
  3 real papers with URLs; Berlin weather → real forecast (9.7°C/2.2°C);
  Germany GDP → 5.05T (2025); AAPL → 338.65 USD; Stack Exchange → real scored
  questions; GDP execution detail shows DAG + evidence; 0 page errors.
- Gates re-run after the round: pytest full suite green, Vitest 155/155,
  `node --check` clean, bundle budget OK, visual gate (20 snapshots) PASS.

## Working rules carried forward

No mock data / fake execution in UI · no duplicate registries or runtimes ·
Groq key server-side only · ontology proposals only via
Adapter→Normalization→Mapper→SHACL→Auditor→Human Review→Promotion ·
`check_bundle_budget.py` and `DIFF_LIMIT 0.006` immutable · Dashboard +
Workflow Studio frozen · no commit/push without explicit permission.
