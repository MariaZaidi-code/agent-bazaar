# AgentBazaar — FYP demonstration acceptance report

Date: 2026-12-14. Environment: live mode (`AB_OFFLINE_MODE=false`), local FastAPI
app, SQLite, no LLM key configured.

Every number and quote below came from a real run of the application in this
session. Screenshots are in `qa/`.

---

## 1. Multi-agent DAG (verified)

**Workflow:** *Board review: document + database + research* — `wfg_28c4b33224e0464e`
Saved through `POST /api/workflows/graph`; reopened in Workflow Studio and now
shows all 7 nodes (`qa/61-workflow-studio.png`).

Graph (from the stored definition):

```
input (n0/input)
 ├─ Document Intelligence (n1/agent, document-qa, 2 document ids)
 ├─ Data Analyst          (n2/agent, university-sql → sales dataset)
 └─ Research Agent        (n3/agent, arxiv-search)
       ↓ all three
   verify outputs (n4/auditor, require_nonempty)
   merge inputs   (n5/merge, synthesize=true, roles document/database/external)
       ↓
   final output (n6/output, depends n5 + n4)
```

**Run 1** — `wrun_d0d7459da6e53593` → `completed`
Input: *Which five products bring in the most revenue, and how is the monthly trend? Where is our margin and inventory risk? Use the uploaded Q4 report, the sales database and external research to advise the board.*

| Node | Status | Duration | What the record holds |
|---|---|---|---|
| n0 input | completed | 0 ms | the run input |
| n1 Document Intelligence | completed | 135 ms | quoted report sentences, source name |
| n2 Data Analyst | completed | 89 ms | 240 records, 2,485 units, ranked products |
| n3 Research Agent | completed | 69 ms | 3 real arXiv results with URLs |
| n4 verify outputs | completed | 0 ms | "All 3 check(s) passed." |
| n5 merge (synthesis) | completed | 7 ms | 8 sections, 5 sources |
| n6 final output | completed | 0 ms | the synthesised answer |

**Parallelism (measured):** the three specialist steps start at 19:28:19.327,
.424 and .470 — they overlap because node n1 ran for 251 ms. The LangGraph
engine runs independent branches in one superstep; the durable engine
checkpoints every step and runs them in order.

**Reruns with a different question:** `wrun_2efe673f2b203e02` (revenue
concentration + report risks), `wrun_43a4442a5e7e2a9e` (UI **Run again**) and
`wrun_ea770d969eeb8c85` (Workflow Studio → **Start durable run** with a new
question, `qa/67-studio-run.png`). Each run stores every step's `input`,
`output`, `answer`, `status`, `started_at`, `finished_at`, `duration_ms` and
`task_id`.

---

## 2. Final answer synthesis (verified)

`app/agents/synthesis.py` builds the answer from the specialist outputs.
The merge node passes `roles` (document / database / external) and real node
outputs. With an LLM it asks the model to write the eight headings; without
one, the evidence composer fills them from the specialist text. Both paths are
labelled in the limitations section.

Actual output of `wrun_2efe673f2b203e02` (abridged):

1. **Executive summary** — question + one real finding per specialist
2. **Findings from uploaded documents** — "Cut reorder quantities… Currency risk: 34% of purchases are billed in EUR… (Source: quarterly_report_q4.txt.)"
3. **Quantitative findings from database analysis** — top five products with revenue, share, units, average line value, plus the executed SQL
4. **Relevant external research** — 3 arXiv papers with URLs
5. **Identified problems** — "Currency risk: 34% of purchases are billed in EUR…" (source named)
6. **Evidence-supported recommendations** — "Cut reorder quantities on the four slowest-moving products…", "Tighten credit terms…" (quoted from the report, source named)
7. **Sources and citations** — document names, arXiv URLs, executed SQL
8. **Limitations and missing information** — no LLM configured, so the summary is assembled from specialist text

The coordinator endpoint returns the same structure:
`coord_b1cc69da567048b4` → handoffs to research, data and document agents, and
`synthesis.sections` = the 8 titles.

---

## 3. Document source selection (verified)

New logic in `app/agents/client.py`: a selected document is context, not a
command. Relevance comes from the real retrieval already done for the request
(best chunk score, plus shared question words).

| Prompt (document selected) | Capabilities planned | Result |
|---|---|---|
| "Why is working capital tied up in slow-moving stock?" (dashboard, quarterly report selected) | `AnswerFromDocument` | `task_e17f91bb3dfe`, 80 ms: answer quotes stock cover and the reorder recommendation, warnings say "Knowledge source in use: quarterly_report_q4.txt", retrieval scores 0.438 / 0.238 / 0.095 (`qa/66-dashboard-document.png`) |
| "What is the weather in Lahore tomorrow?" | `GeocodeLocation`, `GetWeatherForecast` | no document forced; warning says the document was not used |
| "How does the stock cover target compare with the revenue numbers in the sales database?" | `AnswerFromDocument`, `QueryStructuredData` | both specialists, document evidence kept |
| "What is the inventory risk and the recommendation in the report?" (agent test) | document-qa | cited answer, document named |

Nothing is fabricated: the document provider only quotes sentences that exist in
the indexed text and states when it cannot answer.

---

## 4. Groq / LLM (blocked — not configured)

`/api/health` returns `llm_enabled: false`, `llm_provider: "none"`.
No `GROQ_API_KEY` / `AB_LLM_API_KEY` exists in this environment, so no LLM
request could be made. The application shows this honestly on the Admin page:
"LLM provider — No LLM configured — deterministic answers — disabled"
(`qa/60-settings-provider.png`), and now also shows provider + model when one is
configured.

What is in place and unit-tested (`tests/test_groq_config.py`, 8 tests pass):
`GROQ_API_KEY` bridges into the client when `AB_LLM_PROVIDER=groq`; a live app
auto-enables Groq when the key exists and no provider is set; offline mode never
auto-enables; an explicit `AB_LLM_PROVIDER=none` wins; an explicit
`AB_LLM_API_KEY` wins over the env key. The LLM client has bounded retries,
timeout, and error returns (never a fake answer).

To enable: set `GROQ_API_KEY` as a project secret, restart, then the synthesis,
planner and RAG generation use the model. This was **not** verified end to end.

---

## 5. 3D collaboration (verified in the browser, 1440×900)

Driven only by persisted A2A messages and step records. I sampled
`window.ABScene.debugAll()` while a real coordinator run replayed
(`coord_b1cc69da567048b4`).

| Behaviour | Evidence |
|---|---|
| Full-body characters | 4 characters (coordinator + 3 specialists) with head, eyes, brows, mouth, torso, jointed arms, legs, desks (`qa/58-3d-three-agents.png`) |
| Blinking | `blinking: true` observed in the sampled animation state |
| Eye movement | per-character `eyeY` values differ (−0.002 … +0.003) and change over time |
| Head turning | `headYaw` differs per character (−0.329 … +0.244) and moves toward the speaker |
| Body movement | `bodyLean` and breathing/bob values change every frame; two element screenshots 220 ms apart differ in 2.36 % and 5.73 % of pixels, including the character area |
| Speaking | state `speaking`, `mouthOpen: true`, head pitch oscillation, arm gesture (`armR` −0.26 … −0.88) |
| Listening | state `listening` alongside a speaker, mouth closed, head nod, slight backward lean |
| Hand gestures | arm angles change while speaking and while working at the desk |
| Speech bubbles | real message text with the sending agent's name (`workflow-coordinator`, `research-agent`, `data-analyst-agent`, `document-intelligence-agent`) (`qa/53-3d-coord-1.png`, `qa/54-3d-coord-2.png`) |
| Communication paths | packets travel the real sender→receiver edges (`packets` non-empty during the run) |
| Simultaneous activity | one speaking while another listens/works in the same frame |
| Completion / failure | end state now comes from the last message per agent: `completed` (wave) or `failed` (slump); end state verified `completed` for both participants (`qa/57-3d-completed-state.png`) |

Failure animation (verified with real failure data): a temporary workflow node
pointing at an inaccessible knowledge source failed with
"Selected knowledge source doc_missing_on_purpose is not accessible in this
workspace." The workflow 3D scene put that node's character in the `failed`
state (sampled: `{"f1": "failed", "f0": "prop"}`), showed the error in a red
speech bubble, and the DAG drew the node in red
(`qa/68-failure-3d.png`). The temporary workflow was deleted afterwards.

---

## 6. Demo account (verified, survives restart)

* Email `maria@agentbazaar.local`, password `DemoPass12345!`
* Workspace `ws_7cfc7ff72c9b7f4b` ("Maria's workspace")
* Documents: `quarterly_report_q4.txt` (`doc_95a8ccad7d57`), `operations_memo_jan2027.txt` (`doc_4b4caeba324e`)
* Database: `sample_sales.db` (240 rows, 5 products, 12 months of 2026)
* Installed agents: Document Intelligence, Data Analyst, Research Agent, plus the custom **Margin Risk Analyst** (`agent_9f8c78a8eba67ff2`)
* Saved workflow `wfg_28c4b33224e0464e`, 3 runs
* A2A history: `coord_b1cc69da567048b4`, `coord_9c34d3ee1cc84afb`, `coord_f0ff0908b4f14982`

After a full server restart the login returned 200 and documents, installations,
workflow and run history were all still present.

Supervisor guide: `docs/SUPERVISOR_DEMO.md`.

---

## 7. Browser journey (verified)

| Test | Prompt | Execution ID | Result | Screenshot |
|---|---|---|---|---|
| Research | "Summarise recent research on retrieval augmented generation for enterprise search." | `task_b3030479fcdb` (2,416 ms) | 3 real arXiv results, answer + trace | `qa/40-research.png` |
| Ranked sales | "Analyze my sales database and show the top five products by revenue." | `task_b366fd24d2c2` (45 ms, cached provider) | top five products, trend, executed SQL | `qa/42-sales-execution.png` |
| Document RAG | "What are the main financial risks and what does the report recommend?" | `task_4e035f368354` (70 ms) | 5 chunks (top score 0.857, 197 ms retrieval), cited answer | `qa/43-rag-grounded.png` |
| Custom agent | agent test with knowledge source selected | `task_4d300bbc357c` (87 ms) | cited answer, document used | `qa/44-custom-agent-test.png` |
| Collaboration | 3-specialist coordinator objective | `coord_b1cc69da567048b4` | 3 handoffs, 8-section final answer | `qa/58-3d-three-agents.png` |
| DAG run | see section 1 | `wrun_2efe673f2b203e02` | 7 steps, synthesised answer | `qa/41-workflow-run-detail.png` |
| Rerun | UI "Run again" | `wrun_43a4442a5e7e2a9e` | new run, same workflow | `qa/63-run-again.png` |
| History | — | 32 executions, all completed | — | `qa/64-executions.png` |
| Workflow list | — | 3 runs listed | — | `qa/62-workflow-runs.png` |

API execution (verified in the browser after the UI change): Provider details →
Hacker News Story Search → API playground → "retrieval augmented generation" →
**Run operation**. The response held real stories with URLs and points
(e.g. nvidia.com RAG explainer, eyeonsurveillance.org), execution mode `live`,
source `Hacker News` (`qa/65-api-operation.png`).

---

## 8. Code changes in this phase

| File | Change |
|---|---|
| `app/agents/synthesis.py` | new: eight-section synthesis from real specialist outputs, LLM-first with evidence composer fallback |
| `app/workflow_nodes.py` | `merge` node `synthesize` mode: roles, labels, document names, sources, limitations |
| `app/main.py` | coordinator returns `final_answer` + `synthesis` (sections, sources, limitations) instead of per-specialist sections only |
| `app/agents/client.py` | selected-document relevance from real retrieval, keeps database/API branches, names the document used, never forces document lookup, and never adds a document sub-goal that an agent's allowlist cannot run (this fixed a regression the full suite caught: a weather agent with a configured document) |
| `app/web/static/agentbazaar/immersive3d.js` | speech bubbles show the sending agent; speaking/listening body lean; debug exposes blink/eye/head/mouth/arm state; end state (completed/failed) derived from the last message per agent |
| `app/web/static/agentbazaar/immersive3d.css` | bubble name + text styling |
| `app/web/static/agentbazaar/app.js` | Admin shows the configured provider and model, or states that no LLM is configured |
| `tests/test_data_isolation.py` | the guest-isolation test now sends the stranger cookie as a raw header (httpx merges `cookies=` with the client jar, so the old assertion never tested isolation) |
| `qa/seed_demo.py` | reproducible demo workspace through the public API |
| `qa/pngdiff.py` | dependency-free PNG diff used to measure 3D motion |
| `docs/SUPERVISOR_DEMO.md` | supervisor guide |

### The four reported full-suite failures

* `test_data_isolation::test_guest_tasks_are_isolated_by_browser` — test-harness
  bug, not a product bug: a fresh client with only the stranger cookie gets 404;
  the old call merged the owner's cookie from the client jar.
* `test_groq_config::test_groq_never_auto_enables_offline`,
  `test_explicit_none_provider_wins_over_groq_key` — caused by the `.env` file
  created for this session (`AB_LLM_PROVIDER=none`, and an empty
  `AB_LLM_API_KEY=`). Both lines were removed; the tests pass and the baseline
  behaviour is unchanged.
* `test_groq_config::test_groq_auto_enables_for_live_app_when_key_present` — same
  `.env` cause (the file counted as an explicit provider choice). Passes after
  the fix.

All four tests pass now and no production behaviour was weakened.

### Full suite result (after the last fix)

`python -m pytest -q` reached 100 % with **0 failures and 2 skips** and no
failure summary. An earlier full run found one more regression from the
document-selection change (`test_installation_config_default_documents`: a
weather agent with a configured document failed because the document sub-goal
was added although the agent's allowlist had no document tool). The cause was
fixed in `app/agents/client.py` (the document sub-goal is only added when the
capability is in the agent's allowlist, and branches supported by the allowlist
are never pruned). The affected file and the neighbouring suites were re-run
green before the final full run.

Logs: `/tmp/pytest_final2.log` (final), `/tmp/pytest_final.log` (earlier).

---

## Status summary

**Verified:** multi-agent DAG with parallel branches and persisted step records,
eight-section synthesis, document source selection, 3D collaboration behaviours,
demo account with restart persistence, research, ranked sales, document RAG,
custom agent execution, collaboration, DAG rerun, history, supervisor guide.

**Verified (browser):** API operation execution through the provider playground
with live Hacker News data (`qa/65-api-operation.png`).

**Blocked:** Groq/LLM end-to-end verification (no key in this environment).
