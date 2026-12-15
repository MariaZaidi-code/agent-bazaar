"""Create, run and delete a throwaway workflow that fails on purpose.

Used to check the 3D failure animation with real failure data (an agent node
pointing at a knowledge source this workspace cannot access).
"""

from __future__ import annotations

import json

import httpx

BASE = "http://127.0.0.1:3000"

client = httpx.Client(base_url=BASE, timeout=180)
client.get("/api/auth/me")
login = client.post(
    "/api/auth/login",
    json={"email": "supervisor@agentbazaar.local", "password": "DemoPass12345!"},
)
print("login", login.status_code)
client.headers["X-CSRF-Token"] = client.cookies.get("csrf_token") or ""

installations = {i["name"]: i["installation_id"] for i in client.get("/api/installations").json()["installations"]}
doc_agent = installations["Document Intelligence"]

graph = {
    "name": "Failure animation check (temporary)",
    "graph": {
        "nodes": [
            {"id": "f0", "type": "input", "depends_on": [], "config": {}},
            {
                "id": "f1",
                "type": "agent",
                "depends_on": ["f0"],
                "installation_id": doc_agent,
                "config": {"task": "$input", "document_ids": ["doc_missing_on_purpose"]},
            },
        ]
    },
}
saved = client.post("/api/workflows/graph", json=graph)
print("saved", saved.status_code, saved.text[:200])
workflow_id = saved.json()["workflow"]["workflow_id"]

run = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": "What does the report recommend?"})
print("run", run.status_code)
body = run.json()["run"]
print("run id", body["workflow_run_id"], "status", body["status"])
for step in body["steps"]:
    print("  ", step["step_id"], step["status"], (step.get("error") or "")[:90])

json.dump({"workflow_id": workflow_id, "run_id": body["workflow_run_id"]}, open("/tmp/failure_check.json", "w"))
if "--keep" not in __import__("sys").argv:
    deleted = client.delete(f"/api/workflows/{workflow_id}")
    print("deleted workflow", deleted.status_code)
