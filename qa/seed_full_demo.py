"""Populate the full AgentBazaar demo workspace with labelled demo data.

Runs through the real HTTP API of a running server, so every record is a real
backend record: uploaded and indexed documents, installed agents, saved
multi-agent workflows and persisted workflow runs (real executions).

Every workflow created here carries explicit scenario metadata in its graph:

    is_demo            true  -> shown with a "Demo" badge
    execution_mode     "live" -> runs on the real backend when you click Run live
    demo_scenario_id   stable scenario identifier
    source_type        where the sample content comes from

Usage:
    .venv/bin/python qa/seed_full_demo.py [--base http://127.0.0.1:3000]
    .venv/bin/python qa/seed_full_demo.py --run   # also execute every scenario

Idempotent: re-running reuses the account, documents, workflows and runs that
match the scenario id (runs are only added with --run).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DEMO_EMAIL = "supervisor@agentbazaar.local"
DEMO_PASSWORD = "DemoPass12345!"

FIXTURES = ROOT / "qa" / "fixtures"
DOC_FILES = [
    "quarterly_report_q4.txt",
    "operations_memo_jan2027.txt",
    "customer_feedback_h1_2027.txt",
    "supply_chain_risk_register.txt",
    "marketing_campaign_review.txt",
    "pricing_strategy_memo.txt",
    "product_roadmap_2027.txt",
    "security_incident_postmortem.txt",
    "vendor_contract_summary.txt",
    "sustainability_report_excerpt.txt",
    "hiring_plan_q1_2027.txt",
    "data_governance_policy.txt",
    "api_integration_notes.txt",
]

AGENT_IDS = {
    "document": "agent_document_intelligence",
    "data": "agent_data_analyst",
    "research": "agent_research_agent",
}

TASK_TEXT = {
    "document": "According to the uploaded document, answer the question with exact quotes and figures. Question: $input",
    "data": (
        "Using the sales database, answer with real SQL and the numbers. "
        "If products are asked for, rank them by revenue. Question: $input"
    ),
    "research": "Find recent research papers about the topic and summarise the key findings. Business context: $input",
}

# (key, name, summary, suggested input, second input, node spec)
# node spec: list of (role, depends_on_ids)
SCENARIOS = [
    {
        "key": "docq_ops",
        "name": "Document Q&A: operations memo review",
        "summary": "Ask the operations memo for its risks and recommendations, verified by the auditor.",
        "input": "What financial risks does the operations memo flag, and which recommendations does it give?",
        "nodes": [("document", ["n0"])],
    },
    {
        "key": "docq_quarter",
        "name": "Quarterly report fact check",
        "summary": "Extract figures from the Q4 report and check the answer is grounded in the document.",
        "input": "Summarise the key revenue, margin and inventory figures in the Q4 report.",
        "nodes": [("document", ["n0"])],
    },
    {
        "key": "sales_rank",
        "name": "Sales analysis: revenue by product",
        "summary": "Query the sample sales database with SQL and rank products by revenue.",
        "input": "Which five products bring in the most revenue?",
        "second_input": "Show monthly revenue and identify the strongest month.",
        "nodes": [("data", ["n0"])],
    },
    {
        "key": "sales_quality",
        "name": "Data quality: sales database check",
        "summary": "Check the sales database for order volume, average value and top categories.",
        "input": "How many orders are in the sales database, and what is the average order value?",
        "nodes": [("data", ["n0"])],
    },
    {
        "key": "research_agents",
        "name": "Research brief: retail AI agents",
        "summary": "Scan external research for recent findings and produce a verified brief.",
        "input": "Find recent research on AI agents in retail and summarise the main findings.",
        "second_input": "What does recent research say about inventory forecasting with machine learning?",
        "nodes": [("research", ["n0"])],
    },
    {
        "key": "research_market",
        "name": "Market scan: external research digest",
        "summary": "Collect external sources on supplier risk and currency exposure.",
        "input": "Find research about supplier concentration risk and currency exposure in retail.",
        "nodes": [("research", ["n0"])],
    },
    {
        "key": "supplier_risk",
        "name": "Supplier risk: document + research check",
        "summary": "Combine the supply chain risk register with external research in one merged answer.",
        "input": "What are the main supply chain risks, and how does external research rate them?",
        "nodes": [("document", ["n0"]), ("research", ["n0"])],
    },
]


def build_nodes(spec, installations, doc_ids, task_key):
    nodes = [{"id": "n0", "type": "input", "depends_on": [], "position": {"x": 40, "y": 220}, "config": {}}]
    agent_ids = []
    for idx, (role, deps) in enumerate(spec, start=1):
        nid = f"n{idx}"
        config = {"task": TASK_TEXT[role]}
        if role == "document":
            config["document_ids"] = doc_ids
        nodes.append(
            {
                "id": nid,
                "type": "agent",
                "depends_on": deps,
                "installation_id": installations[role],
                "position": {"x": 240, "y": 100 + idx * 130},
                "config": config,
            }
        )
        agent_ids.append(nid)
    if len(agent_ids) == 1:
        auditor = {
            "id": "a1",
            "type": "auditor",
            "depends_on": [agent_ids[0]],
            "position": {"x": 480, "y": 200},
            "config": {"require_nonempty": True},
        }
        nodes.append(auditor)
        nodes.append({"id": "out", "type": "output", "depends_on": ["a1"], "position": {"x": 700, "y": 200}, "config": {}})
    else:
        merge = {
            "id": "m1",
            "type": "merge",
            "depends_on": agent_ids,
            "position": {"x": 480, "y": 160},
            "config": {
                "synthesize": True,
                "roles": {nid: ("document" if i == 0 else "external") for i, nid in enumerate(agent_ids)},
                "labels": {nid: f"Agent {i + 1}" for i, nid in enumerate(agent_ids)},
                "document_ids": doc_ids,
            },
        }
        auditor = {
            "id": "a1",
            "type": "auditor",
            "depends_on": agent_ids + ["m1"],
            "position": {"x": 480, "y": 360},
            "config": {"require_nonempty": True},
        }
        nodes.append(merge)
        nodes.append(auditor)
        nodes.append({"id": "out", "type": "output", "depends_on": ["m1", "a1"], "position": {"x": 740, "y": 260}, "config": {}})
    return nodes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    parser.add_argument("--run", action="store_true", help="execute each scenario once (real backend runs)")
    parser.add_argument("--rerun", action="store_true", help="add a new run even when the scenario already has runs")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    client = httpx.Client(base_url=base, timeout=300.0, follow_redirects=True)
    client.get("/api/auth/me")
    registered = client.post(
        "/api/auth/register",
        json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "display_name": "Demo User", "workspace_name": "Demo Workspace"},
    )
    if registered.status_code == 409:
        login = client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
        if login.status_code != 200:
            print("login failed", login.status_code, login.text[:300])
            return 1
    elif registered.status_code != 200:
        print("register failed", registered.status_code, registered.text[:300])
        return 1
    client.headers["X-CSRF-Token"] = client.cookies.get("csrf_token") or ""
    user = client.get("/api/auth/me").json()
    print("user", user["user"]["user_id"], "workspace", user["workspace"]["workspace_id"])

    # --- documents -------------------------------------------------------
    existing_docs = {doc["name"]: doc for doc in client.get("/api/documents").json().get("documents", [])}
    doc_ids: list[str] = []
    for filename in DOC_FILES:
        path = FIXTURES / filename
        if not path.exists():
            print("missing fixture", filename)
            return 1
        if filename in existing_docs:
            doc_ids.append(existing_docs[filename]["document_id"])
            continue
        with path.open("rb") as handle:
            response = client.post(
                "/api/documents",
                files={"file": (filename, handle, "text/plain")},
                data={"title": path.stem.replace("_", " ").title()},
            )
        if response.status_code != 200:
            print("upload failed", filename, response.status_code, response.text[:300])
            return 1
        doc = response.json()["document"]
        doc_ids.append(doc["document_id"])
        print("uploaded", filename, doc["document_id"])
    print("documents:", len(doc_ids))

    # --- agents ----------------------------------------------------------
    installations: dict[str, str] = {}
    installed = {item["agent_id"]: item for item in client.get("/api/installations").json()["installations"]}
    for role, agent_id in AGENT_IDS.items():
        if agent_id in installed and installed[agent_id].get("enabled"):
            installations[role] = installed[agent_id]["installation_id"]
            continue
        response = client.post(f"/api/agents/{agent_id}/install", json={})
        if response.status_code != 200:
            print("install failed", agent_id, response.status_code, response.text[:300])
            return 1
        installations[role] = response.json()["installation"]["installation_id"]
    print("agents installed:", len(installations))

    # --- workflows + runs ------------------------------------------------
    workflows = {w["name"]: w for w in client.get("/api/workflows/graph").json()["workflows"]}
    created = reused = 0
    run_rows: list[tuple[str, str, str]] = []
    for idx, scn in enumerate(SCENARIOS, start=1):
        scenario_id = f"demo_scn_{idx:02d}_{scn['key']}"
        name = scn["name"]
        wf = workflows.get(name)
        if wf and ((wf.get("graph") or {}).get("metadata") or {}).get("demo_scenario_id") == scenario_id:
            reused += 1
        elif wf:
            # Same name but without metadata: keep the user's workflow, add a labelled copy.
            name = name + " (demo)"
            wf = workflows.get(name)
            if wf:
                reused += 1
            else:
                wf = None
        if wf is None:
            nodes = build_nodes(scn["nodes"], installations, doc_ids[:3], scn["key"])
            metadata = {
                "is_demo": True,
                "execution_mode": "live",
                "demo_scenario_id": scenario_id,
                "source_type": "platform_demo_fixture",
                "summary": scn["summary"],
                "suggested_input": scn["input"],
            }
            response = client.post("/api/workflows/graph", json={"name": name, "graph": {"nodes": nodes, "metadata": metadata}})
            if response.status_code != 200:
                print("workflow save failed", name, response.status_code, response.text[:500])
                return 1
            wf = response.json()["workflow"]
            workflows[name] = wf
            created += 1
            print("created workflow", wf["workflow_id"], name)
        else:
            print("reused workflow", wf["workflow_id"], name)

        if args.run:
            existing_runs = client.get(f"/api/workflows/{wf['workflow_id']}/runs").json().get("runs", [])
            inputs = [scn["input"]] + ([scn["second_input"]] if scn.get("second_input") else [])
            if args.rerun:
                existing_runs = []
            if not existing_runs:
                for question in inputs:
                    response = client.post(f"/api/workflows/{wf['workflow_id']}/runs", json={"input": question}, timeout=300.0)
                    if response.status_code != 200:
                        print("  run failed", name, response.status_code, response.text[:300])
                        continue
                    run = response.json()["run"]
                    print(f"  run {scn['key']}: {run['workflow_run_id']} {run['status']} {run.get('total_duration_ms')}ms")
                    run_rows.append((scenario_id, name, run["workflow_run_id"]))
                # keep the input list on the workflow metadata for the UI
            else:
                print(f"  has {len(existing_runs)} run(s), skipped")

    print(f"workflows: {len(workflows)} total ({created} created, {reused} reused)")
    print(f"documents: {len(doc_ids)}; runs added: {len(run_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
