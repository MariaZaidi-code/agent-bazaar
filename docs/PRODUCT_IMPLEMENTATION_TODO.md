# AgentBazaar — Product Implementation TODO

Implementation backlog (what remains to build), distinct from
`FINAL_PRODUCT_COMPLETION_TODO.md` which tracks verification status.
Statuses: `[ ]` not started · `[~]` in progress · `[x]` implemented+verified ·
`[!]` blocked externally · `[R]` failed verification, rework required.

## Groq agent-creation engine (see GROQ_AGENT_CREATION_IMPLEMENTATION_PLAN.md)

| ID | Item | Status | Evidence / notes |
|---|---|---|---|
| G1 | Config bridge: `GROQ_API_KEY` → `Settings.llm_api_key` when provider=groq; verified model defaults (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`); refresh example config (retired `llama-3.3-70b-versatile`) | [ ] | Groq key + both models verified live 2026-12-13; not yet wired |
| G2 | LLMClient hardening: bounded retries (429/5xx + Retry-After), reasoning-token headroom | [ ] | Current client: single attempt, 45s timeout, cache only |
| G3 | Generation service `app/agents/creator.py` + `POST /api/agents/generate-config` with registry validation | [ ] | Design in GROQ plan §F |
| G4 | Wizard generation UX (describe → generate → review/edit → save draft) | [ ] | Existing wizard is the host surface |
| G5 | Optional Pydantic AI runtime adapter (`app/agents/llm_runtime.py`) behind existing contracts | [ ] | Only if Phase-5 criteria in GROQ plan are approved |
| G6 | Per-agent provider/model pinning (nullable columns, migration-pattern) | [ ] | Optional; platform default works without it |

## Product gaps discovered by verification

| ID | Item | Status | Root cause (evidence) |
|---|---|---|---|
| I1 | Discovery capability chips can rank irrelevant tools first (OpenAQ for document queries) | [R] | Retriever lexical ties exhausted before document tools; stemming fix landed, ranking quality still imperfect (`tokenize` stemmed; `marketplace.py` filters mirrors/no-evidence). Full ranking rework (IDF/sublinear TF tuning) pending |
| I2 | RAG multi-document answers attribute mixed passages to one source label | [R] | Synthesis joins passages across docs under first citation (partially improved: "Sources:" lists names; per-claim attribution needs answer restructuring) |
| I3 | Gibberish research topics return irrelevant real papers without relevance caveat | [R] | Crossref fuzzy matching; synthesis could flag low query-term coverage in titles |
| I4 | Evaluations score completion/recovery, not answer groundedness/correctness | [~] | Suites report chain success, recovery, substitution, answer_rate (non-empty). Groundedness scorers (claim↔evidence checks) not implemented |
| I5 | Settings has no member invite / user-management UI | [~] | Backend roles enforced server-side; invite/member CRUD UI+routes absent |
| I6 | Per-agent browser certification beyond the five specialists | [~] | Lifecycle engine is generic and test-covered; AG6 agents (Research Librarian, News, Markets, Developer, Language, etc.) not each browser-certified this cycle |
| I7 | Live (mid-run) collaboration capture | [~] | Replay + persisted graph verified; live-mode badge observed on dashboard during runs, but a mid-run Live Collaboration screenshot was not captured (coordinator runs complete in seconds) |
| I8 | Workflow templates gallery | [ ] | Studio builds workflows manually; no template presets in UI (saved workflows serve as reusable examples today) |

## External blockers (genuine)

| ID | Blocker | Exact unblock step |
|---|---|---|
| B1 | Credentialed provider live calls | Supply a real provider API key via API Keys; then save→execute→audit→revoke |
| B2 | External A2A registry success path | Provide a reachable A2A Agent Card endpoint (SSRF-safe, public) |
| B3 | NVIDIA live generation→promotion | Configure `AB_NVIDIA_ONTOLOGY_URL` + credentials; run proposal through governance |
| B4 | LLM-backed synthesis/planning quality | Enable Groq per G1 (key already present in environment) |
| B5 | Gateway worker online states | Connect an external gateway worker (SDK) |

## Completed implementations referenced by this TODO

Answer pipeline (synthesis sections, comparison/recommendation, sales
dataset, document summary/no-answer handling, follow-ups), planner fixes
(compare-two-topics, CSV transform+dedupe, GitHub subject extraction,
bounded-scope subgoal dropping, doc-compare trigger), retriever stemming,
schedule lifecycle + workflow binding, DAG blocked-step persistence +
orphan validation, API import→validate→execute→convert journey, dashboard
answer panel + execution Findings, premium UI layer. Detail:
`docs/COMPREHENSIVE_PRODUCT_GAP_REPORT.md` §14–§15 and
`docs/FINAL_PRODUCT_COMPLETION_TODO.md`.
