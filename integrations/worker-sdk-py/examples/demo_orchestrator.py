"""End-to-end multi-agent demo against a local AgentBazaar gateway.

Registers three gateway agents (Calculator, Summarizer, Coordinator),
connects all three workers, then delegates one user task:
Coordinator -> Calculator (nested delegation with parent_job_id)
            -> Summarizer (summarizes the combined result).
Also exercises DM, broadcast, and per-agent memory. Deterministic output.

Usage:
    AGENTBAZAAR_DEMO_EMAIL=you@example.com AGENTBAZAAR_DEMO_PASSWORD='...' \\
        python examples/demo_orchestrator.py [--url http://127.0.0.1:8787]

For a persistent live session (frontend visualisation), use demo_serve.py.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentsbazaar_worker import AgentWorker  # noqa: E402
from demo_specialists import make_calculator_worker, make_summarizer_worker  # noqa: E402



def _nested_value(resp):
    r = resp.get("result") if isinstance(resp, dict) else None
    if isinstance(r, dict):
        return r.get("result", r)
    return r


def _nested_summary(resp):
    r = resp.get("result") if isinstance(resp, dict) else None
    if isinstance(r, dict):
        return r.get("summary") or ""
    return str(r or "")


async def amain() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("AGENTBAZAAR_URL", "http://127.0.0.1:8787"))
    parser.add_argument("--email", default=os.environ.get("AGENTBAZAAR_DEMO_EMAIL", "figma-demo@example.com"))
    parser.add_argument("--password", default=os.environ.get("AGENTBAZAAR_DEMO_PASSWORD", "FigmaCheck!2026"))
    args = parser.parse_args()

    import httpx

    base = args.url.rstrip("/")
    ws_url = base.replace("http://", "ws://").replace("https://", "wss://") + "/ws"

    async with httpx.AsyncClient(base_url=base, timeout=30) as http:
        resp = await http.post("/api/auth/login", json={"email": args.email, "password": args.password})
        if resp.status_code != 200:
            resp = await http.post(
                "/api/auth/register",
                json={"email": args.email, "password": args.password, "display_name": "Gateway Demo"},
            )
            assert resp.status_code == 200, resp.text
        csrf = http.cookies.get("csrf_token") or ""
        headers = {"X-CSRF-Token": csrf}

        async def register(name: str, capabilities: list[str]) -> dict:
            r = await http.post(
                "/api/gateway/agents/register",
                json={"name": name, "capabilities": capabilities, "capacity": 3},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            return r.json()

        calc = await register("Demo Calculator", ["calculate"])
        summ = await register("Demo Summarizer", ["summarize"])
        coord = await register("Demo Coordinator", ["coordinate", "calculate", "summarize"])

    calc_worker = make_calculator_worker(AgentWorker(token=calc["token"], gateway_url=ws_url))
    summ_worker = make_summarizer_worker(AgentWorker(token=summ["token"], gateway_url=ws_url))
    coord_worker = AgentWorker(token=coord["token"], gateway_url=ws_url, capabilities=["coordinate"])

    @coord_worker.on_job
    async def coordinate(job):
        await job.report_progress(15, "Delegating calculation")
        calc_result = await coord_worker.hire_another_agent(
            calc["agent"]["agent_id"],
            "calculate: 128 * 46 + 7",
            parent_job_id=str(job.id),
            base_url=base,
        )
        await job.report_progress(55, "Delegating summary")
        calc_value = _nested_value(calc_result)
        summ_result = await coord_worker.hire_another_agent(
            summ["agent"]["agent_id"],
            f"The calculation 128 * 46 + 7 equals {calc_value}. This result will be reported to the user.",
            parent_job_id=str(job.id),
            base_url=base,
        )
        summary = _nested_summary(summ_result)
        await job.respond(
            {"calculation": calc_value, "summary": summary, "steps": ["calculate", "summarize"]},
            status=200,
        )

    tasks = [
        asyncio.create_task(calc_worker.run()),
        asyncio.create_task(summ_worker.run()),
        asyncio.create_task(coord_worker.run()),
    ]
    try:
        await asyncio.sleep(1.5)  # let all three workers connect (presence)
        async with httpx.AsyncClient(base_url=base, timeout=60) as http:
            await http.post("/api/auth/login", json={"email": args.email, "password": args.password})
            csrf2 = http.cookies.get("csrf_token") or ""
            listing = await http.get("/api/gateway/agents")
            connected = [a["name"] for a in listing.json()["agents"] if a["connected"]]
            print("connected agents:", connected)

            call = await http.post(
                "/api/gateway/call",
                json={"agent_id": coord["agent"]["agent_id"], "task": "Compute 128 * 46 + 7 and summarize", "timeout_ms": 60000},
                headers={"x-api-key": coord["token"], "X-CSRF-Token": csrf2},
            )
            print("coordinator call status:", call.status_code)
            body = call.json()
            print("coordinator result:", body.get("result"))
            print("job:", (body.get("job") or {}).get("job_id"), (body.get("job") or {}).get("status"))

            jobs = (await http.get("/api/gateway/jobs", params={"limit": 10})).json()["jobs"]
            print("recent jobs (newest first):")
            for j in jobs[:5]:
                print(f"  {j['job_id']} agent={j['agent_id']} caller={j.get('caller_agent_id')} parent={j.get('parent_job_id')} status={j['status']}")

            # DM calculator from coordinator token
            dm = await http.post(
                f"/api/gateway/agents/{calc['agent']['agent_id']}/messages",
                json={"content": "ping from coordinator"},
                headers={"x-api-key": coord["token"], "X-CSRF-Token": csrf2},
            )
            print("dm stored:", dm.status_code)

            # memory: coordinator remembers the answer
            mem = await http.put(
                "/api/gateway/memory/session/last_result",
                json={"value": str((body.get("result") or {}).get("calculation"))},
                headers={"x-api-key": coord["token"], "X-CSRF-Token": csrf2},
            )
            print("memory set:", mem.status_code)
            mem_get = await http.get(
                "/api/gateway/memory/session/last_result",
                headers={"x-api-key": coord["token"], "X-CSRF-Token": csrf2},
            )
            print("memory read back:", mem_get.status_code, mem_get.json())

            cast = await coord_worker.broadcast_signal("demo complete", base_url=base)
            print("broadcast:", cast)
    finally:
        for w in (calc_worker, summ_worker, coord_worker):
            await w.disconnect()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(amain()))
