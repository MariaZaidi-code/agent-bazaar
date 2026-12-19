"""Enrich the Maria demo account through the real HTTP API.

Every record created here is a real backend record for maria@agentbazaar.local:
executions, answer insights, shared links, a follow-up, a repaired retry, a
mode comparison, a reusable workflow + template, and a daily schedule.

Usage:
    .venv/bin/python qa/enrich_maria.py [--base http://127.0.0.1:3000]
"""

from __future__ import annotations

import argparse
import sys

import httpx

DEMO_EMAIL = "maria@agentbazaar.local"
DEMO_PASSWORD = "DemoPass12345!"

WEATHER_CURRENCY = "Find the weather in Lahore and the USD to PKR exchange rate, then summarize both results."
NEWS = "What are the latest news headlines?"
DOC_QA = "According to the uploaded report, summarize the key risks and figures."
SQL_TASK = "Count students by program in the university database."
RESEARCH = "Find research papers about multi-agent systems."
COMPARE_TASK = "What is the weather in Lahore and the USD to PKR exchange rate?"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    client = httpx.Client(base_url=args.base, timeout=180)
    client.get("/")
    headers = {"X-CSRF-Token": client.cookies.get("csrf_token", "")}
    login = client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}, headers=headers)
    if login.status_code != 200:
        print("login failed", login.status_code, login.text[:200])
        return 1
    headers = {"X-CSRF-Token": client.cookies.get("csrf_token", "")}
    print("signed in as", login.json()["user"]["email"])

    recent = client.get("/api/tasks/recent", params={"limit": 100}).json().get("tasks") or []
    existing = {str(t.get("task")): t for t in recent if t.get("status") == "completed"}
    results: dict[str, dict] = {}
    for key, task in [
        ("weather_currency", WEATHER_CURRENCY),
        ("news", NEWS),
        ("doc_qa", DOC_QA),
        ("sql", SQL_TASK),
        ("research", RESEARCH),
    ]:
        if task in existing:
            data = existing[task]
            results[key] = data
            print(f"task {key}: reused {data.get('task_id')}")
            continue
        r = client.post("/api/tasks", json={"task": task}, headers=headers)
        data = r.json()
        results[key] = data
        print(f"task {key}: {r.status_code} {data.get('status')} {data.get('task_id')} | {(data.get('answer') or data.get('error') or '')[:90]}")

    for key, data in results.items():
        tid = data.get("task_id")
        if not tid:
            continue
        r = client.get(f"/api/tasks/{tid}/insights")
        ins = r.json() if r.is_success else {}
        conf = (ins.get("confidence") or {})
        print(
            f"insights {key}: {r.status_code} conf={conf.get('score')}({conf.get('label')}) "
            f"facts={len(ins.get('answer_facts') or [])} steps={len(ins.get('steps') or [])} "
            f"sources={len(ins.get('sources') or [])}"
        )

    # Shared public link (existing endpoint, surfaced in the new action bar).
    wc = results["weather_currency"]
    if wc.get("task_id"):
        share = client.post(f"/api/tasks/{wc['task_id']}/share", headers=headers)
        token = share.json().get("token") if share.is_success else None
        page = client.get(f"/share/{token}") if token else None
        print("share:", share.status_code, "token", token, "page", page.status_code if page else None)

    # Follow-up that uses the previous execution as context.
    if wc.get("task_id"):
        fu = client.post(
            "/api/tasks",
            json={"task": "Summarize this result in three short points.", "follow_up_task_id": wc["task_id"]},
            headers=headers,
        )
        fud = fu.json()
        print("follow-up:", fu.status_code, fud.get("status"), fud.get("task_id"))

    # Repaired retry on a real execution (new task id, original preserved).
    if wc.get("task_id"):
        retry = client.post(f"/api/tasks/{wc['task_id']}/retry", headers=headers)
        rd = retry.json() if retry.is_success else {}
        print("retry:", retry.status_code, (rd.get("result") or {}).get("task_id"), (rd.get("repair") or {}).get("changes"))

    # Compare two reasoning modes on the same request.
    cmp = client.post("/api/compare", json={"task": COMPARE_TASK, "modes": ["hybrid", "none"]}, headers=headers)
    cd = cmp.json() if cmp.is_success else {}
    print("compare:", cmp.status_code, [(r.get("reasoning_mode"), r.get("status"), r.get("task_id")) for r in cd.get("runs") or []], cd.get("difference"))

    # Save the completed execution as a runnable workflow graph and publish it as a template.
    if wc.get("task_id"):
        wf = client.post(f"/api/tasks/{wc['task_id']}/save-as-workflow", headers=headers)
        wfd = wf.json() if wf.is_success else {}
        wf_id = (wfd.get("workflow") or {}).get("workflow_id")
        print("save-as-workflow:", wf.status_code, wf_id, wfd.get("detail"))
        if wf_id:
            pub = client.post(
                f"/api/workflows/{wf_id}/publish-template",
                json={"visibility": "workspace", "category": "analytics", "tags": ["maria", "enriched"]},
                headers=headers,
            )
            print("publish-template:", pub.status_code, pub.text[:120])

    # Daily schedule for a reusable report.
    sched = client.post("/api/schedules", json={"task": NEWS, "cadence": "daily"}, headers=headers)
    print("schedule:", sched.status_code, (sched.json().get("schedule") or {}).get("schedule_id") if sched.is_success else sched.text[:200])

    # Export formats for the enriched account.
    if wc.get("task_id"):
        for fmt in ("md", "pdf", "json"):
            r = client.get(f"/api/tasks/{wc['task_id']}/export", params={"format": fmt})
            print(f"export {fmt}:", r.status_code, len(r.content), "bytes")

    return 0


if __name__ == "__main__":
    sys.exit(main())
