"""Create the AgentBazaar demo workspace for the FYP supervisor demonstration.

Everything is created through the real HTTP API of a running server, so the
account holds exactly what the product produces: uploaded and indexed
documents, installed agents, a saved multi-agent DAG, and real run history.

Usage:
    .venv/bin/python qa/seed_demo.py [--base http://127.0.0.1:3000]

Idempotent: re-running reuses the account, documents, agents and workflow.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DEMO_EMAIL = "supervisor@agentbazaar.local"
DEMO_PASSWORD = "DemoPass12345!"
DEMO_NAME = "Demo Workspace"
DOCS = [
    ROOT / "qa" / "fixtures" / "quarterly_report_q4.txt",
    ROOT / "qa" / "fixtures" / "operations_memo_jan2027.txt",
]
WORKFLOW_NAME = "Board review: document + database + research"

AGENTS = {
    "document": "agent_document_intelligence",
    "data": "agent_data_analyst",
    "research": "agent_research_agent",
}

DEMO_QUESTION = (
    "Which five products bring in the most revenue, and how is the monthly trend? "
    "Where is our margin and inventory risk? Use the uploaded Q4 report, the sales "
    "database and external research to advise the board."
)
SECOND_QUESTION = (
    "How concentrated is our revenue across products, and which financial risks does "
    "the report flag? Compare the numbers with external research on retail risk."
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    parser.add_argument("--run", action="store_true", help="also run the demo workflow once")
    parser.add_argument("--reset", action="store_true", help="delete and rebuild the demo workflow")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    client = httpx.Client(base_url=base, timeout=180.0, follow_redirects=True)
    client.get("/api/auth/me")  # issue the csrf cookie

    registered = client.post(
        "/api/auth/register",
        json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "display_name": "Demo User", "workspace_name": DEMO_NAME},
    )
    if registered.status_code == 409:
        login = client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
        if login.status_code != 200:
            print("login failed", login.status_code, login.text[:300])
            return 1
        print("reused demo account")
    elif registered.status_code == 200:
        print("created demo account")
    else:
        print("register failed", registered.status_code, registered.text[:300])
        return 1

    csrf = client.cookies.get("csrf_token")
    client.headers["X-CSRF-Token"] = csrf or ""

    user = client.get("/api/auth/me").json()
    workspace_id = user["workspace"]["workspace_id"]
    print("user", user["user"]["user_id"], "workspace", workspace_id)

    # --- documents -------------------------------------------------------
    existing = {doc["name"]: doc for doc in client.get("/api/documents").json().get("documents", [])}
    document_ids: list[str] = []
    for path in DOCS:
        if path.name in existing:
            document_ids.append(existing[path.name]["document_id"])
            print("reused document", path.name, existing[path.name]["document_id"])
            continue
        with path.open("rb") as handle:
            response = client.post(
                "/api/documents",
                files={"file": (path.name, handle, "text/plain")},
                data={"title": path.stem.replace("_", " ").title()},
            )
        if response.status_code != 200:
            print("upload failed", path.name, response.status_code, response.text[:300])
            return 1
        document = response.json()["document"]
        document_ids.append(document["document_id"])
        print("uploaded", path.name, document["document_id"], document.get("chunk_count"))

    # --- agents ----------------------------------------------------------
    installations: dict[str, str] = {}
    installed = {item["agent_id"]: item for item in client.get("/api/installations").json()["installations"]}
    for role, agent_id in AGENTS.items():
        if agent_id in installed and installed[agent_id].get("enabled"):
            installations[role] = installed[agent_id]["installation_id"]
            print("reused agent", role, installations[role])
            continue
        response = client.post(f"/api/agents/{agent_id}/install", json={})
        if response.status_code != 200:
            print("install failed", agent_id, response.status_code, response.text[:300])
            return 1
        installations[role] = response.json()["installation"]["installation_id"]
        print("installed", role, installations[role])

    # --- saved multi-agent DAG -------------------------------------------
    question = "$input"
    nodes = [
        {"id": "n0", "type": "input", "depends_on": [], "position": {"x": 40, "y": 220}, "config": {}},
        {
            "id": "n1",
            "type": "agent",
            "depends_on": ["n0"],
            "installation_id": installations["document"],
            "position": {"x": 240, "y": 100},
            "config": {
                "task": (
                    "According to the uploaded document, quote the main financial risks and the exact "
                    "recommendation sentences about hedging, supplier qualification, credit terms and "
                    f"reorder quantities. Question: {question}"
                ),
                "document_ids": document_ids,
            },
        },
        {
            "id": "n2",
            "type": "agent",
            "depends_on": ["n0"],
            "installation_id": installations["data"],
            "position": {"x": 240, "y": 240},
            "config": {
                "task": (
                    "Using the sales database, answer with real SQL and the numbers. "
                    f"If products are asked for, rank them by revenue. Question: {question}"
                )
            },
        },
        {
            "id": "n3",
            "type": "agent",
            "depends_on": ["n0"],
            "installation_id": installations["research"],
            "position": {"x": 240, "y": 380},
            "config": {
                "task": (
                    "Find recent research papers about retail inventory risk, supplier concentration "
                    f"and currency exposure. Business context: {question}"
                )
            },
        },
        {
            "id": "n4",
            "type": "auditor",
            "depends_on": ["n1", "n2", "n3"],
            "position": {"x": 480, "y": 440},
            "config": {"require_nonempty": True},
        },
        {
            "id": "n5",
            "type": "merge",
            "depends_on": ["n1", "n2", "n3"],
            "position": {"x": 480, "y": 200},
            "config": {
                "synthesize": True,
                "roles": {"n1": "document", "n2": "database", "n3": "external"},
                "labels": {
                    "n1": "Document Intelligence Agent",
                    "n2": "Data Analyst Agent",
                    "n3": "Research Agent",
                },
                "document_ids": document_ids,
            },
        },
        {
            "id": "n6",
            "type": "output",
            "depends_on": ["n5", "n4"],
            "position": {"x": 720, "y": 280},
            "config": {},
        },
    ]

    workflows = client.get("/api/workflows/graph").json()["workflows"]
    workflow = next((item for item in workflows if item.get("name") == WORKFLOW_NAME), None)
    if workflow and args.reset:
        client.delete(f"/api/workflows/{workflow['workflow_id']}")
        print("deleted previous workflow", workflow["workflow_id"])
        workflow = None
    if workflow:
        print("reused workflow", workflow["workflow_id"])
    else:
        response = client.post("/api/workflows/graph", json={"name": WORKFLOW_NAME, "graph": {"nodes": nodes}})
        if response.status_code != 200:
            print("workflow save failed", response.status_code, response.text[:600])
            return 1
        workflow = response.json()["workflow"]
        print("saved workflow", workflow["workflow_id"], "version", workflow.get("version_id"))

    if args.run:
        for label, question in (("run 1", DEMO_QUESTION), ("run 2 (different question)", SECOND_QUESTION)):
            response = client.post(
                f"/api/workflows/{workflow['workflow_id']}/runs",
                json={"input": question},
                timeout=300.0,
            )
            if response.status_code != 200:
                print(label, "failed", response.status_code, response.text[:400])
                continue
            body = response.json()["run"]
            print(label, body["workflow_run_id"], body["status"], body.get("total_duration_ms"), "ms")
            for step in body["steps"]:
                print(
                    f"   {step['step_id']:<3} {step['agent'][:32]:<32} "
                    f"{step['status']:<10} {step['duration_ms']:>5} ms"
                )

    print("\nDemo account ready")
    print("  email   :", DEMO_EMAIL)
    print("  password:", DEMO_PASSWORD)
    print("  workflow:", workflow["workflow_id"])
    print("  docs    :", ", ".join(document_ids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
