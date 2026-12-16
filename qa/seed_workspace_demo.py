"""Populate the demo workspace pages that were still empty.

Everything is created through the real HTTP API of a running server, so each
record is a real backend record owned by the demo account:

  Skills           6 published skills, 3 installed in the workspace
  Collections      3 knowledge collections over the uploaded documents
  Schedules        3 recurring schedules bound to saved workflows
  Approvals        1 durable workflow run paused at its approval gate
  Evaluations      runs the benchmark suites once if no reports exist yet

Usage:
    .venv/bin/python qa/seed_workspace_demo.py [--base http://127.0.0.1:3000]

Idempotent: re-running reuses what already exists.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import httpx

DEMO_EMAIL = "supervisor@agentbazaar.local"
DEMO_PASSWORD = "DemoPass12345!"
APPROVAL_WORKFLOW = "Executive sign-off: pricing and risk review"
SCENARIO_ID = "demo_scn_08_approval_gate"

SKILLS = [
    {
        "name": "Grounded document answer",
        "category": "documents",
        "summary": "Answer strictly from retrieved document chunks and cite every figure.",
        "tags": ["documents", "citations", "grounded"],
        "capabilities": ["AnswerFromDocument"],
        "instructions": (
            "Use only the retrieved document chunks as evidence. Quote the exact sentence or "
            "figure that supports each claim. If the chunks do not contain the answer, say so "
            "plainly and list what is missing. Never add numbers that are not in the evidence."
        ),
    },
    {
        "name": "SQL analysis with citations",
        "category": "data-analytics",
        "summary": "Turn a business question into a read-only SQL query and explain the result in plain words.",
        "tags": ["sql", "analytics", "evidence"],
        "capabilities": ["QueryStructuredData"],
        "instructions": (
            "Write one read-only SELECT statement for the sample sales database. Show the SQL you "
            "ran, then state the answer in plain language with the key numbers. Do not show raw "
            "table dumps. If a question mentions a quarter, filter to that quarter."
        ),
    },
    {
        "name": "Research brief writer",
        "category": "research",
        "summary": "Summarise external research into a short brief with sources and open questions.",
        "tags": ["research", "brief", "sources"],
        "capabilities": ["SearchResearchPapers"],
        "instructions": (
            "Find relevant papers, then write a brief with three parts: key findings, evidence "
            "quality, and open questions. Name the papers you cite. Mark any claim that is not "
            "supported by a retrieved paper as unverified."
        ),
    },
    {
        "name": "Risk register reviewer",
        "category": "business",
        "summary": "Review a risk register and rank risks by impact, likelihood and owner.",
        "tags": ["risk", "governance", "operations"],
        "capabilities": ["AnswerFromDocument"],
        "instructions": (
            "Extract each risk with its id, owner and mitigation. Rank risks by impact and note "
            "any risk without an owner or a mitigation. Keep the answer under 250 words."
        ),
    },
    {
        "name": "Executive summary",
        "category": "productivity",
        "summary": "Compress long answers into a five-line executive summary with decisions.",
        "tags": ["summary", "executive", "decisions"],
        "capabilities": [],
        "instructions": (
            "Write at most five lines: the main finding, the supporting number, the main risk, "
            "the recommended decision and the owner. Do not introduce facts that are not in the "
            "input."
        ),
    },
    {
        "name": "Data quality check",
        "category": "data-analytics",
        "summary": "Check row counts, nulls and date ranges before trusting a dataset answer.",
        "tags": ["data-quality", "validation"],
        "capabilities": ["QueryStructuredData"],
        "instructions": (
            "Before answering, run simple checks: row counts per table, null counts in key "
            "columns and the minimum and maximum order dates. Report anomalies first, then the "
            "answer to the question."
        ),
    },
]

COLLECTIONS = [
    (
        "Board and finance pack",
        "Quarterly report, operations memo, pricing memo and vendor contracts.",
        ["quarterly_report_q4", "operations_memo_jan2027", "pricing_strategy_memo", "vendor_contract_summary"],
    ),
    (
        "Operations and risk pack",
        "Risk register, incident postmortem, sustainability and data governance.",
        ["supply_chain_risk_register", "security_incident_postmortem", "sustainability_report_excerpt", "data_governance_policy"],
    ),
    (
        "Customer and growth pack",
        "Customer feedback, campaign review, product roadmap and hiring plan.",
        ["customer_feedback_h1_2027", "marketing_campaign_review", "product_roadmap_2027", "hiring_plan_q1_2027"],
    ),
]

SCHEDULES = [
    (
        "weekly_ops_digest",
        "Weekly operations digest: summarise risks and recommendations from the operations memo.",
        "weekly",
        "Document Q&A: operations memo review",
    ),
    (
        "daily_sales_ranking",
        "Daily sales ranking: list the top products by revenue from the sales database.",
        "daily",
        "Sales analysis: revenue by product",
    ),
    (
        "hourly_research_scan",
        "Hourly research scan: find recent papers on AI agents in retail.",
        "hourly",
        "Research brief: retail AI agents",
    ),
]

APPROVAL_TASK = (
    "Using the sales database, list the top products by revenue. Then, according to the pricing "
    "strategy memo, summarise the pricing recommendation for accessories. Question: $input"
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    parser.add_argument("--skip-evals", action="store_true")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    c = httpx.Client(base_url=base, timeout=300.0, follow_redirects=True)
    c.get("/api/auth/me")
    login = c.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    if login.status_code != 200:
        print("login failed", login.status_code, login.text[:200])
        return 1
    c.headers["X-CSRF-Token"] = c.cookies.get("csrf_token") or ""
    print("signed in", c.get("/api/auth/me").json()["user"]["user_id"])

    # --- skills ----------------------------------------------------------
    existing_skills = {s["name"]: s for s in c.get("/api/skills").json().get("skills", [])}
    print("skills before:", len(existing_skills))
    installed_json = c.get("/api/skills/installed").json()
    installed_list = installed_json.get("installed") or installed_json.get("skills") or installed_json.get("installations") or []
    installed_skill_ids = {(i.get("skill") or {}).get("skill_id") or i.get("skill_id") for i in installed_list}
    for skill in SKILLS:
        if skill["name"] in existing_skills:
            sid = existing_skills[skill["name"]]["skill_id"]
        else:
            payload = {**skill, "visibility": "public", "version": "1.0.0"}
            r = c.post("/api/skills", json=payload)
            if r.status_code != 200:
                print("  skill failed", skill["name"], r.status_code, r.text[:200])
                continue
            sid = r.json()["skill"]["skill_id"]
            print("  created skill", sid, skill["name"])
        if sid not in installed_skill_ids and skill["name"] in {"Grounded document answer", "SQL analysis with citations", "Research brief writer"}:
            r = c.post(f"/api/skills/{sid}/install", json={"version": ""})
            print("  install", skill["name"], r.status_code, r.text[:120] if r.status_code != 200 else "")

    # --- knowledge collections ------------------------------------------
    docs = c.get("/api/documents").json().get("documents", [])
    doc_by_key = {}
    for d in docs:
        name = d.get("name") or d.get("title") or ""
        for key, _label, keys in [(k, None, None) for _n, _d, ks in COLLECTIONS for k in ks]:
            if key in name:
                doc_by_key[key] = d["document_id"]
    existing_cols = {col["name"] for col in c.get("/api/knowledge-collections").json().get("collections", [])}
    print("collections before:", len(existing_cols))
    for name, description, keys in COLLECTIONS:
        if name in existing_cols:
            continue
        ids = [doc_by_key[k] for k in keys if k in doc_by_key]
        r = c.post("/api/knowledge-collections", json={"name": name, "description": description, "document_ids": ids})
        if r.status_code == 200:
            print("  created collection", name, len(ids), "documents")
        else:
            print("  collection failed", name, r.status_code, r.text[:200])

    # --- schedules -------------------------------------------------------
    wfs = {w["name"]: w for w in c.get("/api/workflows/graph").json().get("workflows", [])}
    existing_sched = {s.get("task"): s for s in c.get("/api/schedules").json().get("schedules", [])}
    print("schedules before:", len(existing_sched))
    for key, task, cadence, wf_name in SCHEDULES:
        if task in existing_sched:
            continue
        wf = wfs.get(wf_name)
        payload = {"task": task, "cadence": cadence, "workflow_id": wf["workflow_id"] if wf else ""}
        r = c.post("/api/schedules", json=payload)
        if r.status_code == 200:
            print("  created schedule", key, r.json()["schedule"].get("schedule_id"))
        else:
            print("  schedule failed", key, r.status_code, r.text[:200])

    # --- approval-gated workflow + durable run --------------------------
    installs = {i["agent_id"]: i["installation_id"] for i in c.get("/api/installations").json().get("installations", [])}
    data_inst = installs.get("agent_data_analyst")
    doc_inst = installs.get("agent_document_intelligence")
    doc_ids = [doc_by_key[k] for k in ("quarterly_report_q4", "pricing_strategy_memo", "operations_memo_jan2027") if k in doc_by_key]
    if not (data_inst and doc_inst and doc_ids):
        print("approval workflow skipped: missing installations or documents", bool(data_inst), bool(doc_inst), len(doc_ids))
    else:
        wf = wfs.get(APPROVAL_WORKFLOW)
        if wf:
            print("reused approval workflow", wf["workflow_id"])
        else:
            nodes = [
                {"id": "n0", "type": "input", "depends_on": [], "position": {"x": 40, "y": 220}, "config": {}},
                {
                    "id": "n1",
                    "type": "agent",
                    "depends_on": ["n0"],
                    "installation_id": data_inst,
                    "position": {"x": 240, "y": 140},
                    "config": {"task": "Using the sales database, list the top products by revenue. Question: $input"},
                },
                {
                    "id": "n2",
                    "type": "agent",
                    "depends_on": ["n1"],
                    "installation_id": doc_inst,
                    "position": {"x": 460, "y": 140},
                    "config": {
                        "task": "According to the uploaded pricing memo, summarise the pricing recommendation. Question: $input",
                        "document_ids": doc_ids,
                    },
                    "require_approval": True,
                },
                {
                    "id": "a1",
                    "type": "auditor",
                    "depends_on": ["n1", "n2"],
                    "position": {"x": 680, "y": 220},
                    "config": {"require_nonempty": True},
                },
                {"id": "out", "type": "output", "depends_on": ["a1"], "position": {"x": 880, "y": 220}, "config": {}},
            ]
            metadata = {
                "is_demo": True,
                "execution_mode": "live",
                "demo_scenario_id": SCENARIO_ID,
                "source_type": "platform_demo_fixture",
                "summary": "A durable run that pauses before the pricing step and waits for a human decision.",
                "suggested_input": "What are the top products by revenue and what does the pricing memo recommend for accessories?",
            }
            r = c.post("/api/workflows/graph", json={"name": APPROVAL_WORKFLOW, "graph": {"nodes": nodes, "metadata": metadata}})
            if r.status_code != 200:
                print("approval workflow failed", r.status_code, r.text[:400])
            else:
                wf = r.json()["workflow"]
                print("created approval workflow", wf["workflow_id"])
                rr = c.post(
                    f"/api/workflows/{wf['workflow_id']}/runs/durable",
                    json={"input": "What are the top products by revenue and what does the pricing memo recommend for accessories?"},
                )
                if rr.status_code != 200:
                    print("durable run failed", rr.status_code, rr.text[:300])
                else:
                    rid = rr.json()["run"]["workflow_run_id"]
                    for _ in range(30):
                        time.sleep(0.5)
                        st = c.get(f"/api/workflow-runs/{rid}").json()
                        run = st.get("run") or st
                        if run.get("status") in {"awaiting_approval", "completed", "failed"}:
                            print("durable run", rid, run.get("status"))
                            break
                    else:
                        print("durable run", rid, "still running")

    # --- evaluations -----------------------------------------------------
    if not args.skip_evals:
        ev = c.get("/api/evaluations").json()
        reports = ev.get("reports") if isinstance(ev, dict) else None
        if reports:
            print("evaluations: existing reports", len(reports))
        elif ev.get("run", {}).get("running"):
            print("evaluations: already running")
        else:
            r = c.post("/api/evaluations/run", json={})
            print("evaluations run started", r.status_code, r.text[:120])
            for i in range(36):
                time.sleep(5)
                state = c.get("/api/evaluations").json().get("run") or {}
                if not state.get("running"):
                    print("evaluations finished:", "error" if state.get("error") else "ok", state.get("error") or "")
                    break
                if i == 0:
                    print("  waiting for benchmark suites…")
            reports = c.get("/api/evaluations").json().get("reports") or []
            print("evaluations reports:", len(reports))

    print("workspace demo seeding complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
