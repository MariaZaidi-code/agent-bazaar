# AgentBazaar — Supervisor demonstration guide

This guide gives a reviewer everything needed to run the finished demonstration.
All content in the demo workspace was created through the product's own API and
UI. Nothing is mocked.

## 1. Start the application

```bash
cd <project folder>
.venv/bin/python run.py            # live mode: real arXiv / SQL / document retrieval
```

The server listens on port 3000 by default. In this chat's environment:

```bash
./qa/restart_app.sh 3000 false      # safe restart, live mode
```

Open the preview URL, or `http://127.0.0.1:3000`.

## 2. Sign in

| | |
|---|---|
| Email | `supervisor@agentbazaar.local` |
| Password | `DemoPass12345!` |
| Workspace | `ws_f7d4fbd99fe74dd6` ("Demo Workspace") |

The account, workspace, documents, agents, workflow and run history are stored in
SQLite under `data/runtime/`, so they survive an application restart.

Recreate or extend the workspace at any time:

```bash
.venv/bin/python qa/seed_demo.py            # idempotent
.venv/bin/python qa/seed_demo.py --reset --run   # rebuild the workflow and run it twice
```

## 3. What the workspace already contains

* **Documents (indexed, chunked, searchable)**
  * `quarterly_report_q4.txt` — fictional AgentBazaar Retail Group Q4 report:
    revenue 4.28M, margin 41.6%, currency / supplier / credit / inventory risks,
    four explicit recommendations.
  * `operations_memo_jan2027.txt` — product mix, supplier lead times, stock policy.
* **Database** — `data/runtime/sample_sales.db`, table `sales`
  (product, month, units, revenue; 240 records, 2026).
* **Installed agents** — Document Intelligence, Data Analyst, Research Agent,
  and the custom **Margin Risk Analyst** (`agent_9f8c78a8eba67ff2`).
* **Saved workflow** — *Board review: document + database + research*
  (`wfg_28c4b33224e0464e`), seven nodes:
  input → three specialists in parallel → validation → synthesis → final output.
* **Run history** — two completed runs (`wrun_2efe673f2b203e02`,
  `wrun_df8d8387b95b6c93`) with full step records and the synthesised answer.
* **A2A history** — coordinator runs with persisted handoff messages
  (for example `coord_b1cc69da567048b4`, three specialists).

## 4. Demonstration sequence (about 10 minutes)

### Step 1 — Single-agent research (30 s)
1. Dashboard composer.
2. Ask: `Summarise recent research on retrieval augmented generation for enterprise search.`
3. Watch: live agent activity, real arXiv results with URLs, and the answer panel.
4. Click **Open execution trace** to show sub-goals, tool calls and the audit record.

### Step 2 — Ranked sales analysis (30 s)
1. Dashboard composer.
2. Ask: `Analyze my sales database and show the top five products by revenue.`
3. Show the ranked list (Epsilon Pump 39,040 … Alpha Widget 13,525), the monthly
   trend and the executed SQL in the execution trace.

### Step 3 — Document-grounded RAG with citations (45 s)
1. **Documents & Knowledge** — show the two uploaded documents and their chunks.
2. **RAG Workspace** — ask `What are the main financial risks and what does the report recommend?`
3. **Run retrieval** (5 scored chunks), then **Generate grounded answer**.
4. Point out the cited sentences and the "Sources:" line.

### Step 4 — Custom agent (30 s)
1. **My Agents** → **Margin Risk Analyst** card → **Test**.
2. Pick a knowledge source (quarterly report) and ask
   `What is the inventory risk and the recommendation in the report?`
3. The answer quotes the report and names the document. No document is forced
   when the question does not match it — try "What is the weather in Lahore?".

### Step 5 — Live multi-agent collaboration in 3D (2 min)
1. **Live Agent Collaboration**.
2. Objective:
   `Compare the revenue numbers in the sales database with the inventory risks in the uploaded document, and add research papers on currency risk.`
3. Select both knowledge sources, **Start collaboration**.
4. Narrate the 3D scene: characters face each other, speak (moving mouths),
   listen, work at desks, and the message packets travel the real handoff edges.
   Bubbles show the sending agent's name and the actual message text.
5. When it finishes, the specialists turn green (completed). A failed handoff
   turns red and slumps.
6. Below the 3D panel, the final answer is one synthesised report with the eight
   sections, and the A2A message list is complete.

### Step 6 — Multi-agent DAG (2 min)
1. **Workflow Studio** → open *Board review: document + database + research*.
2. Show the graph: input → three specialist branches → validation → synthesis → output.
3. **Run** with:
   `How concentrated is our revenue across products, and which financial risks does the report flag?`
4. Open the run: seven step records with input, output, duration and status;
   the three specialists start at the same time (parallel branches).
5. Read the **Final answer**: executive summary, document findings, database
   findings, external research, problems, recommendations, sources, limitations.
6. **Run again** with a different question to show rerun and new history.

### Step 7 — Evidence and history (1 min)
1. **Execution Center** — every run, filterable, with traces.
2. **Workflow runs** — reopening a run restores its steps and answer.
3. **Audit logs**, **Monitoring**, **Trust Center** — real records of the same runs.

### Step 8 — Restart persistence (30 s)
1. Restart the server (`./qa/restart_app.sh 3000 false`).
2. Sign in again: documents, agents, workflow, runs and A2A history are unchanged.

## 5. Honest limitations to state

* No LLM provider is configured in this environment (`/api/health` reports
  `llm_enabled: false`), so the final answer is composed from the specialist
  outputs by the evidence composer, and it says so in its limitations section.
  With a Groq key set as `GROQ_API_KEY` (or `AB_LLM_API_KEY` with
  `AB_LLM_PROVIDER=groq`), the same code path asks the model to write the eight
  sections; nothing else changes.
* External research depends on arXiv availability. Provider responses may be
  served from the response cache; the answer discloses that in its source line.
* The sales database is a fixed sample dataset (fictional retail data), not a
  live warehouse.

## 6. Useful identifiers

| Item | ID |
|---|---|
| Workflow | `wfg_28c4b33224e0464e` |
| Workflow runs | `wrun_2efe673f2b203e02`, `wrun_df8d8387b95b6c93` |
| Coordinator run (3 specialists) | `coord_b1cc69da567048b4` |
| Quarterly report document | `doc_95a8ccad7d57` |
| Operations memo document | `doc_4b4caeba324e` |
| Custom agent | `agent_9f8c78a8eba67ff2` |
| Demo user | `user_83fc3a635cd17081` |
