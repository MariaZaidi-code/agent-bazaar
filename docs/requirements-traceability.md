# Requirements Traceability

The requirement labels below are taken from the proposal's functional and non-functional requirement list. This repository covers the Client, Provider and Interface scope in full, merges the Knowledge Layer/Mapper and the Auditor/Monitoring implementations, and keeps explicit adapter boundaries between them.

## Functional requirements

| Requirement | Coverage | Implementation | Verification |
|---|---|---|---|
| FR1: ingest a provider specification or document and produce ontology-mapped fields | Adapter | `POST /api/listings`, `MapperStub.submit_listing`, `Ontology.validate_tool` | `test_api.py`, `test_ontology_graph.py` |
| FR2: learn from corrections and apply them to later mappings | Partial adapter | Corrections are validated and staged in `MapperStub`; promotion/learning belongs to the Mapper | `test_client_integration.py`, UI correction flow |
| FR3: given a task, return a ranked candidate list with reasons | Complete | `ClientAgent._candidates`, GraphRAG retrieval, ontology filters, claim labels, trust score, reasons | 50-task matching suite, `test_client_integration.py` |
| FR4: label every claim Verified, Supported, Contradicted or Unsupported | Complete | `AuditorBridge.verify`, `src/agent_bazaar_auditor` decision table, `ClaimLabel` schema, candidate claim badges | `test_auditor_bridge.py`, Auditor claim/decision tests, `test_client_integration.py`, API/UI |
| FR5: build multi-step chains valid only if output types and units match the next input | Complete | `ClientAgent._compose`, `_link_checks`, `Ontology.check_link`, input bindings | 15 chain tasks, ontology tests |
| FR6: maintain and update a trust score for each provider | Complete | `TrustRegistry`, Beta score, weighted signals, history, replay, demotion | trust suite, trust tests |
| FR7: re-probe tools and raise drift alerts when mappings change | Complete | `AuditorBridge.monitor_tool`, Auditor rule and embedding drift detectors, drift alerts, breaker trip, tracing | `test_auditor_bridge.py`, `test_drift.py`, demo drift test, monitoring UI |
| FR8: substitute a compatible tool when a tool fails or trust falls | Complete | `ClientAgent._recover`, `ToolKnowledgeGraph.compatible_substitutes`, mirrors | 7-case substitution suite |
| FR9: provide a web interface for the developer flow | Complete | FastAPI + Jinja2 + vanilla JS/CSS | HTTP UI tests, Uvicorn smoke test |
| FR10: stage corrections until checks pass | Adapter | `MapperStub.submit_correction`, `/api/staged` | correction tests |
| FR11: compare probe responses with baseline embeddings | Complete | Auditor `DriftMonitor` combines rule checks with schema embeddings | `tests/test_drift.py`, Auditor evaluation |
| FR12: return violations for bounded repair attempts | Partial adapter | `MapResultMessage.violations` and `RepairRequestMessage`; no automatic repair loop | schema/API tests |
| FR13: trip a circuit breaker on a failing Client-to-Provider link | Complete | `CircuitBreakerRegistry` closed/open/half-open, failure threshold, cooldown, manual trip | breaker tests, monitoring API |
| FR14: show a decision trace in the interface | Complete | `TraceStore`, trace viewer, `/api/tasks/{id}`, `/messages` | trace tests, UI |

## Non-functional requirements

| Requirement | Coverage | Evidence |
|---|---|---|
| NFR1: free resources only, no paid APIs or local model | Complete | Keyless providers, fixtures, optional off-by-default LLM |
| NFR2: cache LLM/API responses | Complete | `Cache`, provider cache keys, LLM cache |
| NFR3: report probe coverage and results honestly | Complete | `docs/evaluation.md` states fixture limitations and negative controls |
| NFR4: every decision explainable from stored evidence | Complete | Trace events, candidate reasons, trust history, breaker transitions |
| NFR5: agents independent, structured messages | Complete | Pydantic message envelope, `MessageBus`, adapter boundaries |

## Deliverable status

| Deliverable | Status |
|---|---|
| Client agent with GraphRAG matching and ontology filtering | Complete |
| Type/unit-checked composition and execution | Complete |
| Provider wrappers for weather, currency, geocoding, countries, holidays, arXiv, news, crypto, TV, books, translation, time, sunrise/sunset, recipes, sports, SQL and documents (25 registered providers) | Complete |
| Trust registry with update history and demotion | Complete |
| Circuit breaker and compatible substitution | Complete |
| Trace viewer and developer interface | Complete |
| Baselines B1 and B2 | Complete |
| Matching dataset (~50 tasks) | 50 tasks / 67 expected links |
| Chain evaluation (~15 tasks) | 15 tasks |
| Substitution, trust and ablation evaluation | Complete |
| Integration adapters for Mapper and Auditor | Complete: knowledge-backed Mapper plus `AuditorBridge` over the real Auditor, with deterministic local fallbacks |

## Intentionally external

- Live provider probes and optional LLM judging. They are opt-in, and the default
  application and Auditor evaluation run against fixtures.
- The real Mapper's promotion of staged corrections into the production graph and learning step.
- Distributed/shared RDF graph hosting.
- Authentication and multi-user deployment; this is a local demonstration application.

## Completion-evidence criteria

Ported from the AgentBazaar integration roadmap; a unit/phase/stage is complete only when its evidence is verified, not when code is merely written. No fake success, no fabricated metrics, no weakened tests, no generic-LLM fallback, no raised bundle budgets.

### Per-change invariants (always required)

- Full test suite green (`python -m pytest -q`, 0 failures); no test removed/weakened; `data/overrides/pricing.yaml` byte-identical to HEAD after runs (guarded backup/hash/restore; `test_override_review` hazard recorded).
- Frontend: `node --check` on every shipped JS file; bundle budgets unchanged (`scripts/check_bundle_budget.py` exit 0; JS raw ≤300,000, gzip ≤65,000, per-file ≤210,000; CSS within budget); `npm test` frontend utilities.
- Lint clean in touched files (`ruff`); no new mandatory network in offline tests; `AB_OFFLINE_MODE` respected.
- Read-only ontology preserved; **NVIDIA Auto Ontology mandatory sole engine**; no KG writes; no admin/secret exposure; read-only provenance (`app/integration/nvidia_provenance_view.py`, secret-scrubbed).
- Honest states: real backend data, explicit empty/loading/error/permission states, no dead buttons, no fake trust/metrics, retired fake-success routes return `410` not success. No fabricated public metrics.
- One focused commit per stage after its gate; stage only that stage's files; nothing pushed unless authorized; preserve user work (Reject ≠ delete); no reset/checkout/clean/stash; no new branch; no `pricing.yaml` change.
- API contract consistency with `docs/API_SPECIFICATION.md`; schema with `docs/DATABASE_SCHEMA.md`; UI with `docs/UI_DESIGN_SYSTEM.md`; docs reconciled.

### Stage gates (AgentBazaar integration sequence)

- **I1 Discovery/registry**: discovery pipeline + verified providers promoted into ProviderRegistry; real registration (no stubs/fake registration); targeted discovery tests green incl. previously-failing registration tests; ruff clean. Committed; unified multi-agent orchestration intact. Sample `agent_weather_guide` remains public sample data; marketplaces separate.
- **I2 Execution/trust**: real execution pipeline; no fake-success/410-correct retirement; `/api/public/outcomes` honest public metrics; `/api/public/workflows`; workspace data isolation + agent lifecycle tests; full suite green except only the I3-bound `test_bundle_budget`; `pricing.yaml` unchanged. (Superseded by I3 green.)
- **I3 Frontend/bundle**: full suite 0 failures; `scripts/check_bundle_budget.py` exit 0; `node --check` exit 0 on all shipped + CI-listed JS; no budget increase; no dead code/fake UI; ontology governance integration preserved. Committed.
- **I4 Ontology governance**: `/ontology-governance` integrated read-only in the shared app shell (`data-view="ontology-governance"`, `app/web/static/views/governance.js`; the former standalone `ontology_governance.html` template is retired); NVIDIA mandatory; `/api/ontology/*` GET-only, `read_only: true`, no KG writes; provenance/evidence/confidence/version shown; suite unchanged at 0 failures. Committed.
- **I5 Docs**: `docs/API_SPECIFICATION.md`, `docs/DATABASE_SCHEMA.md`, `docs/UI_DESIGN_SYSTEM.md` adapted to real routes/schema/nav; naming divergence corrected; completion-evidence criteria ported into this official roadmap/traceability doc; **docs consistency review** (cross-doc + against live route/schema/nav, no contradictions, no fake features); full suite green; committed.
- **Final report**: what was built per stage, what was verified, what is left, honest caveats (known deferred items), evidence pointers. Nothing pushed unless authorized.

### Roadmap phases (unchanged; completion evidence)

Phase 1 unified multi-agent + real registration + stubs/fake-success removal · Phase 2 NVIDIA ontology + Ontology Explorer · Phase 3 synonym + relationship retrieval · Phase 4 differentiated marketplaces · Phase 5 Execution/Trust Center · Phase 6 Analytics/Settings/Admin · Phase 7 security, green CI, full tests, docs, demos. Each phase preserves existing orchestration, includes migration/API/UI/evidence work, and ships no UI-only feature. (The untracked `docs/IMPLEMENTATION_ROADMAP.md`, a separate Phase 0–10 draft, is Rejected at Gate-0 and not integrated.)
