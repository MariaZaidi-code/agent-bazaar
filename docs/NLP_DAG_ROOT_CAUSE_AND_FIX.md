# NLP Planning + DAG Execution — Root-Cause Report (Phase 1)

Date: 2026-12-13 · Method: code trace + in-process planner probes + live API + browser evidence (QA workspace).

## Execution paths traced

**NLP:** `POST /api/tasks` (`app/main.py:run_task`) → `Client.run/_run`
(`app/agents/client.py`) → `Planner.decompose` (`app/agents/planner.py`,
rule-based triggers, LLM planner disabled) → `GraphRAGRetriever.search`
(`app/knowledge/retrieval.py`, TF-IDF over `tool.search_text` + ontology
synonyms) → candidate ranking/composition → provider execution →
`_synthesize_answer` → `TaskResult` persisted in traces DB.
No-plan path: decompose raises → `_capability_discovery` ranked suggestions.

**DAG:** Studio/API create (`POST /api/workflows/graph`) → nested
`validate_workflow_graph` in `create_app` (`app/main.py`) → sync route
`POST /api/workflows/{id}/runs` or durable runner → `run_workflow_graph`
(`app/workflow_langgraph.py`) → `execute_node` handlers
(`app/workflow_nodes.py`) with `$node.field` reference resolution →
`finish_workflow_run` persistence → run-detail UI.

## Reproduced failures (evidence)

| # | Prompt / scenario | Actual | Expected |
|---|---|---|---|
| R1 | "Compare the results of two research topics: solar energy storage and wind turbine efficiency." | `could not decompose` raise → ranked-capability fallback | Two research sub-goals, both executed |
| R2 | "Transform this CSV by removing duplicate rows." | `could not decompose` raise (transform branch only matches literal "transform data") | Transform with dedupe when data supplied; specific missing-data ask when not |
| R3 | "Find information about a GitHub repository for agent orchestration." | Query slots mangled: `'information   a       agent orchestration'` | Clean subject "agent orchestration" |
| R4 | "Research the latest developments in renewable energy, analyze the important trends, and give me a concise report." | Single papers goal; analysis/report clauses dropped | Research + evidence-bound analysis section |
| R5 | Retriever for document/structured-data discovery query | OpenAQ GetAirQuality ranks #1 (score 1.0, lexical 0.20); document-qa absent from top 25 | Document tools rank on genuine token evidence |
| R6 | "Summarize the uploaded document." via dashboard (no document selection exists in UI) | Answers from seeded public brief, not the user's uploaded PDF | Explicit document selection scoping the answer |
| R7 | Workflow with disconnected orphan agent node | Create 200, validate `{valid: true}` — orphan silently ignored | Validation error naming the disconnected step |
| R8 | No-plan fallback answer | Presents ranked capabilities as the outcome (previously even `completed`) | Honest not-executed framing + specific missing information |

## Root causes

1. **Planner trigger gaps (R1, R2, R4):** intent detection is regex triggers
   per capability; compare-two-topics has no extraction pattern (colon form
   matches neither research pattern), CSV transform trigger requires the
   literal phrase "transform data", and analysis/report clauses after a
   research clause have no synthesis stage.
2. **Query extraction mangling (R3):** the developer branch fallback strips
   keywords globally, leaving fragments in the GitHub query.
3. **Retriever tokenization (R5):** no stemming (`documents` ≠ `document`),
   so the document tool whose text repeats "document" scores ~0 while
   incidental word overlap wins; scores are max-normalized (0.20 → 1.0),
   exaggerating weak matches; backup mirrors are not filtered from
   discovery evidence.
4. **No document scoping on the dashboard path (R6):** the composer cannot
   pass `document_ids`, so provider fallback answers from the newest public
   document instead of the user's upload.
5. **Graph validation incompleteness (R7):** the nested validator checks
   types/config/cycles/dead references but never reachability — disconnected
   nodes pass validation and are silently ignored at execution.
6. **Fallback framing (R8):** `_capability_discovery` returned suggestions
   with `completed` status (fixed to `failed` in the answer-pipeline pass);
   the answer text still lacked the understood-intent/missing-info structure.

## Fixes implemented after this report

- Planner: compare-two-topics → two research sub-goals; CSV transform
  trigger (`transform this csv/data`) with inline-data requirement and
  dedupe flag; GitHub subject extraction (`repository for X`); research
  analysis/report synthesis section from paper evidence (years + terms).
- Retriever: light stemming in `tokenize()` (shared by index + query);
  marketplace discovery filters backup mirrors and evidence-free hits.
- Discovery fallback: explicit not-executed framing with understood intent
  (top capability) and specific missing-information asks.
- Dashboard: document multi-select in the composer passed as
  `document_ids`; provider fallback unchanged for agent/workflow paths.
- DAG validation: orphan/disconnected-node rejection when input/output
  typed nodes are present (single-node graphs unaffected).
- Data transform provider: optional dedupe of parsed rows.

## Regression tests required

Planner compare/transform/GitHub-subject cases; retriever stemming ranking
(document tool in top results for the discovery query); dashboard summarize
with explicit document selection (browser); orphan-graph 422; DAG scenarios
A–E (tool, agent→agent with `$n2.answer`, branching diamond, failure
propagation, persistence) executed in browser with node outputs inspected.
